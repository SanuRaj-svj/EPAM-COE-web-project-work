import os
from unittest.mock import patch
import uuid

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from auth_api.principal import ReviewerPrincipal
from integration.service import IntegrationError
from policy_intelligence.models import PolicyClause, PolicyDocument


class GenerateRFITests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.env_patch = patch.dict(os.environ, {"RFI_API_KEY": "test-secret"})
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.client.credentials(HTTP_X_API_KEY="test-secret")

    @patch("rfi_api.views.process_case_pipeline")
    def test_accepts_case_id(self, mocked):
        payload = {
            "overall_status": "RFI_REQUIRED",
            "case_id": "6a095560-7a9c-40ed-8282-bf34f09d4dd2",
        }
        mocked.return_value = {
            "success": True,
            "status": "ALREADY_EXISTS",
            "rfi_record": {"case_id": payload["case_id"], "rfi_payload": payload},
        }
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_id": payload["case_id"]},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, payload)
        mocked.assert_called_once_with(case_id=payload["case_id"], case_number=None)

    @patch("rfi_api.views.process_case_pipeline")
    def test_accepts_case_number(self, mocked):
        payload = {"overall_status": "RFI_REQUIRED", "case_number": "SP-02-001"}
        mocked.return_value = {
            "success": True,
            "status": "CREATED",
            "rfi_record": {"rfi_payload": payload},
            "_http_status": 201,
        }
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-001"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data, payload)
        mocked.assert_called_once_with(case_id=None, case_number="SP-02-001")

    @patch("rfi_api.views.process_case_pipeline")
    @patch("rfi_api.views.intake_uploaded_case")
    def test_uploads_files_and_starts_pipeline(self, intake_mock, pipeline_mock):
        upload = SimpleUploadedFile(
            "discharge_summary.pdf",
            b"synthetic document content",
            content_type="application/pdf",
        )
        intake_mock.return_value = {"uploaded": ["discharge_summary.pdf"]}
        pipeline_mock.return_value = {
            "success": True,
            "status": "PENDING_HUMAN_REVIEW",
            "case_number": "SP-02-002",
            "_http_status": 202,
        }
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-002", "files": [upload]},
            format="multipart",
        )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["intake"], {"uploaded": ["discharge_summary.pdf"]})
        intake_mock.assert_called_once()
        pipeline_mock.assert_called_once_with(case_id=None, case_number="SP-02-002")

    def test_requires_identifier(self):
        response = self.client.post("/api/rfi/generate/", {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_requires_api_key(self):
        client = APIClient()
        response = client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-001"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_rejects_invalid_uuid(self):
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_id": "not-a-uuid"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    @patch("rfi_api.views.process_case_pipeline")
    def test_pipeline_conflict_is_returned(self, mocked):
        mocked.side_effect = IntegrationError(
            409,
            "CASE_NOT_READY",
            "The case has not reached the completed stage.",
        )
        response = self.client.post(
            "/api/rfi/generate/",
            {"case_number": "SP-02-001"},
            format="json",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["status"], "CASE_NOT_READY")

    @patch("rfi_api.views.connection")
    def test_health_check_does_not_require_api_key(self, mocked_connection):
        mocked_connection.cursor.return_value.__enter__.return_value.execute.return_value = None

        response = APIClient().get("/api/health/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "healthy")


class _MockQuery:
    def __init__(self, rows):
        self._rows = list(rows)

    def select(self, *_a, **_kw):
        return self

    def eq(self, col, val):
        self._rows = [r for r in self._rows if str(r.get(col)) == str(val)]
        return self

    def order(self, *_a, **_kw):
        return self

    def execute(self):
        return type("Resp", (), {"data": list(self._rows)})()


class _MockSupabase:
    def __init__(self, tables):
        self.tables = tables

    def table(self, name):
        return _MockQuery(self.tables.get(name, []))


class ReviewerDashboardAPITests(TestCase):
    def setUp(self):
        self.case_id = str(uuid.uuid4())
        self.reviewer = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="reviewer@insurer.org",
            full_name="Asha Reviewer",
            contact_number="9999999999",
            organization_name="Star Health",
            department="Claims",
            employee_id="REV-01",
            role="REVIEWER",
            account_status="ACTIVE",
        )
        self.uploader = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="coord@hospital.org",
            full_name="Hospital Coordinator",
            contact_number="8888888888",
            organization_name="City Hospital",
            department="Medical Records",
            employee_id="MED-01",
            role="UPLOADER",
            account_status="ACTIVE",
        )
        doc = PolicyDocument.objects.create(
            insurer_name="Sample Insurer",
            product_name="Elevate",
            policy_version="v1",
            original_filename="policy.pdf",
            file_size_bytes=100,
            sha256="a" * 64,
            storage_key="policy-documents/policy.pdf",
            status=PolicyDocument.Status.COMPLETED,
        )
        PolicyClause.objects.create(
            document=doc,
            candidate_id="C-101",
            clause_number="3.4",
            exact_text="Surgical repair of a hernia is covered when performed during hospitalisation.",
            normalized_text="Surgical repair of a hernia is covered when performed during hospitalisation.",
            page_start=7,
            page_end=7,
            primary_category="COVERAGE",
            review_status="APPROVED",
        )
        self.sb = _MockSupabase({
            "claims_cases": [
                {
                    "case_id": self.case_id,
                    "case_number": "SG050-REV-01",
                    "patient_pseudo_id": "PAT-101",
                    "hospital_reg_no": "City Hospital",
                    "package_code": "SG050",
                    "admission_date": "2026-12-01",
                    "discharge_date": "2026-12-03",
                    "pipeline_stage": "COMPLETED",
                    "total_documents": 1,
                    "created_at": "2026-12-10T10:00:00Z",
                    "master_fhir_bundle_json": {
                        "diagnoses": [
                            {
                                "name": "Right Inguinal Hernia",
                                "source_text": "Diagnosis: Right Inguinal Hernia",
                                "source_documents": ["Discharge_Summary.pdf"],
                            }
                        ],
                        "procedures": [],
                        "admission_date": "2026-12-01",
                        "discharge_date": "2026-12-03",
                    },
                    "case_audit_summary": {},
                }
            ],
            "claim_documents": [
                {
                    "doc_id": str(uuid.uuid4()),
                    "case_id": self.case_id,
                    "file_name": "Discharge_Summary.pdf",
                    "document_type": "DISCHARGE_SUMMARY",
                    "processing_status": "COMPLETED",
                    "document_status": "COMPLETED",
                    "redacted_ocr_json": {
                        "masked_text": "DISCHARGE SUMMARY\nDiagnosis: Right Inguinal Hernia",
                    },
                }
            ],
            "rfi_records": [],
        })

    def test_requires_reviewer_authentication_and_blocks_uploader(self):
        anon = APIClient()
        self.assertEqual(anon.get("/api/reviewer/cases/").status_code, 401)
        self.assertEqual(anon.get(f"/api/reviewer/cases/{self.case_id}/").status_code, 401)

        coord_client = APIClient()
        coord_client.force_authenticate(user=self.uploader)
        self.assertEqual(coord_client.get("/api/reviewer/cases/").status_code, 403)
        self.assertEqual(coord_client.get(f"/api/reviewer/cases/{self.case_id}/").status_code, 403)

    def test_reviewer_can_fetch_cases_and_team1_team2_team4_detail(self):
        client = APIClient()
        client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            list_resp = client.get("/api/reviewer/cases/")
            detail_resp = client.get(f"/api/reviewer/cases/{self.case_id}/")

        self.assertEqual(list_resp.status_code, 200)
        self.assertEqual(len(list_resp.data["cases"]), 1)
        self.assertEqual(list_resp.data["cases"][0]["case_number"], "SG050-REV-01")

        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.data["policy"]["approved_clauses_count"], 1)
        self.assertEqual(detail_resp.data["policy"]["clauses"][0]["clause_number"], "3.4")

        team2 = detail_resp.data["team2_matching"]
        self.assertEqual(team2["clinical_facts"][0]["policy_match"]["status"], "SUPPORTED")
        self.assertEqual(team2["clinical_facts"][0]["policy_match"]["evidence_strength"], "SINGLE_SOURCE")

        team4 = detail_resp.data["team4_confidence"]
        self.assertIsNotNone(team4["admissibility_confidence_score"])
        self.assertEqual(team4["component_scores"]["policy_compliance"]["score"], 40)


