from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
import uuid
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from OCR_reader.ocr_pipeline import COORDINATE_SYSTEM, SCHEMA_VERSION
from uploader.job_queue import (
    _cleanup_after_pii_and_redaction,
    claim_next_job,
    cleanup_old_completed_jobs,
    enqueue_job,
    execute_job,
    process_pending_jobs,
)
from uploader import models as uploader_models
from uploader.models import ProcessingJob
from uploader import repository as repo


def _minimal_png_bytes() -> bytes:
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (120, 60), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _textured_photo_bytes(fmt: str = "JPEG") -> bytes:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (320, 320), color=(210, 215, 225))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 300, 300], fill=(175, 195, 215), outline=(40, 55, 75), width=4)
    draw.ellipse([95, 65, 225, 195], fill=(220, 175, 145), outline=(60, 40, 30), width=4)
    draw.ellipse([130, 105, 150, 125], fill=(30, 30, 30))
    draw.ellipse([170, 105, 190, 125], fill=(30, 30, 30))
    draw.rectangle([85, 205, 235, 295], fill=(55, 95, 140), outline=(25, 45, 70), width=3)
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _multi_page_pdf_bytes(num_pages: int = 8) -> bytes:
    import pymupdf as fitz
    doc = fitz.open()
    for i in range(1, num_pages + 1):
        page = doc.new_page(width=400, height=600)
        page.insert_text((50, 80), f"Medical Document Page {i}")
    data = doc.tobytes()
    doc.close()
    return data


def _make_block(
    doc_id: str,
    page_no: int,
    block_id: int,
    text: str,
    conf: float,
    routing: str,
    *,
    is_critical: bool = False,
):
    return {
        "block_id": block_id,
        "evidence_id": f"{doc_id}:p{page_no}:b{block_id}",
        "raw_text": text,
        "downstream_value": text if routing == "AUTO" else None,
        "verified_status": "AUTO_ACCEPTED" if routing == "AUTO" else "UNVERIFIED",
        "is_critical_field": is_critical,
        "raw_confidence": conf,
        "calibrated_confidence": conf,
        "routing_decision": routing,
        "blocked_downstream": routing != "AUTO",
        "bounding_box": [[10, 10], [100, 10], [100, 30], [10, 30]],
        "x": 0.1,
        "y": 0.1,
        "width": 0.2,
        "height": 0.05,
        "polygon": [[0.1, 0.1], [0.3, 0.1], [0.3, 0.15], [0.1, 0.15]],
        "cropped_snippet_path": f"GH-07-1010/snippets/doc_p{page_no}_b{block_id}.png" if routing != "AUTO" else None,
    }


def _make_page(
    doc_id: str,
    page_no: int,
    *,
    blurry: bool = False,
    uncertain_text: str | None = None,
    is_critical: bool = False,
):
    if blurry:
        blocks = [_make_block(doc_id, page_no, 1, "blur", 0.30, "HUMAN_REVIEW")]
        for b in blocks:
            b["downstream_value"] = None
            b["blocked_downstream"] = True
        return {
            "page_number": page_no,
            "image_width_px": 400,
            "image_height_px": 600,
            "quality_metrics": {"quality_pass": False, "sharpness": 8.2, "contrast": 5.1, "brightness": 110.0},
            "page_action": "TRIGGER_PAGE_RFI_RESCAN",
            "rfi_reasons": ["IMAGE_QUALITY_FAIL"],
            "preprocessed_image_path": f"GH-07-1010/preprocessed/doc_p{page_no}_clean.png",
            "text_blocks": blocks,
        }

    if uncertain_text:
        blocks = [
            _make_block(doc_id, page_no, 1, "Patient discharged stable", 0.98, "AUTO"),
            _make_block(doc_id, page_no, 9, uncertain_text, 0.55, "HUMAN_REVIEW", is_critical=is_critical),
        ]
    else:
        blocks = [_make_block(doc_id, page_no, 1, f"Clinical text on page {page_no}", 0.97, "AUTO")]
    return {
        "page_number": page_no,
        "image_width_px": 400,
        "image_height_px": 600,
        "quality_metrics": {"quality_pass": True, "sharpness": 120.0, "contrast": 42.0, "brightness": 220.0},
        "page_action": "PARTIAL_OR_FULL_EXTRACTION",
        "rfi_reasons": [],
        "preprocessed_image_path": f"GH-07-1010/preprocessed/doc_p{page_no}_clean.png",
        "text_blocks": blocks,
    }


class _FakeStorageBucket:
    def __init__(self, store: dict[str, bytes]):
        self.store = store

    def upload(self, path, file, file_options=None):
        self.store[path] = file if isinstance(file, (bytes, bytearray)) else bytes(file)
        return {"path": path}

    def download(self, path):
        if path not in self.store:
            raise FileNotFoundError(path)
        return self.store[path]

    def remove(self, paths):
        for p in paths or []:
            self.store.pop(p, None)
        return {"removed": list(paths or [])}

    def list(self, path="", options=None):
        prefix = f"{path}/" if path else ""
        items = []
        for k, v in self.store.items():
            if k.startswith(prefix):
                name = k[len(prefix):]
                if "/" not in name:
                    items.append({"name": name, "metadata": {"size": len(v)}})
        return items


class _FakeStorage:
    def __init__(self):
        self.buckets: dict[str, dict[str, bytes]] = {
            "raw-medical-docs": {},
            "processed-previews": {},
        }

    def from_(self, name: str) -> _FakeStorageBucket:
        return _FakeStorageBucket(self.buckets.setdefault(name, {}))


class _FakeResponse:
    def __init__(self, data):
        self.data = data


class _FakeQuery:
    def __init__(self, table_name, tables):
        self.table_name = table_name
        self.tables = tables
        self.filters = {}
        self.in_filters = {}
        self.order_col = None
        self.order_desc = False
        self.mode = "select"
        self.payload = None
        self.conflict_col = None

    def select(self, *_args):
        self.mode = "select"
        return self

    def insert(self, payload):
        self.mode = "insert"
        self.payload = payload
        return self

    def update(self, payload):
        self.mode = "update"
        self.payload = dict(payload)
        return self

    def upsert(self, payload, on_conflict=None):
        self.mode = "upsert"
        self.payload = dict(payload)
        self.conflict_col = on_conflict
        return self

    def delete(self):
        self.mode = "delete"
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def in_(self, key, values):
        self.in_filters[key] = [str(v) for v in values]
        return self

    def order(self, col, desc=False):
        self.order_col = col
        self.order_desc = desc
        return self

    def _matches(self, row):
        for k, v in self.filters.items():
            if str(row.get(k)) != str(v):
                return False
        for k, vals in self.in_filters.items():
            if str(row.get(k)) not in vals:
                return False
        return True

    def execute(self):
        rows = self.tables.setdefault(self.table_name, [])
        now_iso = datetime.now(timezone.utc).isoformat()
        pk_map = {
            "claims_cases": "case_id",
            "claim_documents": "doc_id",
            "rfi_records": "rfi_id",
            "reviewers": "reviewer_id",
            "reviewer_invitations": "invitation_id",
            "reviewer_refresh_tokens": "token_id",
            "document_review_tasks": "task_id",
            "rfi_missing_doc_responses": "item_id",
            "uploader_audit_logs": "audit_id",
        }

        if self.mode == "insert":
            out = []
            pk = pk_map.get(self.table_name)
            for item in (self.payload if isinstance(self.payload, list) else [self.payload]):
                rec = dict(item)
                if pk and not rec.get(pk):
                    rec[pk] = str(uuid.uuid4())
                rec.setdefault("created_at", now_iso)
                rec.setdefault("updated_at", now_iso)
                rows.append(rec)
                out.append(dict(rec))
            return _FakeResponse(out)

        if self.mode == "upsert":
            rec = dict(self.payload)
            pk = pk_map.get(self.table_name)
            for idx, r in enumerate(rows):
                if self.conflict_col and str(r.get(self.conflict_col)) == str(rec.get(self.conflict_col)):
                    if pk and not rec.get(pk) and r.get(pk):
                        rec[pk] = r[pk]
                    rows[idx] = {**r, **rec, "updated_at": now_iso}
                    return _FakeResponse([dict(rows[idx])])
            if pk and not rec.get(pk):
                rec[pk] = str(uuid.uuid4())
            rec.setdefault("created_at", now_iso)
            rec.setdefault("updated_at", now_iso)
            rows.append(rec)
            return _FakeResponse([dict(rec)])

        if self.mode == "update":
            updated = []
            for idx, r in enumerate(rows):
                if self._matches(r):
                    rows[idx] = {**r, **self.payload}
                    updated.append(dict(rows[idx]))
            return _FakeResponse(updated)

        if self.mode == "delete":
            kept, removed = [], []
            for r in rows:
                if self._matches(r):
                    removed.append(dict(r))
                else:
                    kept.append(r)
            self.tables[self.table_name] = kept
            return _FakeResponse(removed)

        matched = [dict(r) for r in rows if self._matches(r)]
        if self.order_col:
            matched.sort(key=lambda r: str(r.get(self.order_col) or ""), reverse=self.order_desc)
        return _FakeResponse(matched)


class _FakeSupabase:
    def __init__(self):
        self.storage = _FakeStorage()
        self.tables = {
            "reviewers": [],
            "reviewer_invitations": [],
            "reviewer_refresh_tokens": [],
            "claims_cases": [],
            "claim_documents": [],
            "rfi_records": [],
            "package_matching_records": [],
            "document_review_tasks": [],
            "rfi_missing_doc_responses": [],
            "uploader_audit_logs": [],
        }

    def table(self, name):
        return _FakeQuery(name, self.tables)


class UploaderEndToEndWorkflowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        ProcessingJob.objects.all().delete()
        self.sb = _FakeSupabase()

        self.admin_id = str(uuid.uuid4())
        self.uploader_id = str(uuid.uuid4())
        self.other_uploader_id = str(uuid.uuid4())
        self.reviewer_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        pw = make_password("StrongPass!2026")

        self.sb.tables["reviewers"].extend([
            {
                "reviewer_id": self.admin_id,
                "official_email": "admin@hospital.org",
                "password_hash": pw,
                "full_name": "Admin User",
                "contact_number": "+15550000001",
                "organization_name": "Hospital HQ",
                "department": "IT",
                "role": "ADMIN",
                "account_status": "ACTIVE",
                "created_at": now,
                "updated_at": now,
            },
            {
                "reviewer_id": self.uploader_id,
                "official_email": "coord@hospital.org",
                "password_hash": pw,
                "full_name": "Coordinator One",
                "contact_number": "+15550000002",
                "organization_name": "City Hospital",
                "department": "Medical Records",
                "role": "UPLOADER",
                "account_status": "ACTIVE",
                "created_at": now,
                "updated_at": now,
            },
            {
                "reviewer_id": self.other_uploader_id,
                "official_email": "other@clinic.org",
                "password_hash": pw,
                "full_name": "Other Hospital",
                "contact_number": "+15550000003",
                "organization_name": "Other Clinic",
                "department": "Records",
                "role": "UPLOADER",
                "account_status": "ACTIVE",
                "created_at": now,
                "updated_at": now,
            },
            {
                "reviewer_id": self.reviewer_id,
                "official_email": "reviewer@insurer.org",
                "password_hash": pw,
                "full_name": "Claims Reviewer",
                "contact_number": "+15550000004",
                "organization_name": "Insurer",
                "department": "Adjudication",
                "role": "REVIEWER",
                "account_status": "ACTIVE",
                "created_at": now,
                "updated_at": now,
            },
        ])

        self.patches = [
            patch("auth_api.views.get_primary_client", return_value=self.sb),
            patch("auth_api.authentication.get_primary_client", return_value=self.sb),
            patch("uploader.views.get_primary_client", return_value=self.sb),
            patch("uploader.job_queue.get_primary_client", return_value=self.sb),
            patch("integration.service.get_primary_client", return_value=self.sb),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

        self.client = APIClient(enforce_csrf_checks=True)

    def _login(self, email, client=None):
        target = client or self.client
        csrf = target.get("/api/auth/csrf/").cookies["csrftoken"].value
        resp = target.post(
            "/api/auth/login/",
            {"official_email": email, "password": "StrongPass!2026"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(resp.status_code, 200)
        return target.get("/api/auth/csrf/").cookies["csrftoken"].value

    # ------------------------------------------------------------------
    # Test A: Normal upload of 3 documents processed independently
    # ------------------------------------------------------------------
    def test_a_normal_upload_processes_three_documents_independently(self):
        csrf = self._login("coord@hospital.org")
        png = _minimal_png_bytes()
        pdf = _multi_page_pdf_bytes(1)
        files = [
            SimpleUploadedFile("Discharge_Summary.pdf", pdf, content_type="application/pdf"),
            SimpleUploadedFile("Lab_Report.png", png, content_type="image/png"),
            SimpleUploadedFile("Prescription.png", png, content_type="image/png"),
        ]

        resp = self.client.post(
            "/api/uploader/cases/upload/",
            {
                "case_number": "GH-07-1010",
                "patient_pseudo_id": "PAT-1010",
                # Supply a forged reviewer id to prove backend ignores it and derives from request.user
                "uploaded_by_reviewer_id": self.other_uploader_id,
                "files": files,
            },
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(resp.status_code, 202)
        case_id = resp.data["case"]["case_id"]
        self.assertEqual(len(resp.data["documents"]), 3)
        self.assertEqual(len(resp.data["jobs"]), 3)

        # Actor matches authenticated coordinator; org name ("City Hospital") maps to
        # hospital_name and never silently populates hospital_reg_no unless provided.
        case_row = self.sb.tables["claims_cases"][0]
        self.assertEqual(case_row["uploaded_by_reviewer_id"], self.uploader_id)
        self.assertIsNone(case_row.get("hospital_reg_no"))
        ctx = (case_row.get("case_audit_summary") or {}).get("case_context") or {}
        self.assertEqual(ctx.get("hospital_name"), "City Hospital")
        self.assertEqual(ctx.get("organization_type"), "HOSPITAL")
        for doc in self.sb.tables["claim_documents"]:
            self.assertEqual(doc["uploaded_by_reviewer_id"], self.uploader_id)

        def fake_ocr(sb, cid, cn, doc_id, force=False):
            doc = next(d for d in sb.tables["claim_documents"] if d["doc_id"] == doc_id)
            out_doc = {
                "schema_version": SCHEMA_VERSION,
                "coordinate_system": dict(COORDINATE_SYSTEM),
                "claim_document_id": doc_id,
                "document_id": doc["file_name"],
                "detected_doc_category": "CLINICAL_NOTE",
                "total_pages": 1,
                "document_status": "AUTO_COMPLETE",
                "safe_downstream_text": f"Clean text from {doc['file_name']}",
                "full_raw_audit_text": f"Clean text from {doc['file_name']}",
                "audit_summary": {"AUTO": 1, "SUGGEST_CONFIRM": 0, "HUMAN_REVIEW": 0, "auto_blocks_held_by_page_rfi": 0},
                "pages": [_make_page(doc_id, 1)],
            }
            doc["raw_ocr_json"] = out_doc
            doc["processing_status"] = "PENDING_PII"
            return {"status": "SUCCESS", "doc": out_doc}

        with patch("uploader.job_queue.process_single_document_by_id", side_effect=fake_ocr):
            for _ in range(3):
                job = claim_next_job(case_id=case_id)
                self.assertEqual(job.job_type, "DOCUMENT_OCR")
                execute_job(job, sb=self.sb)

        detail = self.client.get(f"/api/uploader/cases/{case_id}/").data
        statuses = {d["file_name"]: d["uploader_status"] for d in detail["documents"]}
        self.assertEqual(statuses["Discharge_Summary.pdf"], "OCR_COMPLETED")
        self.assertEqual(statuses["Lab_Report.png"], "OCR_COMPLETED")
        self.assertEqual(statuses["Prescription.png"], "OCR_COMPLETED")

        # AUTO blocks do NOT generate review tasks (minimal DB storage)
        self.assertEqual(len(self.sb.tables["document_review_tasks"]), 0)

    # ------------------------------------------------------------------
    # Test B: Uncertain OCR text block correction + Unreadable exception + snippet cleanup
    # ------------------------------------------------------------------
    def test_b_uncertain_ocr_text_correction_and_unreadable_routing(self):
        csrf = self._login("coord@hospital.org")
        png = _minimal_png_bytes()
        case_id = str(uuid.uuid4())
        doc_id = str(uuid.uuid4())
        self.sb.tables["claims_cases"].append({
            "case_id": case_id,
            "case_number": "GH-07-1010",
            "hospital_reg_no": "City Hospital",
            "pipeline_stage": "PENDING_HUMAN_REVIEW",
            "uploaded_by_reviewer_id": self.uploader_id,
        })
        ocr_doc = {
            "schema_version": SCHEMA_VERSION,
            "coordinate_system": dict(COORDINATE_SYSTEM),
            "claim_document_id": doc_id,
            "document_id": "Discharge_Summary",
            "detected_doc_category": "DISCHARGE_SUMMARY",
            "total_pages": 4,
            "document_status": "PENDING_HUMAN_REVIEW",
            "safe_downstream_text": "Patient discharged stable",
            "full_raw_audit_text": "Patient discharged stable\nreglon\nwhEIR",
            "audit_summary": {"AUTO": 1, "SUGGEST_CONFIRM": 0, "HUMAN_REVIEW": 2, "auto_blocks_held_by_page_rfi": 0},
            "pages": [
                _make_page(doc_id, 1),
                _make_page(doc_id, 2),
                _make_page(doc_id, 3),
                {
                    "page_number": 4,
                    "image_width_px": 400,
                    "image_height_px": 600,
                    "quality_metrics": {"quality_pass": True, "sharpness": 110.0, "contrast": 40.0, "brightness": 210.0},
                    "page_action": "PARTIAL_OR_FULL_EXTRACTION",
                    "rfi_reasons": [],
                    "preprocessed_image_path": "GH-07-1010/preprocessed/ds_p4_clean.png",
                    "text_blocks": [
                        _make_block(doc_id, 4, 1, "Patient discharged stable", 0.98, "AUTO"),
                        _make_block(doc_id, 4, 9, "reglon", 0.55, "HUMAN_REVIEW", is_critical=False),
                        _make_block(doc_id, 4, 10, "whEIR", 0.42, "HUMAN_REVIEW", is_critical=True),
                    ],
                },
            ],
        }
        snippet_key_9 = "GH-07-1010/snippets/doc_p4_b9.png"
        snippet_key_10 = "GH-07-1010/snippets/doc_p4_b10.png"
        self.sb.storage.from_("processed-previews").upload(snippet_key_9, png)
        self.sb.storage.from_("processed-previews").upload(snippet_key_10, png)
        ocr_doc["pages"][3]["text_blocks"][1]["cropped_snippet_path"] = snippet_key_9
        ocr_doc["pages"][3]["text_blocks"][2]["cropped_snippet_path"] = snippet_key_10
        self.sb.tables["claim_documents"].append({
            "doc_id": doc_id,
            "case_id": case_id,
            "file_name": "Discharge_Summary.pdf",
            "raw_storage_path": "GH-07-1010/Discharge_Summary.pdf",
            "processing_status": "PENDING_PII",
            "document_status": "ACTION_REQUIRED",
            "raw_ocr_json": ocr_doc,
            "uploaded_by_reviewer_id": self.uploader_id,
        })
        repo.sync_review_tasks_from_ocr(self.sb, case_id=case_id, doc_id=doc_id, ocr_doc=ocr_doc)
        # Only 2 uncertain blocks get tasks (AUTO block #1 is ignored)
        self.assertEqual(len(self.sb.tables["document_review_tasks"]), 2)

        blocks_resp = self.client.get(f"/api/uploader/ocr-blocks/?case_id={case_id}")
        self.assertEqual(blocks_resp.status_code, 200)
        self.assertEqual(len(blocks_resp.data["blocks"]), 2)
        b9 = next(b for b in blocks_resp.data["blocks"] if str(b["block_id"]) == "9")
        self.assertEqual(b9["original_text"], "reglon")
        self.assertEqual(b9["confidence"], 0.55)
        self.assertIn("/api/uploader/previews/", b9["snippet_url"])

        # Protected snippet preview works for authenticated owner
        preview_resp = self.client.get(b9["snippet_url"])
        self.assertEqual(preview_resp.status_code, 200)

        # Submit EDIT correction for block 9
        edit_resp = self.client.post(
            f"/api/uploader/ocr-blocks/{b9['task_id']}/correction/",
            {
                "task_id": b9["task_id"],
                "case_id": case_id,
                "doc_id": doc_id,
                "page_number": 4,
                "block_id": "9",
                "action": "EDIT",
                "corrected_text": "region",
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(edit_resp.status_code, 200)

        saved_doc = self.sb.tables["claim_documents"][0]["raw_ocr_json"]
        block_9 = saved_doc["pages"][3]["text_blocks"][1]
        self.assertEqual(block_9["raw_text"], "reglon")
        self.assertEqual(block_9["downstream_value"], "region")
        self.assertEqual(block_9["verified_status"], "HUMAN_VERIFIED")
        self.assertIn(self.uploader_id, block_9["human_review"]["reviewer"])
        resolved_task_9 = next(t for t in self.sb.tables["document_review_tasks"] if str(t["block_id"]) == "9")
        self.assertEqual(resolved_task_9["resolved_by"], self.uploader_id)
        # Temporary snippet file deleted once resolved!
        self.assertNotIn(snippet_key_9, self.sb.storage.buckets["processed-previews"])

        # Mark critical block 10 UNREADABLE
        b10 = next(b for b in blocks_resp.data["blocks"] if str(b["block_id"]) == "10")
        unreadable_resp = self.client.post(
            f"/api/uploader/ocr-blocks/{b10['task_id']}/correction/",
            {
                "task_id": b10["task_id"],
                "case_id": case_id,
                "doc_id": doc_id,
                "page_number": 4,
                "block_id": "10",
                "action": "UNREADABLE",
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(unreadable_resp.status_code, 200)
        block_10 = saved_doc["pages"][3]["text_blocks"][2]
        self.assertEqual(block_10["verified_status"], "UNREADABLE_REPORTED")
        self.assertTrue(block_10["blocked_downstream"])
        self.assertIsNone(block_10["downstream_value"])
        self.assertTrue(block_10["requires_reviewer_exception"])
        self.assertEqual(unreadable_resp.data["case"]["uploader_status"], "WAITING_FOR_HUMAN_REVIEW")
        self.assertNotIn(snippet_key_10, self.sb.storage.buckets["processed-previews"])

        actions = [a["action"] for a in self.sb.tables["uploader_audit_logs"]]
        self.assertIn("OCR_CORRECTION_ACCEPTED", actions)
        self.assertIn("OCR_BLOCK_UNREADABLE", actions)

    # ------------------------------------------------------------------
    # Test C: 8-page PDF poor-quality page 5 rescan -> reprocesses ONLY page 5
    # ------------------------------------------------------------------
    def test_c_eight_page_pdf_reprocesses_only_page_five(self):
        csrf = self._login("coord@hospital.org")
        pdf8 = _multi_page_pdf_bytes(8)
        png = _minimal_png_bytes()
        case_id = str(uuid.uuid4())
        doc_id = str(uuid.uuid4())
        self.sb.storage.from_("raw-medical-docs").upload("GH-07-1010/Discharge_Summary.pdf", pdf8)
        old_p5_blur = "GH-07-1010/preprocessed/doc_p5_clean.png"
        self.sb.storage.from_("processed-previews").upload(old_p5_blur, png)

        pages = [_make_page(doc_id, i, blurry=(i == 5)) for i in range(1, 9)]
        ocr_doc = {
            "schema_version": SCHEMA_VERSION,
            "coordinate_system": dict(COORDINATE_SYSTEM),
            "claim_document_id": doc_id,
            "document_id": "Discharge_Summary",
            "detected_doc_category": "DISCHARGE_SUMMARY",
            "total_pages": 8,
            "document_status": "PARTIAL_RFI_RESCAN",
            "safe_downstream_text": "Pages 1-4 and 6-8",
            "full_raw_audit_text": "All pages",
            "audit_summary": {"AUTO": 7, "SUGGEST_CONFIRM": 0, "HUMAN_REVIEW": 1, "auto_blocks_held_by_page_rfi": 0},
            "pages": pages,
        }
        self.sb.tables["claims_cases"].append({
            "case_id": case_id,
            "case_number": "GH-07-1010",
            "hospital_reg_no": "City Hospital",
            "pipeline_stage": "RFI_RESCAN_REQUIRED",
            "uploaded_by_reviewer_id": self.uploader_id,
        })
        self.sb.tables["claim_documents"].append({
            "doc_id": doc_id,
            "case_id": case_id,
            "file_name": "Discharge_Summary.pdf",
            "raw_storage_path": "GH-07-1010/Discharge_Summary.pdf",
            "processing_status": "RFI_BLURRY_SCAN",
            "document_status": "RFI_RESCAN_REQUIRED",
            "total_pages": 8,
            "source_size_bytes": len(pdf8),
            "raw_ocr_json": ocr_doc,
            "uploaded_by_reviewer_id": self.uploader_id,
        })

        repo.sync_review_tasks_from_ocr(self.sb, case_id=case_id, doc_id=doc_id, ocr_doc=ocr_doc)

        rescans = self.client.get(f"/api/uploader/rescan-requests/?case_id={case_id}&status=OPEN").data["rescan_requests"]
        self.assertEqual(len(rescans), 1)
        self.assertEqual(rescans[0]["page_number"], 5)

        rep_file = SimpleUploadedFile("page5_clear.png", png, content_type="image/png")
        rep_resp = self.client.post(
            f"/api/uploader/documents/{doc_id}/pages/5/replacement/",
            {"file": rep_file, "reason": "Re-scanned page 5 clearly"},
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(rep_resp.status_code, 202)
        self.assertEqual(rep_resp.data["job"]["job_type"], "PAGE_REPROCESS")
        self.assertEqual(rep_resp.data["job"]["page_number"], 5)

        called_pages = []

        def fake_single_page(page_path, page_no, **kwargs):
            called_pages.append(page_no)
            p = _make_page(doc_id, page_no, blurry=False)
            p["preprocessed_image_path"] = f"GH-07-1010/preprocessed/doc_p{page_no}_replacement.png"
            p["text_blocks"][0]["raw_text"] = "Clear replacement OCR on page 5"
            p["text_blocks"][0]["downstream_value"] = "Clear replacement OCR on page 5"
            return p

        with patch("OCR_reader.supabase_runner.process_single_page_to_json", side_effect=fake_single_page), \
             patch("OCR_reader.supabase_runner.get_ocr_engine", return_value=object()), \
             patch("uploader.job_queue._run_case_pii_job", return_value=None):
            job = claim_next_job(case_id=case_id)
            staged_key = job.staging_key
            self.assertEqual(job.job_type, "PAGE_REPROCESS")
            execute_job(job, sb=self.sb)

        # CRITICAL: ONLY page 5 was OCR'd
        self.assertEqual(called_pages, [5])

        updated_doc = self.sb.tables["claim_documents"][0]
        updated_pages = updated_doc["raw_ocr_json"]["pages"]
        self.assertEqual(len(updated_pages), 8)
        for pno in (1, 2, 3, 4, 6, 7, 8):
            self.assertEqual(
                updated_pages[pno - 1]["text_blocks"][0]["raw_text"],
                f"Clinical text on page {pno}",
            )
        self.assertEqual(updated_pages[4]["text_blocks"][0]["raw_text"], "Clear replacement OCR on page 5")
        self.assertEqual(updated_pages[4]["page_action"], "PARTIAL_OR_FULL_EXTRACTION")

        # Original PDF untouched & single active processed PDF maintained (no multi-version bloat)
        self.assertEqual(updated_doc["raw_storage_path"], "GH-07-1010/Discharge_Summary.pdf")
        self.assertEqual(
            self.sb.storage.from_("raw-medical-docs").download("GH-07-1010/Discharge_Summary.pdf"),
            pdf8,
        )
        self.assertEqual(
            updated_doc["active_processed_storage_path"],
            f"GH-07-1010/processed/{doc_id}_active.pdf",
        )
        import pymupdf as fitz
        proc_pdf = fitz.open(
            stream=self.sb.storage.from_("raw-medical-docs").download(updated_doc["active_processed_storage_path"]),
            filetype="pdf",
        )
        self.assertEqual(len(proc_pdf), 8)
        proc_pdf.close()

        # Temporary staged file & old blurry page preview removed only after success
        self.assertNotIn(staged_key, self.sb.storage.buckets["raw-medical-docs"])
        self.assertNotIn(old_p5_blur, self.sb.storage.buckets["processed-previews"])

        # Rescan task resolved in document_review_tasks
        rescan_tasks = [t for t in self.sb.tables["document_review_tasks"] if t["task_type"] == "PAGE_RESCAN"]
        self.assertEqual(len(rescan_tasks), 1)
        self.assertEqual(rescan_tasks[0]["task_status"], "RESOLVED")
        self.assertEqual(rescan_tasks[0]["resolved_by"], self.uploader_id)

    # ------------------------------------------------------------------
    # Test D: Entire document replacement without reprocessing sibling docs
    # ------------------------------------------------------------------
    def test_d_full_document_replacement_leaves_unrelated_documents_untouched(self):
        csrf = self._login("coord@hospital.org")
        png = _minimal_png_bytes()
        case_id = str(uuid.uuid4())
        doc1_id = str(uuid.uuid4())
        doc2_id = str(uuid.uuid4())
        old_raw_key = "GH-07-1011/Bad_Scan.png"
        orig_bytes = png
        rep_bytes = _minimal_png_bytes() + b"\x00"
        self.sb.storage.from_("raw-medical-docs").upload(old_raw_key, orig_bytes)
        self.sb.tables["claims_cases"].append({
            "case_id": case_id,
            "case_number": "GH-07-1011",
            "hospital_reg_no": "City Hospital",
            "pipeline_stage": "PENDING_OCR",
            "uploaded_by_reviewer_id": self.uploader_id,
        })
        self.sb.tables["claim_documents"].extend([
            {
                "doc_id": doc1_id,
                "case_id": case_id,
                "file_name": "Bad_Scan.png",
                "raw_storage_path": old_raw_key,
                "processing_status": "RFI_BLURRY_SCAN",
                "document_status": "RFI_RESCAN_REQUIRED",
                "uploaded_by_reviewer_id": self.uploader_id,
            },
            {
                "doc_id": doc2_id,
                "case_id": case_id,
                "file_name": "Lab_Report.png",
                "raw_storage_path": "GH-07-1011/Lab_Report.png",
                "processing_status": "COMPLETED",
                "document_status": "COMPLETED",
                "raw_ocr_json": {"pages": [_make_page(doc2_id, 1)]},
                "uploaded_by_reviewer_id": self.uploader_id,
            },
        ])

        rep_resp = self.client.post(
            f"/api/uploader/documents/{doc1_id}/replacement/",
            {"file": SimpleUploadedFile("Clear_Scan.png", rep_bytes, content_type="image/png"), "reason": "Wrong scan uploaded"},
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(rep_resp.status_code, 202)
        # Original raw document path and bytes MUST remain preserved & immutable!
        doc1_after_upload = next(x for x in self.sb.tables["claim_documents"] if x["doc_id"] == doc1_id)
        self.assertEqual(doc1_after_upload["raw_storage_path"], old_raw_key)
        self.assertIn(old_raw_key, self.sb.storage.buckets["raw-medical-docs"])
        self.assertEqual(self.sb.storage.from_("raw-medical-docs").download(old_raw_key), orig_bytes)
        # Active processed path stores replacement file
        expected_active_key = f"GH-07-1011/processed/{doc1_id}_active.png"
        self.assertEqual(doc1_after_upload["active_processed_storage_path"], expected_active_key)
        self.assertEqual(self.sb.storage.from_("raw-medical-docs").download(expected_active_key), rep_bytes)
        self.assertIn("DOCUMENT_REPLACED", [a["action"] for a in self.sb.tables["uploader_audit_logs"]])

        ocr_calls = []

        def fake_doc_ocr(sb, cid, cn, did, force=False):
            ocr_calls.append(did)
            d = next(x for x in sb.tables["claim_documents"] if x["doc_id"] == did)
            out_doc = {
                "schema_version": SCHEMA_VERSION,
                "coordinate_system": dict(COORDINATE_SYSTEM),
                "claim_document_id": did,
                "document_id": "Clear_Scan",
                "detected_doc_category": "CLINICAL_NOTE",
                "total_pages": 1,
                "document_status": "AUTO_COMPLETE",
                "safe_downstream_text": "Replacement clear text",
                "full_raw_audit_text": "Replacement clear text",
                "audit_summary": {"AUTO": 1, "SUGGEST_CONFIRM": 0, "HUMAN_REVIEW": 0, "auto_blocks_held_by_page_rfi": 0},
                "pages": [_make_page(did, 1)],
            }
            d["raw_ocr_json"] = out_doc
            d["processing_status"] = "PENDING_PII"
            return {"status": "SUCCESS", "doc": out_doc}

        with patch("uploader.job_queue.process_single_document_by_id", side_effect=fake_doc_ocr), \
             patch("uploader.job_queue._run_case_pii_job", return_value=None):
            job = claim_next_job(case_id=case_id)
            execute_job(job, sb=self.sb)

        self.assertEqual(ocr_calls, [doc1_id])
        doc2 = next(x for x in self.sb.tables["claim_documents"] if x["doc_id"] == doc2_id)
        self.assertEqual(doc2["processing_status"], "COMPLETED")

    # ------------------------------------------------------------------
    # Test E & F: Missing-document RFI reopening + Partial RFI (1 of 3)
    # ------------------------------------------------------------------
    def _seed_rfi_case(self, missing_names: list[str]):
        case_id = str(uuid.uuid4())
        rfi_id = str(uuid.uuid4())
        doc_id = str(uuid.uuid4())
        self.sb.tables["claims_cases"].append({
            "case_id": case_id,
            "case_number": "GH-07-1010",
            "hospital_reg_no": "City Hospital",
            "pipeline_stage": "COMPLETED",
            "uploaded_by_reviewer_id": self.uploader_id,
        })
        self.sb.tables["claim_documents"].append({
            "doc_id": doc_id,
            "case_id": case_id,
            "file_name": "Discharge_Summary.pdf",
            "raw_storage_path": "GH-07-1010/Discharge_Summary.pdf",
            "processing_status": "COMPLETED",
            "document_status": "COMPLETED",
            "redacted_ocr_json": {"masked_text": "Discharge Summary"},
            "extracted_clinical_facts": {"diagnoses": [], "procedures": []},
            "uploaded_by_reviewer_id": self.uploader_id,
        })
        reqs = [
            {
                "requirement_id": f"REQ-{i:03d}",
                "document_name": name,
                "reason": f"{name} is mandatory for selected package.",
                "source_reference": "NHA HBP 2.2",
            }
            for i, name in enumerate(missing_names, 1)
        ]
        rfi_rec = {
            "rfi_id": rfi_id,
            "case_id": case_id,
            "case_number": "GH-07-1010",
            "matched_package_code": "SG017",
            "match_status": "matched",
            "rfi_status": "missing_documents",
            "missing_documents": list(missing_names),
            "rfi_message": "Additional Documentation Required",
            "rfi_payload": {
                "case_id": case_id,
                "case_number": "GH-07-1010",
                "selected_package_code": "SG017",
                "overall_status": "RFI_REQUIRED",
                "missing_documents": reqs,
                "recommended_not_mandatory": ["Anaesthesia Record"],
                "rfi": {"status": "DRAFT", "subject": "Additional Documentation Required", "requires_human_approval": True},
            },
        }
        self.sb.tables["rfi_records"].append(rfi_rec)
        items = repo.sync_rfi_missing_doc_items(self.sb, rfi_rec)
        return case_id, rfi_id, items

    def test_e_and_f_missing_document_rfi_reopens_case_and_supports_partial_completion(self):
        csrf = self._login("coord@hospital.org")
        png = _minimal_png_bytes()
        case_id, rfi_id, items = self._seed_rfi_case([
            "Operation Notes",
            "Histopathology Report",
            "Investigation Report",
        ])
        mandatory_items = [it for it in items if it["requirement_type"] == "MANDATORY"]
        conditional_items = [it for it in items if it["requirement_type"] == "CONDITIONAL"]
        self.assertEqual(len(mandatory_items), 3)
        self.assertEqual(len(conditional_items), 1)

        # Upload ONLY 1 of 3 missing documents -> Partial RFI
        op_item = mandatory_items[0]
        up_resp = self.client.post(
            f"/api/uploader/rfis/{rfi_id}/items/{op_item['item_id']}/upload/",
            {"file": SimpleUploadedFile("Operation_Notes.png", png, content_type="image/png")},
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(up_resp.status_code, 202)
        self.assertEqual(len(self.sb.tables["claims_cases"]), 1)
        self.assertIn("MISSING_DOCUMENT_UPLOADED", [a["action"] for a in self.sb.tables["uploader_audit_logs"]])

        def fake_ocr(sb, cid, cn, doc_id, force=False):
            d = next(x for x in sb.tables["claim_documents"] if x["doc_id"] == doc_id)
            out_doc = {
                "schema_version": SCHEMA_VERSION,
                "coordinate_system": dict(COORDINATE_SYSTEM),
                "claim_document_id": doc_id,
                "document_id": d["file_name"],
                "detected_doc_category": "CLINICAL_NOTE",
                "total_pages": 1,
                "document_status": "AUTO_COMPLETE",
                "safe_downstream_text": "Operative Notes content",
                "full_raw_audit_text": "Operative Notes content",
                "audit_summary": {"AUTO": 1, "SUGGEST_CONFIRM": 0, "HUMAN_REVIEW": 0, "auto_blocks_held_by_page_rfi": 0},
                "pages": [_make_page(doc_id, 1)],
            }
            d["raw_ocr_json"] = out_doc
            d["processing_status"] = "PENDING_PII"
            return {"status": "SUCCESS", "doc": out_doc}

        def fake_pii(sb, case_numbers, dry=False):
            for d in sb.tables["claim_documents"]:
                if d["processing_status"] == "PENDING_PII":
                    d["redacted_ocr_json"] = {"masked_text": "Operative Notes content"}
                    d["processing_status"] = "PENDING_FHIR"
            sb.tables["claims_cases"][0]["pipeline_stage"] = "PENDING_FHIR"

        def fake_extract(sb, fn, case_numbers, dry=False, force=False):
            for d in sb.tables["claim_documents"]:
                if d["processing_status"] == "PENDING_FHIR":
                    d["extracted_clinical_facts"] = {"diagnoses": [], "procedures": []}
                    d["processing_status"] = "COMPLETED"
            sb.tables["claims_cases"][0]["pipeline_stage"] = "COMPLETED"

        partial_team2_output = {
            "case_id": case_id,
            "case_number": "GH-07-1010",
            "medication_number": "MRN-1001",
            "diagnosis": "Acute Appendicitis",
            "procedure": "Appendicectomy",
            "hospital_name": "City Hospital",
            "package_match": {"status": "MATCHED", "selected_package_code": "SG017", "confidence_score": 0.92},
            "completeness": {
                "status": "INCOMPLETE",
                "requirements": [
                    {"requirement_id": "REQ-001", "document_name": "Operation Notes", "status": "PRESENT"},
                    {"requirement_id": "REQ-002", "document_name": "Histopathology Report", "status": "MISSING", "reason": "Mandatory report missing", "source_reference": "NHA HBP 2.2"},
                    {"requirement_id": "REQ-003", "document_name": "Investigation Report", "status": "MISSING", "reason": "Mandatory report missing", "source_reference": "NHA HBP 2.2"},
                ],
                "recommended_not_mandatory": ["Anaesthesia Record"],
            },
        }

        with patch("uploader.job_queue.process_single_document_by_id", side_effect=fake_ocr), \
             patch("squad2_pii.db_runner.run", side_effect=fake_pii), \
             patch("squad3_extractor.db_runner.run", side_effect=fake_extract), \
             patch("integration.service.get_team2_client", return_value=self.sb), \
             patch("integration.service._run_team2_for_case", return_value=partial_team2_output):
            process_pending_jobs(limit=20, case_id=case_id, sb=self.sb)

        self.assertIn("RFI_REOPENED_FOR_REEVALUATION", [a["action"] for a in self.sb.tables["uploader_audit_logs"]])

        self.assertEqual(self.sb.tables["rfi_records"][0]["rfi_status"], "missing_documents")
        self.assertEqual(self.sb.tables["rfi_records"][0]["missing_documents"], ["Histopathology Report", "Investigation Report"])
        items_after_partial = self.sb.tables["rfi_missing_doc_responses"]
        by_name = {it["document_name"]: it for it in items_after_partial}
        self.assertEqual(by_name["Operation Notes"]["fulfilment_status"], "VERIFIED")
        self.assertEqual(by_name["Histopathology Report"]["fulfilment_status"], "PENDING")
        self.assertEqual(by_name["Investigation Report"]["fulfilment_status"], "PENDING")
        self.assertEqual(
            self.client.get(f"/api/uploader/cases/{case_id}/").data["case"]["uploader_status"],
            "MISSING_DOCUMENTS",
        )

        # Upload remaining 2 documents
        for item_name, fname in [("Histopathology Report", "HPE.png"), ("Investigation Report", "Inv.png")]:
            target_item = by_name[item_name]
            r = self.client.post(
                f"/api/uploader/rfis/{rfi_id}/items/{target_item['item_id']}/upload/",
                {"file": SimpleUploadedFile(fname, png, content_type="image/png")},
                format="multipart",
                HTTP_X_CSRFTOKEN=csrf,
            )
            self.assertEqual(r.status_code, 202)

        complete_team2_output = {
            "case_id": case_id,
            "case_number": "GH-07-1010",
            "medication_number": "MRN-1001",
            "diagnosis": "Acute Appendicitis",
            "procedure": "Appendicectomy",
            "hospital_name": "City Hospital",
            "package_match": {"status": "MATCHED", "selected_package_code": "SG017", "confidence_score": 0.94},
            "completeness": {
                "status": "KNOWN_REQUIREMENTS_MET",
                "requirements": [
                    {"requirement_id": "REQ-001", "document_name": "Operation Notes", "status": "PRESENT"},
                    {"requirement_id": "REQ-002", "document_name": "Histopathology Report", "status": "PRESENT"},
                    {"requirement_id": "REQ-003", "document_name": "Investigation Report", "status": "PRESENT"},
                ],
                "recommended_not_mandatory": ["Anaesthesia Record"],
            },
        }

        with patch("uploader.job_queue.process_single_document_by_id", side_effect=fake_ocr), \
             patch("squad2_pii.db_runner.run", side_effect=fake_pii), \
             patch("squad3_extractor.db_runner.run", side_effect=fake_extract), \
             patch("integration.service.get_team2_client", return_value=self.sb), \
             patch("integration.service._run_team2_for_case", return_value=complete_team2_output):
            process_pending_jobs(limit=30, case_id=case_id, sb=self.sb)

        self.assertEqual(self.sb.tables["rfi_records"][0]["rfi_status"], "complete")
        self.assertEqual(self.sb.tables["rfi_records"][0]["missing_documents"], [])
        self.assertEqual(
            self.client.get(f"/api/uploader/cases/{case_id}/").data["case"]["uploader_status"],
            "COMPLETED",
        )
        # Single RFI record maintained (no duplicate RFIs created)
        self.assertEqual(len(self.sb.tables["rfi_records"]), 1)

    # ------------------------------------------------------------------
    # Test G: Idempotency, 7-day job purge, storage cleanup, org isolation & validation
    # ------------------------------------------------------------------
    def test_g_idempotency_retention_ownership_and_file_validation(self):
        case_id = str(uuid.uuid4())
        doc_id = str(uuid.uuid4())

        j1 = enqueue_job(case_id=case_id, doc_id=doc_id, job_type="DOCUMENT_OCR", idempotency_key=f"doc_ocr:{doc_id}:v1")
        j2 = enqueue_job(case_id=case_id, doc_id=doc_id, job_type="DOCUMENT_OCR", idempotency_key=f"doc_ocr:{doc_id}:v1")
        self.assertEqual(j1.job_id, j2.job_id)
        self.assertEqual(ProcessingJob.objects.count(), 1)

        claimed1 = claim_next_job(case_id=case_id)
        claimed2 = claim_next_job(case_id=case_id)
        self.assertIsNotNone(claimed1)
        self.assertIsNone(claimed2)

        # Retention cleanup: old COMPLETED deleted (>7d), recent COMPLETED & FAILED kept
        now = datetime.now(timezone.utc)
        old_done = ProcessingJob.objects.create(
            case_id=case_id,
            job_type="CASE_PII",
            status=ProcessingJob.Status.COMPLETED,
            completed_at=now - timedelta(days=10),
        )
        recent_done = ProcessingJob.objects.create(
            case_id=case_id,
            job_type="CASE_PII",
            status=ProcessingJob.Status.COMPLETED,
            completed_at=now - timedelta(days=1),
        )
        old_failed = ProcessingJob.objects.create(
            case_id=case_id,
            job_type="CASE_PII",
            status=ProcessingJob.Status.FAILED,
            completed_at=now - timedelta(days=20),
        )
        purged = cleanup_old_completed_jobs(retention_days=7)
        self.assertEqual(purged, 1)
        self.assertFalse(ProcessingJob.objects.filter(job_id=old_done.job_id).exists())
        self.assertTrue(ProcessingJob.objects.filter(job_id=recent_done.job_id).exists())
        self.assertTrue(ProcessingJob.objects.filter(job_id=old_failed.job_id).exists())

        # Temporary preprocessed PNG cleanup after PII masking
        temp_pre = "GH-CLEAN/preprocessed/p1.png"
        self.sb.storage.from_("processed-previews").upload(temp_pre, _minimal_png_bytes())
        self.sb.tables["claims_cases"].append({
            "case_id": case_id,
            "case_number": "GH-PRIVATE-01",
            "hospital_reg_no": "City Hospital",
            "uploaded_by_reviewer_id": self.uploader_id,
        })
        self.sb.tables["claim_documents"].append({
            "doc_id": doc_id,
            "case_id": case_id,
            "file_name": "doc.png",
            "processing_status": "PENDING_FHIR",
            "preview_storage_paths": [temp_pre],
            "raw_ocr_json": {"pages": [{"page_number": 1, "preprocessed_image_path": temp_pre}]},
            "redacted_ocr_json": {"masked_text": "doc clean text", "pages": []},
            "uploaded_by_reviewer_id": self.uploader_id,
        })
        _cleanup_after_pii_and_redaction(self.sb, case_id)
        self.assertNotIn(temp_pre, self.sb.storage.buckets["processed-previews"])
        self.assertIsNone(self.sb.tables["claim_documents"][0]["raw_ocr_json"])

        # Cross-organization access blocked (403)
        other_client = APIClient(enforce_csrf_checks=True)
        other_csrf = self._login("other@clinic.org", client=other_client)
        self.assertEqual(other_client.get(f"/api/uploader/cases/{case_id}/").status_code, 403)
        self.assertTrue(other_csrf)

        # Invalid magic-bytes PDF rejected
        coord_csrf = self._login("coord@hospital.org")
        bad_pdf = SimpleUploadedFile("fake.pdf", b"not actually a pdf", content_type="application/pdf")
        bad_resp = self.client.post(
            "/api/uploader/cases/upload/",
            {"case_number": "GH-BAD-01", "files": [bad_pdf]},
            format="multipart",
            HTTP_X_CSRFTOKEN=coord_csrf,
        )
        self.assertEqual(bad_resp.status_code, 400)
        self.assertEqual(bad_resp.data["status"], "INVALID_PDF_CONTENT")

    # ------------------------------------------------------------------
    # Test H: Medical Coordinator invitation provisioning, Reviewer preservation & Strict RBAC
    # ------------------------------------------------------------------
    def test_h_medical_coordinator_account_provisioning_and_strict_rbac(self):
        # 1. Admin creates an invitation specifically for a Medical Coordinator (UPLOADER)
        admin_client = APIClient(enforce_csrf_checks=True)
        admin_csrf = self._login("admin@hospital.org", client=admin_client)
        inv_resp = admin_client.post(
            "/api/auth/admin/invitations/",
            {
                "official_email": "newcoord@cityhospital.org",
                "organization_name": "City Hospital",
                "department": "Pre-Auth Desk",
                "role": "UPLOADER",
            },
            format="json",
            HTTP_X_CSRFTOKEN=admin_csrf,
        )
        self.assertEqual(inv_resp.status_code, 201)
        invite_token = inv_resp.data["invite_token"]

        # Register via existing Reviewer registration endpoint
        reg_client = APIClient(enforce_csrf_checks=True)
        reg_csrf = reg_client.get("/api/auth/csrf/").cookies["csrftoken"].value
        reg_resp = reg_client.post(
            "/api/auth/register/",
            {
                "invite_token": invite_token,
                "official_email": "newcoord@cityhospital.org",
                "full_name": "New Coordinator",
                "contact_number": "+15559990000",
                "organization_name": "City Hospital",
                "department": "Pre-Auth Desk",
                "password": "CoordinatorPass!2026",
                "confirm_password": "CoordinatorPass!2026",
            },
            format="json",
            HTTP_X_CSRFTOKEN=reg_csrf,
        )
        self.assertEqual(reg_resp.status_code, 201)
        created_user = reg_resp.data["reviewer"]
        self.assertEqual(created_user["role"], "UPLOADER")
        self.assertEqual(created_user["role_display"], "Medical Coordinator")
        self.assertTrue(uuid.UUID(created_user["reviewer_id"]))

        # Log in as the newly provisioned Medical Coordinator
        login_csrf = reg_client.get("/api/auth/csrf/").cookies["csrftoken"].value
        login_resp = reg_client.post(
            "/api/auth/login/",
            {"official_email": "newcoord@cityhospital.org", "password": "CoordinatorPass!2026"},
            format="json",
            HTTP_X_CSRFTOKEN=login_csrf,
        )
        self.assertEqual(login_resp.status_code, 200)

        # 2. Strict RBAC: UPLOADER cannot access Reviewer or Admin APIs
        self.assertEqual(reg_client.get("/api/uploader/dashboard/").status_code, 200)
        self.assertEqual(reg_client.get("/api/auth/admin/reviewers/").status_code, 403)
        self.assertEqual(reg_client.get("/api/pipeline/review/").status_code, 403)
        reg_csrf_after = reg_client.get("/api/auth/csrf/").cookies["csrftoken"].value
        self.assertEqual(
            reg_client.post(
                "/api/rfi/generate/",
                {"case_number": "GH-TEST"},
                format="json",
                HTTP_X_CSRFTOKEN=reg_csrf_after,
            ).status_code,
            403,
        )

        # 3. Strict RBAC: REVIEWER preserves auth & Reviewer routes, blocked from Uploader APIs
        rev_client = APIClient(enforce_csrf_checks=True)
        self._login("reviewer@insurer.org", client=rev_client)
        me_resp = rev_client.get("/api/auth/me/")
        self.assertEqual(me_resp.status_code, 200)
        self.assertEqual(me_resp.data["reviewer"]["role"], "REVIEWER")
        self.assertEqual(me_resp.data["reviewer"]["role_display"], "Reviewer")
        self.assertEqual(rev_client.get("/api/uploader/dashboard/").status_code, 403)
        with patch("rfi_api.views.get_primary_client", return_value=self.sb), \
             patch("rfi_api.views.get_review_queue", return_value=[]):
            self.assertEqual(rev_client.get("/api/pipeline/review/?case_number=GH-TEST").status_code, 200)

    # ------------------------------------------------------------------
    # Test I: Failed jobs retain retry files; raw_ocr_json cleared ONLY after downstream success
    # ------------------------------------------------------------------
    def test_i_failed_jobs_retain_retry_files_and_raw_ocr_cleared_only_after_success(self):
        csrf = self._login("coord@hospital.org")
        pdf2 = _multi_page_pdf_bytes(2)
        png = _minimal_png_bytes()
        case_id = str(uuid.uuid4())
        doc_id = str(uuid.uuid4())
        blurry_preview = "GH-RETRY-01/preprocessed/doc_p2_clean.png"
        self.sb.storage.from_("raw-medical-docs").upload("GH-RETRY-01/Doc.pdf", pdf2)
        self.sb.storage.from_("processed-previews").upload(blurry_preview, png)

        ocr_doc = {
            "schema_version": SCHEMA_VERSION,
            "coordinate_system": dict(COORDINATE_SYSTEM),
            "claim_document_id": doc_id,
            "document_id": "Doc",
            "detected_doc_category": "DISCHARGE_SUMMARY",
            "total_pages": 2,
            "document_status": "PARTIAL_RFI_RESCAN",
            "safe_downstream_text": "Page 1 text",
            "full_raw_audit_text": "Page 1 text",
            "audit_summary": {"AUTO": 1, "SUGGEST_CONFIRM": 0, "HUMAN_REVIEW": 1, "auto_blocks_held_by_page_rfi": 0},
            "pages": [
                _make_page(doc_id, 1, blurry=False),
                {**_make_page(doc_id, 2, blurry=True), "preprocessed_image_path": blurry_preview},
            ],
        }
        self.sb.tables["claims_cases"].append({
            "case_id": case_id,
            "case_number": "GH-RETRY-01",
            "hospital_reg_no": "City Hospital",
            "pipeline_stage": "RFI_RESCAN_REQUIRED",
            "uploaded_by_reviewer_id": self.uploader_id,
        })
        self.sb.tables["claim_documents"].append({
            "doc_id": doc_id,
            "case_id": case_id,
            "file_name": "Doc.pdf",
            "raw_storage_path": "GH-RETRY-01/Doc.pdf",
            "processing_status": "RFI_BLURRY_SCAN",
            "document_status": "RFI_RESCAN_REQUIRED",
            "preview_storage_paths": [blurry_preview],
            "raw_ocr_json": ocr_doc,
            "uploaded_by_reviewer_id": self.uploader_id,
        })
        repo.sync_review_tasks_from_ocr(self.sb, case_id=case_id, doc_id=doc_id, ocr_doc=ocr_doc)

        # Submit page 2 replacement
        rep_resp = self.client.post(
            f"/api/uploader/documents/{doc_id}/pages/2/replacement/",
            {"file": SimpleUploadedFile("p2_clear.png", png, content_type="image/png")},
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(rep_resp.status_code, 202)
        job = claim_next_job(case_id=case_id)
        staged_key = job.staging_key

        # 1. Fail PAGE_REPROCESS -> staged_key, blurry preview, and raw_ocr_json MUST NOT be deleted
        with patch("uploader.job_queue.reprocess_single_page_by_id", side_effect=RuntimeError("Transient OCR failure")):
            failed_job = execute_job(job, sb=self.sb)
        self.assertEqual(failed_job.status, ProcessingJob.Status.FAILED)
        self.assertIn(staged_key, self.sb.storage.buckets["raw-medical-docs"])
        self.assertIn(blurry_preview, self.sb.storage.buckets["processed-previews"])
        self.assertIsNotNone(self.sb.tables["claim_documents"][0]["raw_ocr_json"])

        # 2. Retry failed job cleanly -> succeeds, cleans up staged_key & blurry preview, preserves raw PDF
        def ok_page_reprocess(sb, cid, cn, did, pno, rep_bytes, fname):
            new_p2 = _make_page(did, 2, blurry=False)
            new_p2["preprocessed_image_path"] = "GH-RETRY-01/preprocessed/doc_p2_clear.png"
            doc_row = sb.tables["claim_documents"][0]
            doc_row["raw_ocr_json"]["pages"][1] = new_p2
            doc_row["processing_status"] = "PENDING_PII"
            doc_row["preview_storage_paths"] = [
                "GH-RETRY-01/preprocessed/doc_p1_clean.png",
                "GH-RETRY-01/preprocessed/doc_p2_clear.png",
            ]
            return {
                "status": "SUCCESS",
                "doc": doc_row["raw_ocr_json"],
                "active_processed_storage_path": f"GH-RETRY-01/processed/{did}_active.pdf",
            }

        self.sb.storage.from_("processed-previews").upload("GH-RETRY-01/preprocessed/doc_p1_clean.png", png)
        self.sb.storage.from_("processed-previews").upload("GH-RETRY-01/preprocessed/doc_p2_clear.png", png)

        # Fail CASE_PII first so we verify raw_ocr_json is NOT cleared while PII fails!
        retry_job = claim_next_job(case_id=case_id, retry_failed=True)
        self.assertIsNotNone(retry_job)
        with patch("uploader.job_queue.reprocess_single_page_by_id", side_effect=ok_page_reprocess):
            ok_page_job = execute_job(retry_job, sb=self.sb)
        self.assertEqual(ok_page_job.status, ProcessingJob.Status.COMPLETED)
        self.assertNotIn(staged_key, self.sb.storage.buckets["raw-medical-docs"])
        self.assertNotIn(blurry_preview, self.sb.storage.buckets["processed-previews"])
        self.assertIn("GH-RETRY-01/Doc.pdf", self.sb.storage.buckets["raw-medical-docs"])
        self.assertIsNotNone(self.sb.tables["claim_documents"][0]["raw_ocr_json"])

        pii_job = claim_next_job(case_id=case_id)
        self.assertEqual(pii_job.job_type, "CASE_PII")
        with patch("squad2_pii.db_runner.run", side_effect=RuntimeError("NER model timeout")):
            failed_pii = execute_job(pii_job, sb=self.sb)
        self.assertEqual(failed_pii.status, ProcessingJob.Status.FAILED)
        self.assertIsNotNone(self.sb.tables["claim_documents"][0]["raw_ocr_json"])

        # 3. Retry CASE_PII + CASE_EXTRACTION -> raw_ocr_json cleared ONLY after redaction succeeds,
        # while redacted_ocr_json & extracted_clinical_facts remain preserved for reviewers
        def ok_pii(sb, case_numbers, dry=False):
            d = sb.tables["claim_documents"][0]
            d["redacted_ocr_json"] = {
                "masked_text": "Redacted page 1 and 2",
                "total_pages": 2,
                "pages": [
                    {"page_number": 1, "masked_image_path": "masked/GH-RETRY-01/p1.png", "text_blocks": []},
                    {"page_number": 2, "masked_image_path": "masked/GH-RETRY-01/p2.png", "text_blocks": []},
                ],
            }
            d["processing_status"] = "PENDING_FHIR"
            sb.tables["claims_cases"][0]["pipeline_stage"] = "PENDING_FHIR"

        def ok_extract(sb, fn, case_numbers, dry=False, force=False):
            d = sb.tables["claim_documents"][0]
            d["extracted_clinical_facts"] = {"diagnoses": ["Appendicitis"], "procedures": ["Appendicectomy"]}
            d["processing_status"] = "COMPLETED"
            sb.tables["claims_cases"][0]["pipeline_stage"] = "COMPLETED"

        with patch("squad2_pii.db_runner.run", side_effect=ok_pii), \
             patch("squad3_extractor.db_runner.run", side_effect=ok_extract), \
             patch("uploader.job_queue.generate_or_get_rfi", return_value={"rfi_record": {}}):
            process_pending_jobs(limit=10, case_id=case_id, retry_failed=True, sb=self.sb)

        final_doc = self.sb.tables["claim_documents"][0]
        self.assertIsNone(final_doc["raw_ocr_json"])
        self.assertTrue(final_doc["is_raw_pii_purged"])
        self.assertIsInstance(final_doc["redacted_ocr_json"], dict)
        self.assertEqual(final_doc["extracted_clinical_facts"]["diagnoses"], ["Appendicitis"])
        self.assertEqual(final_doc["raw_storage_path"], "GH-RETRY-01/Doc.pdf")
        self.assertEqual(self.sb.storage.from_("raw-medical-docs").download("GH-RETRY-01/Doc.pdf"), pdf2)

    # ------------------------------------------------------------------
    # Test J: Canonical persistence — no UploaderKVRecord fallback, no duplicate storage
    # ------------------------------------------------------------------
    def test_j_canonical_persistence_no_duplicate_storage_or_silent_fallback(self):
        self.assertFalse(hasattr(uploader_models, "UploaderKVRecord"))
        self.assertNotIn("processing_jobs", self.sb.tables)

        self._login("coord@hospital.org")

        class _MissingSchemaQuery:
            def select(self, *_a):
                return self

            def eq(self, *_a):
                return self

            def order(self, *_a, **_kw):
                return self

            def execute(self):
                raise RuntimeError("PGRST205: Could not find the table 'public.document_review_tasks'")

        orig_table = self.sb.table

        def broken_table(name):
            if name == "document_review_tasks":
                return _MissingSchemaQuery()
            return orig_table(name)

        self.sb.tables["claims_cases"].append({
            "case_id": str(uuid.uuid4()),
            "case_number": "GH-ERR-01",
            "hospital_reg_no": "City Hospital",
            "uploaded_by_reviewer_id": self.uploader_id,
        })

        with patch.object(self.sb, "table", side_effect=broken_table):
            resp = self.client.get("/api/uploader/dashboard/")
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.data["status"], "SUPABASE_UNAVAILABLE")

    # ------------------------------------------------------------------
    # Test K: Dashboard Two-Section Upload (Patient Photo + Medical Docs together,
    # random filename, zero OCR text, incidental PII, Team 2 recognition & missing-doc RFI)
    # ------------------------------------------------------------------
    def test_k_dashboard_patient_photo_and_medical_docs_e2e(self):
        import os
        import sys
        from pathlib import Path

        team2_dir = Path(__file__).resolve().parents[2] / "sprint-2-team2"
        if str(team2_dir) not in sys.path:
            sys.path.insert(0, str(team2_dir))
        from pkg_engine.catalog import Catalog
        from pkg_engine.verify import classify, verify

        csrf = self._login("coord@hospital.org")

        class _DispatchEngine:
            def __init__(self, *, photo_incidental_pii=False):
                self.photo_incidental_pii = photo_incidental_pii

            def predict(self, img_path):
                name = Path(str(img_path)).name.lower()
                if "discharge" in name:
                    return [{
                        "rec_texts": [
                            "DISCHARGE SUMMARY",
                            "Diagnosis: Right Inguinal Hernia",
                            "Procedure: Right Inguinal Hernia Repair - Open (SG050A)",
                        ],
                        "rec_scores": [0.97, 0.96, 0.95],
                        "dt_polys": [
                            [[10, 10], [220, 10], [220, 30], [10, 30]],
                            [[10, 40], [240, 40], [240, 60], [10, 60]],
                            [[10, 70], [260, 70], [260, 90], [10, 90]],
                        ],
                    }]
                if "lab" in name or "operative" in name:
                    return [{
                        "rec_texts": ["OPERATIVE NOTES", "Right Inguinal Hernia Repair - Open"],
                        "rec_scores": [0.96, 0.95],
                        "dt_polys": [
                            [[10, 10], [220, 10], [220, 30], [10, 30]],
                            [[10, 40], [260, 40], [260, 60], [10, 60]],
                        ],
                    }]
                if self.photo_incidental_pii:
                    return [{
                        "rec_texts": ["Patient Name: Rajesh Patel"],
                        "rec_scores": [0.96],
                        "dt_polys": [[[10, 10], [200, 10], [200, 35], [10, 35]]],
                    }]
                return [{"rec_texts": [], "rec_scores": [], "dt_polys": []}]

        extracted_texts = []

        from types import SimpleNamespace

        def fake_llm_extract(text):
            extracted_texts.append(text)
            if "Rajesh Patel" in text:
                raise AssertionError("Clinical extractor should NOT be invoked on PATIENT_PHOTO!")
            facts_payload = {
                "diagnoses": [{"name": "Right Inguinal Hernia", "icd_code": None, "evidence": text[:40]}],
                "procedures": [{"name": "Right Inguinal Hernia Repair - Open (SG050A)", "code": "SG050A", "evidence": text[:40]}],
                "admission_date": "2026-12-01",
                "discharge_date": "2026-12-03",
            }
            return SimpleNamespace(model_dump=lambda **_kw: dict(facts_payload))

        # Scenarios 1, 2, 3, 4, 8, 9, 10, 12:
        # Submit random-filename JPG/PNG patient photo + multiple medical docs together via /api/uploader/cases/upload/
        for idx, (photo_name, ctype, incidental_pii) in enumerate([
            ("6b7ed698713c09ad9e6afc7dcb996a09.jpg", "image/jpeg", False),
            ("a1b2c3d4e5f6.png", "image/png", True),
        ], start=1):
            case_no = f"SG050-DASH-{idx}-{uuid.uuid4().hex[:6]}"
            payload = {
                "case_number": case_no,
                "patient_pseudo_id": f"PAT-{idx}",
                "patient_photo": SimpleUploadedFile(photo_name, _textured_photo_bytes("PNG" if ctype == "image/png" else "JPEG"), content_type=ctype),
                "files": [
                    SimpleUploadedFile("Discharge_Summary.png", _textured_photo_bytes("PNG"), content_type="image/png"),
                    SimpleUploadedFile("Operative_Notes.png", _textured_photo_bytes("PNG"), content_type="image/png"),
                ],
            }
            resp = self.client.post(
                "/api/uploader/cases/upload/",
                payload,
                format="multipart",
                HTTP_X_CSRFTOKEN=csrf,
            )
            self.assertEqual(resp.status_code, 202)
            case_id = resp.data["case"]["case_id"]
            self.assertEqual(len(resp.data["documents"]), 3)
            self.assertTrue(all(d["case_id"] == case_id for d in resp.data["documents"]))

            photo_doc_meta = next(d for d in resp.data["documents"] if d["file_name"] == photo_name)
            self.assertEqual(photo_doc_meta["document_kind"], "PATIENT_PHOTO")
            self.assertEqual(photo_doc_meta["detected_doc_category"], "PATIENT_PHOTO")
            # Not marked verified/completed merely upon upload
            self.assertEqual(photo_doc_meta["uploader_status"], "QUEUED")

            raw_photo_row = repo.get_document(self.sb, photo_doc_meta["doc_id"])
            self.assertEqual(raw_photo_row["audit_summary"]["document_kind"], "PATIENT_PHOTO")

            with patch.dict(os.environ, {"PII_ALLOW_NO_NER": "1", "PII_VERIFY_IMAGES": "0"}), \
                 patch("integration.service.get_primary_client", return_value=self.sb), \
                 patch("integration.service.get_team2_client", return_value=self.sb), \
                 patch("OCR_reader.supabase_runner.get_ocr_engine", return_value=_DispatchEngine(photo_incidental_pii=incidental_pii)), \
                 patch("squad3_extractor.extractor.extract_clinical_facts", side_effect=fake_llm_extract):
                process_pending_jobs(limit=30, case_id=case_id, sb=self.sb)

            final_photo = repo.get_document(self.sb, photo_doc_meta["doc_id"])
            self.assertEqual(final_photo["processing_status"], "COMPLETED")
            self.assertEqual(final_photo["redacted_ocr_json"]["doc_category"], "PATIENT_PHOTO")
            self.assertTrue(final_photo["extracted_clinical_facts"].get("visual_document"))
            self.assertEqual(repo.list_review_tasks(self.sb, doc_id=str(final_photo["doc_id"]), task_type="PAGE_RESCAN"), [])
            if incidental_pii:
                self.assertGreaterEqual(final_photo["redacted_ocr_json"]["total_redactions"], 1)
                self.assertNotIn("Rajesh Patel", final_photo["redacted_ocr_json"]["masked_text"])

            # Normal medical docs still ran OCR & extraction
            for med_name in ("Discharge_Summary.png", "Operative_Notes.png"):
                med_row = next(d for d in repo.list_case_documents(self.sb, case_id) if d["file_name"] == med_name)
                self.assertEqual(med_row["processing_status"], "COMPLETED")
                self.assertNotEqual(med_row["redacted_ocr_json"]["doc_category"], "PATIENT_PHOTO")

            # Team 2 recognized PATIENT_PHOTO despite random filename -> zero missing docs for SG050
            case_detail = self.client.get(f"/api/uploader/cases/{case_id}/").data
            self.assertEqual(case_detail["case"]["uploader_status"], "COMPLETED")
            rfi_recs = repo.list_rfi_records(self.sb, case_id=case_id)
            self.assertEqual(rfi_recs[0]["rfi_status"], "complete")
            self.assertEqual(rfi_recs[0]["missing_documents"], [])

        # Scenarios 6, 7 & 13: Submit medical documents WITHOUT a photograph -> Team 2 reports Patient photograph missing in RFI
        no_photo_resp = self.client.post(
            "/api/uploader/cases/upload/",
            {
                "case_number": f"SG050-NOPHOTO-{uuid.uuid4().hex[:6]}",
                "files": [SimpleUploadedFile("Discharge_Summary.png", _textured_photo_bytes("PNG"), content_type="image/png")],
            },
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(no_photo_resp.status_code, 202)
        np_case_id = no_photo_resp.data["case"]["case_id"]
        with patch.dict(os.environ, {"PII_ALLOW_NO_NER": "1", "PII_VERIFY_IMAGES": "0"}), \
             patch("integration.service.get_primary_client", return_value=self.sb), \
             patch("integration.service.get_team2_client", return_value=self.sb), \
             patch("OCR_reader.supabase_runner.get_ocr_engine", return_value=_DispatchEngine()), \
             patch("squad3_extractor.extractor.extract_clinical_facts", side_effect=fake_llm_extract):
            process_pending_jobs(limit=30, case_id=np_case_id, sb=self.sb)

        np_rfi = repo.list_rfi_records(self.sb, case_id=np_case_id)[0]
        self.assertEqual(np_rfi["rfi_status"], "missing_documents")
        self.assertIn("Patient photograph", np_rfi["missing_documents"])

        # Adding Patient Photograph via Case Workspace endpoint reopens & resolves the missing photograph RFI cleanly without duplicate RFIs
        add_photo_resp = self.client.post(
            f"/api/uploader/cases/{np_case_id}/documents/",
            {"patient_photo": SimpleUploadedFile("fallback_random.jpg", _textured_photo_bytes("JPEG"), content_type="image/jpeg")},
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(add_photo_resp.status_code, 202)
        with patch.dict(os.environ, {"PII_ALLOW_NO_NER": "1", "PII_VERIFY_IMAGES": "0"}), \
             patch("integration.service.get_primary_client", return_value=self.sb), \
             patch("integration.service.get_team2_client", return_value=self.sb), \
             patch("OCR_reader.supabase_runner.get_ocr_engine", return_value=_DispatchEngine()), \
             patch("squad3_extractor.extractor.extract_clinical_facts", side_effect=fake_llm_extract):
            process_pending_jobs(limit=30, case_id=np_case_id, sb=self.sb)

        np_rfis_after = repo.list_rfi_records(self.sb, case_id=np_case_id)
        self.assertEqual(len(np_rfis_after), 1)
        self.assertEqual(np_rfis_after[0]["rfi_status"], "complete")
        self.assertEqual(np_rfis_after[0]["missing_documents"], [])

        # Preserve treatment_photos rule for SE020 alongside patient_photo
        self.assertEqual(classify("random123.jpg", "", doc_category="PATIENT_PHOTO"), "PHOTO")
        cat = Catalog()
        se020 = next(e for e in cat.entries if e["package_code"] == "SE020")
        checklist = verify(se020, [{"file_name": "random123.jpg", "text": "", "type": "PHOTO"}], None)
        by_id = {c["id"]: c for c in checklist}
        self.assertEqual(by_id["patient_photo"]["status"], "PRESENT")
        self.assertEqual(by_id["stage_photos"]["status"], "NEEDS_REVIEW")

    # ------------------------------------------------------------------
    # Test L: Photo validation & edge cases — corrupt/PDF photo, blank image,
    # duplicate photo blocking, normal medical OCR zero-text rescan preserved
    # ------------------------------------------------------------------
    def test_l_dashboard_photo_validation_duplicates_blank_and_normal_ocr_preserved(self):
        from pathlib import Path
        from OCR_reader.ocr_pipeline import process_document_to_json
        from PIL import Image
        import tempfile

        csrf = self._login("coord@hospital.org")
        valid_jpg = _textured_photo_bytes("JPEG")

        # Scenario 5a: Corrupted image rejected (400 INVALID_IMAGE_CONTENT)
        corrupt_resp = self.client.post(
            "/api/uploader/cases/upload/",
            {
                "case_number": "SG050-VAL-01",
                "patient_photo": SimpleUploadedFile("bad.jpg", b"\xff\xd8\xffcorrupted-bytes-only", content_type="image/jpeg"),
                "files": [SimpleUploadedFile("ds.pdf", _multi_page_pdf_bytes(1), content_type="application/pdf")],
            },
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(corrupt_resp.status_code, 400)
        self.assertEqual(corrupt_resp.data["status"], "INVALID_IMAGE_CONTENT")
        self.assertEqual(len(self.sb.tables["claim_documents"]), 0)

        # Scenario 5b: PDF rejected for dedicated Patient Photograph field (400 UNSUPPORTED_FILE_TYPE)
        pdf_photo_resp = self.client.post(
            "/api/uploader/cases/upload/",
            {
                "case_number": "SG050-VAL-01",
                "patient_photo": SimpleUploadedFile("not_photo.pdf", _multi_page_pdf_bytes(1), content_type="application/pdf"),
            },
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(pdf_photo_resp.status_code, 400)
        self.assertEqual(pdf_photo_resp.data["status"], "UNSUPPORTED_FILE_TYPE")

        # Scenario 5c: Blank image uploaded as patient_photo fails quality check (IMAGE_QUALITY_FAIL -> RFI_BLURRY_SCAN, NOT COMPLETED)
        blank_buf = BytesIO()
        Image.new("RGB", (300, 300), color=(255, 255, 255)).save(blank_buf, format="PNG")
        blank_up = self.client.post(
            "/api/uploader/cases/upload/",
            {
                "case_number": "SG050-BLANK-01",
                "patient_photo": SimpleUploadedFile("blank_face.png", blank_buf.getvalue(), content_type="image/png"),
            },
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(blank_up.status_code, 202)
        blank_case_id = blank_up.data["case"]["case_id"]
        blank_doc_id = blank_up.data["documents"][0]["doc_id"]

        class _ZeroEngine:
            def predict(self, _p):
                return [{"rec_texts": [], "rec_scores": [], "dt_polys": []}]

        with patch("OCR_reader.supabase_runner.get_ocr_engine", return_value=_ZeroEngine()):
            execute_job(claim_next_job(case_id=blank_case_id), sb=self.sb)

        blank_doc = repo.get_document(self.sb, blank_doc_id)
        self.assertEqual(blank_doc["processing_status"], "RFI_BLURRY_SCAN")
        self.assertIn("IMAGE_QUALITY_FAIL", blank_doc["rfi_reason"])
        self.assertNotIn("NO_TEXT_DETECTED", blank_doc["rfi_reason"])

        # Re-uploading valid photograph for the rejected case supersedes old rescan task & preserves original raw file
        orig_raw_path = blank_doc["raw_storage_path"]
        fix_up = self.client.post(
            f"/api/uploader/cases/{blank_case_id}/documents/",
            {"patient_photo": SimpleUploadedFile("clear_face_99.jpg", valid_jpg, content_type="image/jpeg")},
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(fix_up.status_code, 202)
        self.assertIn(orig_raw_path, self.sb.storage.buckets["raw-medical-docs"])
        self.assertTrue(all(t["task_status"] == "SUPERSEDED" for t in repo.list_review_tasks(self.sb, doc_id=blank_doc_id)))

        with patch("OCR_reader.supabase_runner.get_ocr_engine", return_value=_ZeroEngine()), \
             patch("uploader.job_queue._run_case_pii_job", return_value=None):
            execute_job(claim_next_job(case_id=blank_case_id), sb=self.sb)
        self.assertEqual(repo.get_document(self.sb, blank_doc_id)["processing_status"], "PENDING_PII")

        # Scenario 11: Duplicate patient photograph submission blocked (even with a different random filename!)
        dup_photo_resp = self.client.post(
            f"/api/uploader/cases/{blank_case_id}/documents/",
            {"patient_photo": SimpleUploadedFile("another_random_name.jpg", valid_jpg, content_type="image/jpeg")},
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(dup_photo_resp.status_code, 409)
        self.assertEqual(dup_photo_resp.data["status"], "DUPLICATE_PATIENT_PHOTO")

        # Same file submitted in both patient_photo and files in one request rejected (400 DUPLICATE_DOCUMENT_ID)
        same_slug_resp = self.client.post(
            "/api/uploader/cases/upload/",
            {
                "case_number": "SG050-DUPBATCH",
                "patient_photo": SimpleUploadedFile("same_file.jpg", valid_jpg, content_type="image/jpeg"),
                "files": [SimpleUploadedFile("same_file.jpg", valid_jpg, content_type="image/jpeg")],
            },
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(same_slug_resp.status_code, 400)
        self.assertEqual(same_slug_resp.data["status"], "DUPLICATE_DOCUMENT_ID")

        # Document replacement of a PATIENT_PHOTO still rejects PDF files
        pdf_replace = self.client.post(
            f"/api/uploader/documents/{blank_doc_id}/replacement/",
            {"file": SimpleUploadedFile("wrong.pdf", _multi_page_pdf_bytes(1), content_type="application/pdf")},
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(pdf_replace.status_code, 400)
        self.assertEqual(pdf_replace.data["status"], "UNSUPPORTED_FILE_TYPE")

        # Scenario 10: Normal medical documents still use full OCR + NO_TEXT_DETECTED validation
        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "Discharge_Summary.png"
            img_path.write_bytes(valid_jpg)

            class _TextDocEngine:
                def predict(self, _p):
                    return [{
                        "rec_texts": ["DISCHARGE SUMMARY", "Diagnosis: Inguinal Hernia"],
                        "rec_scores": [0.97, 0.96],
                        "dt_polys": [
                            [[10, 10], [200, 10], [200, 30], [10, 30]],
                            [[10, 40], [240, 40], [240, 65], [10, 65]],
                        ],
                    }]

            ok_doc = process_document_to_json(str(img_path), output_dir=Path(tmp) / "ok", ocr_engine=_TextDocEngine())
            self.assertEqual(ok_doc["document_status"], "AUTO_COMPLETE")
            self.assertEqual(ok_doc["pages"][0]["rfi_reasons"], [])

            bad_med_doc = process_document_to_json(str(img_path), output_dir=Path(tmp) / "notext", ocr_engine=_ZeroEngine())
            self.assertEqual(bad_med_doc["document_status"], "RFI_RESCAN_REQUIRED")
            self.assertIn("NO_TEXT_DETECTED", bad_med_doc["pages"][0]["rfi_reasons"])
            self.assertEqual(bad_med_doc["pages"][0]["page_action"], "TRIGGER_PAGE_RFI_RESCAN")


class RetryBacklogTests(TestCase):
    def test_exhausted_jobs_do_not_hide_pending_work(self):
        from uploader.job_queue import claim_next_job
        case = uuid.uuid4()
        for _ in range(11):
            ProcessingJob.objects.create(case_id=case, job_type="CASE_EXTRACTION", status="FAILED",
                                         retry_count=3, max_retries=3)
        pending = ProcessingJob.objects.create(case_id=case, job_type="CASE_EXTRACTION")
        self.assertEqual(claim_next_job(case_id=case, retry_failed=True).job_id, pending.job_id)
        self.assertIsNone(claim_next_job(case_id=case, retry_failed=True))