class _StatefulQuery:
    def __init__(self, table_list):
        self._table = table_list
        self._filters = []
        self._op = "select"
        self._payload = None

    def select(self, *_a, **_kw):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def upsert(self, payload, **_kw):
        self._op = "insert"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append((col, str(val)))
        return self

    def order(self, *_a, **_kw):
        return self

    def _matches(self, row):
        return all(str(row.get(col)) == val for col, val in self._filters)

    def execute(self):
        if self._op == "select":
            return type("Resp", (), {"data": [dict(r) for r in self._table if self._matches(r)]})()
        if self._op == "insert":
            rows = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for raw in rows:
                row = dict(raw)
                if "case_number" in row and "case_id" not in row and "file_name" not in row and "task_id" not in row:
                    row.setdefault("case_id", str(uuid.uuid4()))
                if "file_name" in row and "doc_id" not in row:
                    row.setdefault("doc_id", str(uuid.uuid4()))
                self._table.append(row)
                inserted.append(dict(row))
            return type("Resp", (), {"data": inserted})()
        if self._op == "update":
            updated = []
            for r in self._table:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return type("Resp", (), {"data": updated})()
        if self._op == "delete":
            kept = [r for r in self._table if not self._matches(r)]
            deleted = [r for r in self._table if self._matches(r)]
            self._table[:] = kept
            return type("Resp", (), {"data": deleted})()
        return type("Resp", (), {"data": []})()


class _StatefulStorageBucket:
    def __init__(self, store, name):
        self._store = store.setdefault(name, {})

    def upload(self, *, path, file, file_options=None):
        self._store[path] = bytes(file)
        return {"path": path}

    def download(self, key):
        return self._store.get(key, b"")

    def remove(self, keys):
        for k in keys:
            self._store.pop(k, None)


class _StatefulSupabase:
    def __init__(self):
        self.tables = {
            "claims_cases": [],
            "claim_documents": [],
            "document_review_tasks": [],
            "rfi_records": [],
            "rfi_missing_doc_responses": [],
            "uploader_audit_logs": [],
            "reviewers": [],
            "package_matching_records": [],
        }
        self._buckets = {}
        self.storage = self

    def from_(self, bucket_name):
        return _StatefulStorageBucket(self._buckets, bucket_name)

    def table(self, name):
        return _StatefulQuery(self.tables.setdefault(name, []))


class CoordinatorToReviewerEndToEndTests(TestCase):
    def setUp(self):
        self.coordinator = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="coord@cityhospital.org",
            full_name="Meera Coordinator",
            contact_number="8888888888",
            organization_name="City Hospital",
            department="Medical Records",
            employee_id="MED-101",
            role="UPLOADER",
            account_status="ACTIVE",
        )
        self.reviewer = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="reviewer@insurer.org",
            full_name="Asha Reviewer",
            contact_number="9999999999",
            organization_name="Star Health",
            department="Claims",
            employee_id="REV-101",
            role="REVIEWER",
            account_status="ACTIVE",
        )
        doc = PolicyDocument.objects.create(
            insurer_name="Star Health",
            product_name="Elevate",
            policy_version="v1",
            original_filename="policy.pdf",
            file_size_bytes=120,
            sha256="b" * 64,
            storage_key="policy-documents/policy-e2e.pdf",
            status=PolicyDocument.Status.COMPLETED,
        )
        PolicyClause.objects.create(
            document=doc,
            candidate_id="C-201",
            clause_number="3.4",
            exact_text="Surgical repair of a hernia is covered when performed during hospitalisation.",
            normalized_text="Surgical repair of a hernia is covered when performed during hospitalisation.",
            page_start=7,
            page_end=7,
            primary_category="COVERAGE",
            review_status="APPROVED",
        )
        self.sb = _StatefulSupabase()

    def _pdf_upload(self, name="Discharge_Summary.pdf"):
        return SimpleUploadedFile(name, b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n", content_type="application/pdf")

    def test_coordinator_upload_appears_processing_then_ready_for_review_and_handles_subsequent_upload(self):
        from uploader.job_queue import process_pending_jobs

        coord_client = APIClient()
        coord_client.force_authenticate(user=self.coordinator)
        rev_client = APIClient()
        rev_client.force_authenticate(user=self.reviewer)

        # 1. Coordinator uploads a new case -> immediate PROCESSING visibility in Reviewer Dashboard
        with patch("uploader.views.get_primary_client", return_value=self.sb), \
             patch("uploader.views._spawn_local_worker_if_enabled"):
            upload_resp = coord_client.post(
                "/api/uploader/cases/upload/",
                {"case_number": "GH-E2E-101", "patient_pseudo_id": "PAT-E2E", "files": [self._pdf_upload()]},
                format="multipart",
            )

        self.assertEqual(upload_resp.status_code, 202)
        case_id = str(upload_resp.data["case"]["case_id"])
        self.assertEqual(str(upload_resp.data["documents"][0]["case_id"]), case_id)

        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            rev_list = rev_client.get("/api/reviewer/cases/")
            rev_detail = rev_client.get(f"/api/reviewer/cases/{case_id}/")

        self.assertEqual(rev_list.status_code, 200)
        self.assertEqual(len(rev_list.data["cases"]), 1)
        self.assertEqual(rev_list.data["cases"][0]["case_id"], case_id)
        self.assertEqual(rev_list.data["cases"][0]["case_status"], "PROCESSING")
        self.assertIsNone(rev_list.data["cases"][0]["admissibility_score"])
        self.assertEqual(rev_detail.data["case"]["case_status"], "PROCESSING")
        self.assertIsNone(rev_detail.data["team2_matching"])
        self.assertIsNone(rev_detail.data["team4_confidence"])

        # 2. Existing pipeline completes -> Team 1/2/4 results saved -> Reviewer sees READY_FOR_REVIEW
        def fake_ocr(_sb, _cid, _cnum, did, force=True):
            for d in self.sb.tables["claim_documents"]:
                if str(d["doc_id"]) == str(did):
                    d["processing_status"] = "PENDING_PII"
                    d["raw_ocr_json"] = {
                        "total_pages": 1,
                        "pages": [{"page_number": 1, "text_blocks": [], "page_action": "AUTO_ACCEPT"}],
                    }
            return {"doc": {"total_pages": 1, "pages": [{"page_number": 1, "text_blocks": [], "page_action": "AUTO_ACCEPT"}]}}

        def fake_pii(sb, case_numbers, dry=False):
            for d in sb.tables["claim_documents"]:
                if d.get("processing_status") == "PENDING_PII":
                    d["processing_status"] = "PENDING_FHIR"
                    d["redacted_ocr_json"] = {"masked_text": "Diagnosis: Right Inguinal Hernia"}
            for c in sb.tables["claims_cases"]:
                c["pipeline_stage"] = "PENDING_FHIR"

        def fake_extract(sb, _fn, case_numbers, dry=False, force=False):
            for d in sb.tables["claim_documents"]:
                d["processing_status"] = "COMPLETED"
            for c in sb.tables["claims_cases"]:
                c["pipeline_stage"] = "COMPLETED"
                c["admission_date"] = "2026-12-01"
                c["discharge_date"] = "2026-12-03"
                c["master_fhir_bundle_json"] = {
                    "admission_date": "2026-12-01",
                    "discharge_date": "2026-12-03",
                    "diagnoses": [{"name": "Right Inguinal Hernia", "source_text": "Diagnosis: Right Inguinal Hernia", "source_documents": [d["file_name"] for d in sb.tables["claim_documents"]]}],
                    "procedures": [],
                }

        with patch("uploader.job_queue.process_single_document_by_id", side_effect=fake_ocr), \
             patch("squad2_pii.db_runner.run", side_effect=fake_pii), \
             patch("squad3_extractor.db_runner.run", side_effect=fake_extract), \
             patch("uploader.job_queue.generate_or_get_rfi", return_value={"rfi_record": {}}):
            process_pending_jobs(limit=20, case_id=case_id, sb=self.sb)

        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            rev_list_done = rev_client.get("/api/reviewer/cases/")
            rev_detail_done = rev_client.get(f"/api/reviewer/cases/{case_id}/")

        self.assertEqual(len(rev_list_done.data["cases"]), 1)
        self.assertEqual(rev_list_done.data["cases"][0]["case_status"], "READY_FOR_REVIEW")
        self.assertIsNotNone(rev_list_done.data["cases"][0]["admissibility_score"])
        self.assertEqual(rev_detail_done.data["case"]["case_status"], "READY_FOR_REVIEW")
        self.assertIsNotNone(rev_detail_done.data["team2_matching"])
        self.assertIsNotNone(rev_detail_done.data["team4_confidence"])
        self.assertGreaterEqual(rev_detail_done.data["team4_confidence"]["admissibility_confidence_score"], 0)

        # 3. Subsequent upload to the same case reuses same case_id, switches back to PROCESSING, no duplicates
        with patch("uploader.views.get_primary_client", return_value=self.sb), \
             patch("uploader.views._spawn_local_worker_if_enabled"):
            reupload_resp = coord_client.post(
                "/api/uploader/cases/upload/",
                {"case_number": "GH-E2E-101", "files": [self._pdf_upload("Lab_Report.pdf")]},
                format="multipart",
            )

        self.assertEqual(reupload_resp.status_code, 202)
        self.assertEqual(str(reupload_resp.data["case"]["case_id"]), case_id)

        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            rev_list_reproc = rev_client.get("/api/reviewer/cases/")
            rev_detail_reproc = rev_client.get(f"/api/reviewer/cases/{case_id}/")

        self.assertEqual(len(rev_list_reproc.data["cases"]), 1)
        self.assertEqual(rev_list_reproc.data["cases"][0]["total_documents"], 2)
        self.assertEqual(rev_list_reproc.data["cases"][0]["case_status"], "PROCESSING")
        self.assertIsNone(rev_list_reproc.data["cases"][0]["admissibility_score"])
        self.assertIsNone(rev_detail_reproc.data["team4_confidence"])

    def test_failed_and_partially_processed_cases_show_accurate_reviewer_states(self):
        rev_client = APIClient()
        rev_client.force_authenticate(user=self.reviewer)

        partial_case_id = str(uuid.uuid4())
        failed_case_id = str(uuid.uuid4())
        self.sb.tables["claims_cases"].extend([
            {
                "case_id": partial_case_id,
                "case_number": "GH-PARTIAL-01",
                "pipeline_stage": "PENDING_OCR",
                "total_documents": 2,
                "created_at": "2026-12-16T08:00:00Z",
            },
            {
                "case_id": failed_case_id,
                "case_number": "GH-FAILED-01",
                "pipeline_stage": "OCR_FAILED",
                "total_documents": 1,
                "created_at": "2026-12-16T08:05:00Z",
            },
        ])
        self.sb.tables["claim_documents"].extend([
            {
                "doc_id": str(uuid.uuid4()),
                "case_id": partial_case_id,
                "file_name": "Doc1.pdf",
                "processing_status": "COMPLETED",
                "document_status": "COMPLETED",
            },
            {
                "doc_id": str(uuid.uuid4()),
                "case_id": partial_case_id,
                "file_name": "Doc2.pdf",
                "processing_status": "PENDING_OCR",
                "document_status": "QUEUED",
            },
            {
                "doc_id": str(uuid.uuid4()),
                "case_id": failed_case_id,
                "file_name": "Corrupt.pdf",
                "processing_status": "FAILED",
                "document_status": "FAILED",
                "rfi_reason": "Unreadable PDF stream",
            },
        ])

        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            list_resp = rev_client.get("/api/reviewer/cases/")
            partial_detail = rev_client.get(f"/api/reviewer/cases/{partial_case_id}/")
            failed_detail = rev_client.get(f"/api/reviewer/cases/{failed_case_id}/")

        by_num = {c["case_number"]: c for c in list_resp.data["cases"]}
        self.assertEqual(by_num["GH-PARTIAL-01"]["case_status"], "PROCESSING")
        self.assertIsNone(by_num["GH-PARTIAL-01"]["admissibility_score"])
        self.assertEqual(by_num["GH-FAILED-01"]["case_status"], "PROCESSING_FAILED")
        self.assertIsNone(by_num["GH-FAILED-01"]["admissibility_score"])

        self.assertEqual(partial_detail.data["case"]["case_status"], "PROCESSING")
        self.assertIsNone(partial_detail.data["team4_confidence"])
        self.assertEqual(failed_detail.data["case"]["case_status"], "PROCESSING_FAILED")
        self.assertIn("Unreadable PDF stream", failed_detail.data["evaluation_note"])
        self.assertIsNone(failed_detail.data["team4_confidence"])

    def test_reviewer_case_detail_and_decision_persistence_and_rbac(self):
        ready_case_id = str(uuid.uuid4())
        self.sb.tables["claims_cases"].append({
            "case_id": ready_case_id,
            "case_number": "GH-REVIEW-202",
            "patient_pseudo_id": "PAT-202",
            "patient_gender": "F",
            "hospital_reg_no": "City Hospital",
            "package_code": "SG050",
            "admission_date": "2026-12-01",
            "discharge_date": "2026-12-03",
            "pipeline_stage": "COMPLETED",
            "total_documents": 1,
            "created_at": "2026-12-16T09:00:00Z",
            "master_fhir_bundle_json": {
                "admission_date": "2026-12-01",
                "discharge_date": "2026-12-03",
                "diagnoses": [{"name": "Right Inguinal Hernia", "source_text": "Right Inguinal Hernia", "source_documents": ["Discharge_Summary.pdf"]}],
                "procedures": [{"name": "Hernioplasty", "source_text": "Hernioplasty", "source_documents": ["Discharge_Summary.pdf"]}],
            },
            "case_audit_summary": {},
        })
        self.sb.tables["claim_documents"].append({
            "doc_id": str(uuid.uuid4()),
            "case_id": ready_case_id,
            "file_name": "Discharge_Summary.pdf",
            "processing_status": "COMPLETED",
            "document_status": "COMPLETED",
            "redacted_ocr_json": {"masked_text": "Diagnosis: Right Inguinal Hernia\nProcedure: Hernioplasty"},
        })

        anon = APIClient()
        self.assertEqual(
            anon.post(f"/api/reviewer/cases/{ready_case_id}/decision/", {}, format="json").status_code,
            401,
        )

        coord_client = APIClient()
        coord_client.force_authenticate(user=self.coordinator)
        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            self.assertEqual(
                coord_client.post(
                    f"/api/reviewer/cases/{ready_case_id}/decision/",
                    {"decision": "RECOMMEND_APPROVAL", "reason": "Should fail for coordinator role."},
                    format="json",
                ).status_code,
                403,
            )

        rev_client = APIClient()
        rev_client.force_authenticate(user=self.reviewer)

        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            # Validation checks
            bad_decision = rev_client.post(
                f"/api/reviewer/cases/{ready_case_id}/decision/",
                {"decision": "AUTO_APPROVE", "reason": "Valid length reason here"},
                format="json",
            )
            self.assertEqual(bad_decision.status_code, 400)

            short_reason = rev_client.post(
                f"/api/reviewer/cases/{ready_case_id}/decision/",
                {"decision": "RECOMMEND_APPROVAL", "reason": "ok"},
                format="json",
            )
            self.assertEqual(short_reason.status_code, 400)

            # Successful recommendation submission
            submit_resp = rev_client.post(
                f"/api/reviewer/cases/{ready_case_id}/decision/",
                {
                    "decision": "RECOMMEND_APPROVAL",
                    "reason": "Covered under Clause 3.4 with consistent discharge summary findings.",
                    "remarks": "Verified diagnosis and hospital admission dates.",
                },
                format="json",
            )
            self.assertEqual(submit_resp.status_code, 201)
            rec = submit_resp.data["reviewer_decision"]
            self.assertEqual(rec["decision"], "RECOMMEND_APPROVAL")
            self.assertEqual(rec["reviewer_id"], self.reviewer.reviewer_id)
            self.assertEqual(rec["reviewer_name"], "Asha Reviewer")

            # Duplicate submission prevented
            dup_resp = rev_client.post(
                f"/api/reviewer/cases/{ready_case_id}/decision/",
                {
                    "decision": "RECOMMEND_REJECTION",
                    "reason": "Trying to overwrite already submitted recommendation.",
                },
                format="json",
            )
            self.assertEqual(dup_resp.status_code, 409)
            self.assertEqual(dup_resp.data["status"], "REVIEW_DECISION_ALREADY_RECORDED")

            # Decision persists cleanly when retrieving detail again & missing fields remain None
            detail_resp = rev_client.get(f"/api/reviewer/cases/{ready_case_id}/")
            self.assertEqual(detail_resp.status_code, 200)
            self.assertEqual(detail_resp.data["case"]["case_status"], "READY_FOR_REVIEW")
            self.assertIsNone(detail_resp.data["case"]["policy_number"])
            self.assertIsNone(detail_resp.data["case"]["sum_insured"])
            self.assertEqual(detail_resp.data["policy"]["insurer"], "Star Health")
            self.assertEqual(detail_resp.data["policy"]["categories"], ["COVERAGE"])
            self.assertEqual(detail_resp.data["reviewer_decision"]["decision"], "RECOMMEND_APPROVAL")
            self.assertEqual(detail_resp.data["reviewer_decision"]["remarks"], "Verified diagnosis and hospital admission dates.")

    def test_insurer_and_hospital_mapping_separation(self):
        from uploader.services import upload_documents_to_case

        star_coord = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="coord@starhealth.org",
            full_name="Star Coordinator",
            contact_number="7777777777",
            organization_name="Star Health",
            department="Medical claims",
            employee_id="STAR-01",
            role="UPLOADER",
            account_status="ACTIVE",
        )
        unknown_coord = ReviewerPrincipal(
            reviewer_id=str(uuid.uuid4()),
            official_email="coord@ops.org",
            full_name="Ops Coordinator",
            contact_number="6666666666",
            organization_name="ClaimReview Ops",
            department="Intake",
            employee_id="OPS-01",
            role="UPLOADER",
            account_status="ACTIVE",
        )

        # 1. Insurer organization ("Star Health") populates insurer_name only, never hospital fields
        star_res = upload_documents_to_case(
            self.sb,
            star_coord,
            case_number="SH-MAP-001",
            uploaded_files=[self._pdf_upload()],
            enqueue_jobs=False,
        )
        star_case_id = str(star_res["case"]["case_id"])
        self.assertIsNone(star_res["case"].get("hospital_reg_no"))

        # 2. Unverified org type never puts org name into hospital_reg_no or hospital_name
        unk_res = upload_documents_to_case(
            self.sb,
            unknown_coord,
            case_number="UNK-MAP-002",
            uploaded_files=[self._pdf_upload("Report2.pdf")],
            hospital_name="Apollo Hospital",
            hospital_reg_no="REG-TN-901",
            insurer_name="HDFC ERGO",
            enqueue_jobs=False,
        )
        unk_case_id = str(unk_res["case"]["case_id"])

        # 3. Legacy misattributed row with hospital_reg_no='Star Health' is also protected on read
        legacy_star_id = str(uuid.uuid4())
        self.sb.tables["claims_cases"].append({
            "case_id": legacy_star_id,
            "case_number": "LEGACY-STAR-003",
            "hospital_reg_no": "Star Health",
            "pipeline_stage": "COMPLETED",
            "total_documents": 1,
            "created_at": "2026-12-16T08:00:00Z",
            "master_fhir_bundle_json": {
                "diagnoses": [{"name": "Right Inguinal Hernia", "source_text": "Hernia", "source_documents": ["Doc.pdf"]}],
                "procedures": [],
            },
            "case_audit_summary": {},
        })
        self.sb.tables["claim_documents"].append({
            "doc_id": str(uuid.uuid4()),
            "case_id": legacy_star_id,
            "file_name": "Doc.pdf",
            "processing_status": "COMPLETED",
            "document_status": "COMPLETED",
            "redacted_ocr_json": {"masked_text": "Diagnosis: Right Inguinal Hernia"},
        })

        rev_client = APIClient()
        rev_client.force_authenticate(user=self.reviewer)
        with patch("rfi_api.views.get_primary_client", return_value=self.sb):
            list_resp = rev_client.get("/api/reviewer/cases/")
            star_detail = rev_client.get(f"/api/reviewer/cases/{star_case_id}/")
            unk_detail = rev_client.get(f"/api/reviewer/cases/{unk_case_id}/")
            legacy_detail = rev_client.get(f"/api/reviewer/cases/{legacy_star_id}/")

        by_num = {c["case_number"]: c for c in list_resp.data["cases"]}
        # Star Health upload: Star Health is insurer, hospital fields remain None
        self.assertEqual(by_num["SH-MAP-001"]["insurer_name"], "Star Health")
        self.assertIsNone(by_num["SH-MAP-001"]["hospital_name"])
        self.assertIsNone(by_num["SH-MAP-001"]["hospital_reg_no"])
        self.assertEqual(star_detail.data["case"]["insurer_name"], "Star Health")
        self.assertIsNone(star_detail.data["case"]["hospital_name"])
        self.assertIsNone(star_detail.data["case"]["hospital_reg_no"])

        # Explicit hospital & insurer remain distinct
        self.assertEqual(by_num["UNK-MAP-002"]["insurer_name"], "HDFC ERGO")
        self.assertEqual(by_num["UNK-MAP-002"]["hospital_name"], "Apollo Hospital")
        self.assertEqual(by_num["UNK-MAP-002"]["hospital_reg_no"], "REG-TN-901")
        self.assertEqual(unk_detail.data["case"]["hospital_name"], "Apollo Hospital")
        self.assertEqual(unk_detail.data["case"]["hospital_reg_no"], "REG-TN-901")

        # Legacy misattributed case does not expose Star Health as hospital
        self.assertEqual(by_num["LEGACY-STAR-003"]["insurer_name"], "Star Health")
        self.assertIsNone(by_num["LEGACY-STAR-003"]["hospital_name"])
        self.assertIsNone(by_num["LEGACY-STAR-003"]["hospital_reg_no"])
        self.assertIsNone(legacy_detail.data["case"]["hospital_name"])
        self.assertIsNone(legacy_detail.data["case"]["hospital_reg_no"])
