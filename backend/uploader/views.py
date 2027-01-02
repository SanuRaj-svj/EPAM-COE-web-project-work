from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import quote

from django.conf import settings
from django.http import HttpResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from auth_api.authentication import StrictCookieJWTAuthentication
from auth_api.permissions import IsMedicalCoordinatorOrAdmin
from integration.reviewer_service import _resolve_insurer_and_hospital
from integration.service import get_primary_client

from . import repository as repo
from .job_queue import cleanup_old_completed_jobs, enqueue_job, process_pending_jobs
from .models import ProcessingJob
from .serializers import CaseUploadSerializer, OCRCorrectionSerializer, ReplacementReasonSerializer
from .services import (
    UploaderError,
    compute_document_status,
    derive_case_uploader_status,
    download_private_preview,
    submit_document_replacement,
    submit_ocr_block_correction,
    submit_page_replacement,
    upload_documents_to_case,
    upload_missing_document_for_rfi,
)
from .statuses import (
    CASE_COMPLETED,
    DOC_PROCESSING_OCR,
    DOC_QUEUED,
    DOC_REPROCESSING,
    DOC_UPLOADED,
    JOB_CASE_PACKAGE_MATCHING,
)


def _spawn_local_worker_if_enabled(case_id: str | None = None) -> None:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return
    enabled = os.getenv(
        "UPLOADER_SPAWN_LOCAL_WORKER",
        "true" if getattr(settings, "DEBUG", False) else "false",
    ).lower() == "true"
    if not enabled:
        return
    manage_py = Path(settings.BASE_DIR) / "manage.py"
    if not manage_py.is_file():
        manage_py = Path(__file__).resolve().parents[1] / "manage.py"
    cmd = [sys.executable, str(manage_py), "process_uploader_jobs", "--limit", "30"]
    if case_id:
        cmd.extend(["--case-id", str(case_id)])
    try:
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception:
        pass


def _error_response(exc: UploaderError) -> Response:
    return Response(
        {"success": False, "status": exc.code, "message": exc.message, "details": exc.details},
        status=exc.status_code,
    )


def _preview_url(case_id: str, storage_key: str | None) -> str | None:
    if not storage_key:
        return None
    return f"/api/uploader/previews/?case_id={quote(str(case_id))}&key={quote(str(storage_key))}"


def _serialize_document(sb, case_id: str, doc: dict, *, doc_tasks: list[dict] | None = None, active_jobs: list[dict] | None = None) -> dict:
    doc_id = str(doc["doc_id"])
    tasks = doc_tasks if doc_tasks is not None else repo.list_review_tasks(sb, doc_id=doc_id)
    ocr_data = (
        doc.get("raw_ocr_json")
        if isinstance(doc.get("raw_ocr_json"), dict)
        else (doc.get("redacted_ocr_json") if isinstance(doc.get("redacted_ocr_json"), dict) else {})
    )
    pages_summary = []
    for pg in ocr_data.get("pages") or []:
        pno = int(pg.get("page_number", 0))
        pages_summary.append({
            "page_number": pno,
            "page_action": pg.get("page_action"),
            "page_status": (
                "RFI_RESCAN_REQUIRED"
                if pg.get("page_action") == "TRIGGER_PAGE_RFI_RESCAN"
                else "OCR_COMPLETED"
            ),
            "rfi_reasons": pg.get("rfi_reasons") or [],
            "quality_metrics": pg.get("quality_metrics") or {},
            "preview_url": _preview_url(case_id, pg.get("preprocessed_image_path") or pg.get("masked_image_path")),
            "block_count": len(pg.get("text_blocks") or []),
            "uncertain_block_count": sum(
                1
                for t in tasks
                if int(t.get("page_number", 0)) == pno
                and t.get("task_type") == "TEXT_CORRECTION"
                and t.get("task_status") == "OPEN"
            ),
        })

    audit_summary = doc.get("audit_summary") if isinstance(doc.get("audit_summary"), dict) else {}
    explicit_kind = audit_summary.get("document_kind")
    if active_jobs is None:
        from .models import ProcessingJob

        active_jobs = [
            j.to_dict()
            for j in ProcessingJob.objects.filter(doc_id=doc_id, status__in=["QUEUED", "RUNNING"])
        ]
    doc_status = compute_document_status(sb, doc, doc_tasks=tasks, active_jobs=active_jobs)
    resolved_category = (
        ocr_data.get("detected_doc_category")
        or ocr_data.get("doc_category")
        or explicit_kind
        or doc.get("document_type")
    )
    return {
        "doc_id": doc_id,
        "case_id": case_id,
        "file_name": doc.get("file_name"),
        "document_type": doc.get("document_type"),
        "document_kind": explicit_kind or ocr_data.get("detected_doc_category") or ocr_data.get("doc_category") or "MEDICAL_DOCUMENT",
        "detected_doc_category": resolved_category,
        "processing_status": doc.get("processing_status"),
        "uploader_status": doc_status,
        "has_active_processed_file": bool(doc.get("active_processed_storage_path")),
        "total_pages": int(ocr_data.get("total_pages") or len(pages_summary) or 0),
        "avg_ocr_confidence": doc.get("avg_ocr_confidence"),
        "low_conf_line_count": doc.get("low_conf_line_count") or 0,
        "is_confidence_acceptable": doc.get("is_confidence_acceptable"),
        "rfi_reason": doc.get("rfi_reason"),
        "source_size_bytes": doc.get("source_size_bytes"),
        "uploaded_at": doc.get("uploaded_at"),
        "ocr_completed_at": doc.get("ocr_completed_at"),
        "pending_uncertain_count": sum(
            1 for t in tasks if t.get("task_type") == "TEXT_CORRECTION" and t.get("task_status") == "OPEN"
        ),
        "unreadable_count": sum(
            1 for t in tasks if t.get("task_type") == "TEXT_CORRECTION" and t.get("task_status") == "UNREADABLE"
        ),
        "pages": pages_summary,
    }


def _serialize_text_task(task: dict, case_row: dict, doc_name: str | None) -> dict:
    case_id = str(case_row["case_id"])
    return {
        "task_id": task.get("task_id"),
        "doc_id": task.get("doc_id"),
        "case_id": case_id,
        "case_number": case_row.get("case_number"),
        "file_name": doc_name,
        "page_number": task.get("page_number"),
        "block_id": task.get("block_id"),
        "original_text": task.get("original_text"),
        "corrected_text": task.get("corrected_text"),
        "confidence": float(task["confidence"]) if task.get("confidence") is not None else None,
        "is_critical": bool(task.get("is_critical")),
        "bounding_box": task.get("bounding_box") or [],
        "task_status": task.get("task_status"),
        "snippet_url": _preview_url(case_id, task.get("file_reference")),
        "created_at": task.get("created_at"),
        "resolved_at": task.get("resolved_at"),
    }


def _serialize_rescan_task(task: dict, case_row: dict, doc_row: dict | None) -> dict:
    case_id = str(case_row["case_id"])
    raw_ocr = (doc_row or {}).get("raw_ocr_json") or (doc_row or {}).get("redacted_ocr_json") or {}
    pages = raw_ocr.get("pages") or []
    pg = next((p for p in pages if int(p.get("page_number", 0)) == int(task.get("page_number", 0))), {})
    return {
        "task_id": task.get("task_id"),
        "rescan_id": task.get("task_id"),
        "case_id": case_id,
        "case_number": case_row.get("case_number"),
        "doc_id": task.get("doc_id"),
        "file_name": (doc_row or {}).get("file_name"),
        "page_number": task.get("page_number"),
        "total_pages": int(raw_ocr.get("total_pages") or len(pages) or 0),
        "reason": task.get("rescan_reason"),
        "quality_metrics": pg.get("quality_metrics") or {},
        "status": task.get("task_status"),
        "original_preview_url": _preview_url(case_id, task.get("file_reference") or pg.get("preprocessed_image_path")),
        "created_at": task.get("created_at"),
        "resolved_at": task.get("resolved_at"),
    }


class BaseUploaderAPIView(APIView):
    authentication_classes = [StrictCookieJWTAuthentication]
    permission_classes = [IsMedicalCoordinatorOrAdmin]

    def handle_exception(self, exc):
        if isinstance(exc, repo.CanonicalPersistenceError):
            return Response(
                {
                    "success": False,
                    "status": "SUPABASE_UNAVAILABLE",
                    "message": str(exc),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return super().handle_exception(exc)


class DashboardSummaryView(BaseUploaderAPIView):
    def get(self, request):
        sb = get_primary_client()
        cases = repo.list_cases_for_user(sb, request.user, columns=repo.CASE_SUMMARY_COLUMNS)
        case_ids = [str(c["case_id"]) for c in cases]

        docs_by_case = repo.list_documents_for_cases(sb, case_ids, columns=repo.DOC_STATUS_COLUMNS)
        tasks_by_case = repo.list_review_tasks_for_cases(sb, case_ids)
        rfi_items_by_case = repo.list_rfi_missing_doc_items_for_cases(sb, case_ids)
        rfis_by_case = repo.list_rfi_records_for_cases(sb, case_ids, columns=repo.RFI_STATUS_COLUMNS)
        jobs_by_case: dict[str, list[dict]] = {cid: [] for cid in case_ids}
        if case_ids:
            for j in ProcessingJob.objects.filter(case_id__in=case_ids, status__in=["QUEUED", "RUNNING"]):
                jobs_by_case.setdefault(str(j.case_id), []).append(j.to_dict())

        total_cases = len(cases)
        total_docs = 0
        ocr_processing = 0
        action_required = 0
        pending_rescan = 0
        missing_doc_requests = 0
        completed_tasks = 0

        enriched_cases = []
        for c in cases:
            cid = str(c["case_id"])
            docs = docs_by_case.get(cid, [])
            tasks = tasks_by_case.get(cid, [])
            rfi_items = rfi_items_by_case.get(cid, [])
            rfis = rfis_by_case.get(cid, [])
            active_jobs = jobs_by_case.get(cid, [])
            u_status, doc_statuses = derive_case_uploader_status(
                sb,
                c,
                docs=docs,
                tasks=tasks,
                rfi_items=rfi_items,
                rfis=rfis,
                active_jobs=active_jobs,
            )

            open_text = [t for t in tasks if t.get("task_type") == "TEXT_CORRECTION" and t.get("task_status") == "OPEN"]
            open_rescans = [t for t in tasks if t.get("task_type") == "PAGE_RESCAN" and t.get("task_status") == "OPEN"]
            pending_mandatory = [
                it for it in rfi_items
                if it.get("requirement_type") == "MANDATORY"
                and it.get("fulfilment_status") in {"PENDING", "STILL_MISSING", "UPLOADED", "PROCESSING"}
            ]

            total_docs += len(docs)
            ocr_processing += sum(
                1 for s in doc_statuses if s in {DOC_UPLOADED, DOC_QUEUED, DOC_PROCESSING_OCR, DOC_REPROCESSING}
            )
            action_required += len(open_text)
            pending_rescan += len(open_rescans)
            missing_doc_requests += len(pending_mandatory)
            if u_status == CASE_COMPLETED:
                completed_tasks += 1

            org_identity = _resolve_insurer_and_hospital(c)
            enriched_cases.append({
                "case_id": cid,
                "case_number": c.get("case_number"),
                "patient_pseudo_id": c.get("patient_pseudo_id"),
                "insurer_name": org_identity["insurer_name"],
                "hospital_name": org_identity["hospital_name"],
                "hospital_reg_no": org_identity["hospital_reg_no"],
                "pipeline_stage": c.get("pipeline_stage"),
                "uploader_status": u_status,
                "total_documents": len(docs),
                "uncertain_blocks_count": len(open_text),
                "open_rescan_count": len(open_rescans),
                "missing_mandatory_count": len(pending_mandatory),
                "updated_at": c.get("updated_at") or c.get("created_at"),
            })

        return Response({
            "success": True,
            "summary": {
                "total_assigned_cases": total_cases,
                "documents_uploaded": total_docs,
                "ocr_processing": ocr_processing,
                "action_required": action_required,
                "pending_rescan": pending_rescan,
                "missing_document_requests": missing_doc_requests,
                "completed_uploader_tasks": completed_tasks,
            },
            "recent_cases": enriched_cases[:10],
        })


class CaseListView(BaseUploaderAPIView):
    def get(self, request):
        sb = get_primary_client()
        status_filter = str(request.query_params.get("status") or "").strip().upper()
        cases = repo.list_cases_for_user(sb, request.user, columns=repo.CASE_SUMMARY_COLUMNS)
        case_ids = [str(c["case_id"]) for c in cases]

        docs_by_case = repo.list_documents_for_cases(sb, case_ids, columns=repo.DOC_STATUS_COLUMNS)
        tasks_by_case = repo.list_review_tasks_for_cases(sb, case_ids)
        rfi_items_by_case = repo.list_rfi_missing_doc_items_for_cases(sb, case_ids)
        rfis_by_case = repo.list_rfi_records_for_cases(sb, case_ids, columns=repo.RFI_STATUS_COLUMNS)
        jobs_by_case: dict[str, list[dict]] = {cid: [] for cid in case_ids}
        if case_ids:
            for j in ProcessingJob.objects.filter(case_id__in=case_ids, status__in=["QUEUED", "RUNNING"]):
                jobs_by_case.setdefault(str(j.case_id), []).append(j.to_dict())

        items = []
        for c in cases:
            cid = str(c["case_id"])
            docs = docs_by_case.get(cid, [])
            tasks = tasks_by_case.get(cid, [])
            rfi_items = rfi_items_by_case.get(cid, [])
            rfis = rfis_by_case.get(cid, [])
            active_jobs = jobs_by_case.get(cid, [])
            u_status, _ = derive_case_uploader_status(
                sb,
                c,
                docs=docs,
                tasks=tasks,
                rfi_items=rfi_items,
                rfis=rfis,
                active_jobs=active_jobs,
            )
            if status_filter and u_status != status_filter:
                continue

            org_identity = _resolve_insurer_and_hospital(c)
            items.append({
                "case_id": cid,
                "case_number": c.get("case_number"),
                "patient_pseudo_id": c.get("patient_pseudo_id"),
                "insurer_name": org_identity["insurer_name"],
                "hospital_name": org_identity["hospital_name"],
                "hospital_reg_no": org_identity["hospital_reg_no"],
                "pipeline_stage": c.get("pipeline_stage"),
                "uploader_status": u_status,
                "total_documents": len(docs),
                "uncertain_blocks_count": sum(
                    1 for t in tasks if t.get("task_type") == "TEXT_CORRECTION" and t.get("task_status") == "OPEN"
                ),
                "open_rescan_count": sum(
                    1 for t in tasks if t.get("task_type") == "PAGE_RESCAN" and t.get("task_status") == "OPEN"
                ),
                "missing_mandatory_count": sum(
                    1 for it in rfi_items
                    if it.get("requirement_type") == "MANDATORY" and it.get("fulfilment_status") in {"PENDING", "STILL_MISSING"}
                ),
                "created_at": c.get("created_at"),
                "updated_at": c.get("updated_at") or c.get("created_at"),
            })
        return Response({"success": True, "cases": items})


class CaseDetailView(BaseUploaderAPIView):
    def get(self, request, case_id):
        sb = get_primary_client()
        case_row = repo.get_case(sb, case_id=str(case_id))
        if not case_row:
            return Response({"success": False, "status": "CASE_NOT_FOUND", "message": "Case not found."}, status=404)
        if not repo.user_can_access_case(case_row, request.user, sb=sb):
            return Response({"success": False, "status": "FORBIDDEN", "message": "Permission denied."}, status=403)

        cid = str(case_row["case_id"])
        docs = repo.list_case_documents(sb, cid)
        tasks = repo.list_review_tasks(sb, case_id=cid)
        rfi_items = repo.list_rfi_missing_doc_items(sb, case_id=cid)
        rfis = repo.list_rfi_records(sb, case_id=cid)
        active_jobs = [
            j.to_dict()
            for j in ProcessingJob.objects.filter(case_id=cid, status__in=["QUEUED", "RUNNING"])
        ]
        u_status, _ = derive_case_uploader_status(
            sb,
            case_row,
            docs=docs,
            tasks=tasks,
            rfi_items=rfi_items,
            rfis=rfis,
            active_jobs=active_jobs,
        )

        doc_map = {str(d["doc_id"]): d for d in docs}
        serialized_docs = [
            _serialize_document(
                sb,
                cid,
                d,
                doc_tasks=[t for t in tasks if str(t.get("doc_id")) == str(d["doc_id"])],
                active_jobs=active_jobs,
            )
            for d in docs
        ]

        text_tasks = [
            _serialize_text_task(t, case_row, (doc_map.get(str(t.get("doc_id"))) or {}).get("file_name"))
            for t in tasks
            if t.get("task_type") == "TEXT_CORRECTION"
        ]
        open_text_tasks = [t for t in text_tasks if t["task_status"] in {"OPEN", "UNREADABLE"}]
        resolved_text_tasks = [t for t in text_tasks if t["task_status"] in {"RESOLVED", "UNREADABLE"}]

        rescan_requests = [
            _serialize_rescan_task(t, case_row, doc_map.get(str(t.get("doc_id"))))
            for t in tasks
            if t.get("task_type") == "PAGE_RESCAN"
        ]

        jobs = [j.to_dict() for j in ProcessingJob.objects.filter(case_id=cid).order_by("-created_at")[:50]]
        audit_logs = repo.list_audit_logs(sb, cid)

        org_identity = _resolve_insurer_and_hospital(case_row)
        return Response({
            "success": True,
            "case": {
                "case_id": cid,
                "case_number": case_row.get("case_number"),
                "patient_pseudo_id": case_row.get("patient_pseudo_id"),
                "patient_gender": case_row.get("patient_gender"),
                "insurer_name": org_identity["insurer_name"],
                "hospital_name": org_identity["hospital_name"],
                "hospital_reg_no": org_identity["hospital_reg_no"],
                "pipeline_stage": case_row.get("pipeline_stage"),
                "uploader_status": u_status,
                "package_code": case_row.get("package_code"),
                "primary_diagnosis": case_row.get("primary_diagnosis"),
                "requested_procedure": case_row.get("requested_procedure"),
                "total_documents": len(docs),
                "created_at": case_row.get("created_at"),
                "updated_at": case_row.get("updated_at"),
            },
            "documents": serialized_docs,
            "uncertain_blocks": open_text_tasks,
            "text_corrections": resolved_text_tasks,
            "rescan_requests": rescan_requests,
            "rfis": rfis,
            "rfi_items": rfi_items,
            "jobs": jobs,
            "audit_logs": audit_logs,
        })


class CaseUploadView(BaseUploaderAPIView):
    def post(self, request, case_id=None):
        sb = get_primary_client()
        data = request.data.copy()
        if case_id:
            case_row = repo.get_case(sb, case_id=str(case_id))
            if not case_row:
                return Response({"success": False, "status": "CASE_NOT_FOUND", "message": "Case not found."}, status=404)
            data["case_number"] = case_row.get("case_number")

        serializer = CaseUploadSerializer(data=data)
        if not serializer.is_valid():
            return Response({"success": False, "status": "INVALID_UPLOAD", "errors": serializer.errors}, status=400)

        files = request.FILES.getlist("files") or request.FILES.getlist("documents") or request.FILES.getlist("medical_reports")
        photo_files = request.FILES.getlist("patient_photo")
        if len(photo_files) > 1:
            return Response(
                {
                    "success": False,
                    "status": "MULTIPLE_PATIENT_PHOTOS",
                    "message": "Only one patient photograph can be uploaded per submission.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        patient_photo = photo_files[0] if photo_files else None
        vals = serializer.validated_data
        try:
            # Identity is derived exclusively from request.user
            result = upload_documents_to_case(
                sb,
                request.user,
                case_number=vals["case_number"],
                uploaded_files=files,
                patient_photo=patient_photo,
                patient_pseudo_id=vals.get("patient_pseudo_id", ""),
                patient_gender=vals.get("patient_gender", ""),
                organization_type=vals.get("organization_type", ""),
                insurer_name=vals.get("insurer_name", ""),
                hospital_name=vals.get("hospital_name", ""),
                policy_selection={
                    k: str(vals[k]) for k in ("product_name", "policy_version", "applicable_date", "policy_start_date")
                    if k in vals
                },
                hospital_reg_no=vals.get("hospital_reg_no", ""),
                replace_existing=vals.get("replace", False),
                enqueue_jobs=True,
            )
            cid = str(result["case"]["case_id"])
            _spawn_local_worker_if_enabled(cid)
            return Response(
                {
                    "success": True,
                    "status": "QUEUED",
                    "case": result["case"],
                    "documents": [_serialize_document(sb, cid, d) for d in result["documents"]],
                    "jobs": result["jobs"],
                },
                status=status.HTTP_202_ACCEPTED,
            )
        except UploaderError as exc:
            return _error_response(exc)


class DocumentStatusView(BaseUploaderAPIView):
    def get(self, request, document_id):
        sb = get_primary_client()
        doc = repo.get_document(sb, str(document_id))
        if not doc:
            return Response({"success": False, "status": "DOCUMENT_NOT_FOUND", "message": "Document not found."}, status=404)
        case_row = repo.get_case(sb, case_id=str(doc["case_id"]))
        if not case_row or not repo.user_can_access_case(case_row, request.user, sb=sb):
            return Response({"success": False, "status": "FORBIDDEN", "message": "Permission denied."}, status=403)
        jobs = [j.to_dict() for j in ProcessingJob.objects.filter(doc_id=str(document_id)).order_by("-created_at")[:20]]
        return Response({
            "success": True,
            "document": _serialize_document(sb, str(doc["case_id"]), doc),
            "jobs": jobs,
        })


class OCRBlockListView(BaseUploaderAPIView):
    def get(self, request):
        sb = get_primary_client()
        filter_case_id = request.query_params.get("case_id")
        filter_doc_id = request.query_params.get("doc_id")
        include_unreadable = str(request.query_params.get("include_unreadable", "false")).lower() == "true"

        cases = repo.list_cases_for_user(sb, request.user, columns=repo.CASE_SUMMARY_COLUMNS)
        if filter_case_id:
            cases = [c for c in cases if str(c["case_id"]) == str(filter_case_id)]

        case_ids = [str(c["case_id"]) for c in cases]
        docs_by_case = repo.list_documents_for_cases(sb, case_ids, columns="doc_id, case_id, file_name")
        tasks_by_case = repo.list_review_tasks_for_cases(
            sb, case_ids, doc_id=filter_doc_id, task_type="TEXT_CORRECTION"
        )

        allowed_statuses = {"OPEN", "UNREADABLE"} if include_unreadable else {"OPEN"}
        blocks = []
        for c in cases:
            cid = str(c["case_id"])
            docs = {str(d["doc_id"]): d.get("file_name") for d in docs_by_case.get(cid, [])}
            for t in tasks_by_case.get(cid, []):
                if t.get("task_status") in allowed_statuses:
                    blocks.append(_serialize_text_task(t, c, docs.get(str(t.get("doc_id")))))
        return Response({"success": True, "blocks": blocks})


class OCRBlockCorrectionView(BaseUploaderAPIView):
    def post(self, request, block_id):
        payload = {**request.data}
        if not payload.get("block_id") and str(block_id).isdigit():
            payload["block_id"] = block_id
        elif not payload.get("task_id") and not payload.get("block_id"):
            payload["task_id"] = block_id

        serializer = OCRCorrectionSerializer(data=payload)
        if not serializer.is_valid():
            return Response({"success": False, "status": "INVALID_CORRECTION", "errors": serializer.errors}, status=400)

        vals = serializer.validated_data
        sb = get_primary_client()
        try:
            # Correcting user derived strictly from request.user
            result = submit_ocr_block_correction(
                sb,
                request.user,
                task_id=str(vals["task_id"]) if vals.get("task_id") else None,
                doc_id=str(vals["doc_id"]) if vals.get("doc_id") else None,
                page_number=vals.get("page_number"),
                block_id=vals.get("block_id") or block_id,
                action=vals["action"],
                corrected_text=vals.get("corrected_text"),
            )
            if result.get("downstream_job"):
                _spawn_local_worker_if_enabled(str(result["case"]["case_id"]))
            return Response({"success": True, **result})
        except UploaderError as exc:
            return _error_response(exc)


class RescanRequestListView(BaseUploaderAPIView):
    def get(self, request):
        sb = get_primary_client()
        filter_case_id = request.query_params.get("case_id")
        filter_status = request.query_params.get("status")
        cases = repo.list_cases_for_user(sb, request.user, columns=repo.CASE_SUMMARY_COLUMNS)
        if filter_case_id:
            cases = [c for c in cases if str(c["case_id"]) == str(filter_case_id)]

        case_ids = [str(c["case_id"]) for c in cases]
        docs_by_case = repo.list_documents_for_cases(sb, case_ids, columns="doc_id, case_id, file_name, preview_storage_paths")
        tasks_by_case = repo.list_review_tasks_for_cases(
            sb, case_ids, task_type="PAGE_RESCAN", task_status=filter_status
        )

        items = []
        for c in cases:
            cid = str(c["case_id"])
            docs = {str(d["doc_id"]): d for d in docs_by_case.get(cid, [])}
            for t in tasks_by_case.get(cid, []):
                items.append(_serialize_rescan_task(t, c, docs.get(str(t.get("doc_id")))))
        return Response({"success": True, "rescan_requests": items})


class PageReplacementView(BaseUploaderAPIView):
    def post(self, request, document_id, page_id):
        sb = get_primary_client()
        raw_pid = str(page_id).strip()
        page_number = int(raw_pid) if raw_pid.isdigit() else None
        if page_number is None and ":p" in raw_pid and raw_pid.split(":p")[-1].isdigit():
            page_number = int(raw_pid.split(":p")[-1])
        if page_number is None or page_number < 1:
            return Response({"success": False, "status": "INVALID_PAGE_ID", "message": "Invalid page number."}, status=400)

        uploaded = request.FILES.get("file") or request.FILES.get("page") or (request.FILES.getlist("files")[0] if request.FILES.getlist("files") else None)
        reason_ser = ReplacementReasonSerializer(data=request.data)
        reason = reason_ser.initial_data.get("reason", "") if not reason_ser.is_valid() else reason_ser.validated_data.get("reason", "")

        try:
            result = submit_page_replacement(
                sb,
                request.user,
                doc_id=str(document_id),
                page_number=page_number,
                uploaded_file=uploaded,
                reason=reason,
                enqueue_jobs=True,
            )
            _spawn_local_worker_if_enabled(str(result["case"]["case_id"]))
            return Response({"success": True, "status": "REPROCESSING", **result}, status=status.HTTP_202_ACCEPTED)
        except UploaderError as exc:
            return _error_response(exc)


class DocumentReplacementView(BaseUploaderAPIView):
    def post(self, request, document_id):
        sb = get_primary_client()
        uploaded = request.FILES.get("file") or request.FILES.get("document") or (request.FILES.getlist("files")[0] if request.FILES.getlist("files") else None)
        reason_ser = ReplacementReasonSerializer(data=request.data)
        reason = reason_ser.initial_data.get("reason", "") if not reason_ser.is_valid() else reason_ser.validated_data.get("reason", "")
        try:
            result = submit_document_replacement(
                sb,
                request.user,
                doc_id=str(document_id),
                uploaded_file=uploaded,
                reason=reason,
                enqueue_jobs=True,
            )
            _spawn_local_worker_if_enabled(str(result["case"]["case_id"]))
            return Response({"success": True, "status": "REPROCESSING", **result}, status=status.HTTP_202_ACCEPTED)
        except UploaderError as exc:
            return _error_response(exc)


class RFIListView(BaseUploaderAPIView):
    def get(self, request):
        sb = get_primary_client()
        filter_case_id = request.query_params.get("case_id")
        cases = repo.list_cases_for_user(sb, request.user, columns=repo.CASE_SUMMARY_COLUMNS)
        if filter_case_id:
            cases = [c for c in cases if str(c["case_id"]) == str(filter_case_id)]

        case_ids = [str(c["case_id"]) for c in cases]
        rfis_by_case = repo.list_rfi_records_for_cases(sb, case_ids, columns=repo.RFI_LIST_COLUMNS)
        all_items_by_case = repo.list_rfi_missing_doc_items_for_cases(sb, case_ids)

        rfis_out = []
        for c in cases:
            cid = str(c["case_id"])
            case_items = all_items_by_case.get(cid, [])
            for r in rfis_by_case.get(cid, []):
                rfi_id = str(r.get("rfi_id") or "")
                items = [it for it in case_items if str(it.get("rfi_id") or "") == rfi_id]
                rfis_out.append({
                    "rfi_id": rfi_id,
                    "case_id": cid,
                    "case_number": c.get("case_number"),
                    "matched_package_code": r.get("matched_package_code"),
                    "match_status": r.get("match_status"),
                    "rfi_status": r.get("rfi_status"),
                    "rfi_message": r.get("rfi_message"),
                    "missing_documents": r.get("missing_documents") or [],
                    "items": items,
                    "created_at": r.get("created_at"),
                    "updated_at": r.get("updated_at"),
                })
        return Response({"success": True, "rfis": rfis_out})


class RFIMissingDocUploadView(BaseUploaderAPIView):
    def post(self, request, rfi_id, item_id):
        sb = get_primary_client()
        uploaded = request.FILES.get("file") or request.FILES.get("document") or (request.FILES.getlist("files")[0] if request.FILES.getlist("files") else None)
        try:
            result = upload_missing_document_for_rfi(
                sb,
                request.user,
                rfi_id=str(rfi_id),
                item_id=str(item_id),
                uploaded_file=uploaded,
                enqueue_jobs=True,
            )
            _spawn_local_worker_if_enabled(str(result["case"]["case_id"]))
            return Response({"success": True, "status": "QUEUED", **result}, status=status.HTTP_202_ACCEPTED)
        except UploaderError as exc:
            return _error_response(exc)


class CaseEvaluateView(BaseUploaderAPIView):
    def post(self, request, case_id):
        sb = get_primary_client()
        case_row = repo.get_case(sb, case_id=str(case_id))
        if not case_row:
            return Response({"success": False, "status": "CASE_NOT_FOUND", "message": "Case not found."}, status=404)
        if not repo.user_can_access_case(case_row, request.user, sb=sb):
            return Response({"success": False, "status": "FORBIDDEN", "message": "Permission denied."}, status=403)
        job = enqueue_job(
            case_id=str(case_id),
            job_type=JOB_CASE_PACKAGE_MATCHING,
            idempotency_key=f"manual_eval:{case_id}:{repo.now_iso()[:16]}",
            actor_id=str(request.user.reviewer_id),
        )
        _spawn_local_worker_if_enabled(str(case_id))
        return Response({"success": True, "job": job.to_dict()}, status=status.HTTP_202_ACCEPTED)


class ProcessingJobListView(BaseUploaderAPIView):
    def get(self, request):
        sb = get_primary_client()
        filter_case_id = request.query_params.get("case_id")
        cases = repo.list_cases_for_user(
            sb, request.user,
            columns="case_id, case_number, hospital_reg_no, uploaded_by_reviewer_id, case_audit_summary",
        )
        case_num_map = {str(c["case_id"]): c.get("case_number") for c in cases}
        qs = ProcessingJob.objects.all().order_by("-created_at")
        if filter_case_id:
            if str(filter_case_id) not in case_num_map:
                return Response({"success": False, "status": "FORBIDDEN", "message": "Permission denied."}, status=403)
            qs = qs.filter(case_id=str(filter_case_id))
        else:
            qs = qs.filter(case_id__in=list(case_num_map.keys()))
        jobs_out = [
            {**j.to_dict(), "case_number": case_num_map.get(str(j.case_id))}
            for j in qs[:100]
        ]
        return Response({"success": True, "jobs": jobs_out})


class ProcessJobsNowView(BaseUploaderAPIView):
    def post(self, request):
        sb = get_primary_client()
        case_id = request.data.get("case_id")
        if case_id:
            case_row = repo.get_case(sb, case_id=str(case_id))
            if not case_row or not repo.user_can_access_case(case_row, request.user, sb=sb):
                return Response({"success": False, "status": "FORBIDDEN", "message": "Permission denied."}, status=403)
        processed = process_pending_jobs(limit=20, case_id=case_id, sb=sb)
        cleanup_old_completed_jobs(retention_days=7)
        return Response({"success": True, "processed": processed})


class DerivedNotificationListView(BaseUploaderAPIView):
    """Derives actionable notifications dynamically from existing task & RFI statuses (no extra table)."""

    def get(self, request):
        sb = get_primary_client()
        cases = repo.list_cases_for_user(sb, request.user)
        notifications = []
        for c in cases:
            cid = str(c["case_id"])
            cn = c.get("case_number")
            docs = {str(d["doc_id"]): d.get("file_name") for d in repo.list_case_documents(sb, cid)}
            for t in repo.list_review_tasks(sb, case_id=cid):
                if t.get("task_status") != "OPEN":
                    continue
                fname = docs.get(str(t.get("doc_id"))) or "Document"
                if t.get("task_type") == "PAGE_RESCAN":
                    notifications.append({
                        "notification_id": f"task-{t['task_id']}",
                        "case_id": cid,
                        "type": "PAGE_RESCAN",
                        "title": f"Page {t.get('page_number')} rescan required ({cn})",
                        "message": f"{fname}: poor scan quality detected. Replace page {t.get('page_number')}.",
                        "created_at": t.get("created_at"),
                    })
                elif t.get("task_type") == "TEXT_CORRECTION":
                    notifications.append({
                        "notification_id": f"task-{t['task_id']}",
                        "case_id": cid,
                        "type": "TEXT_CORRECTION",
                        "title": f"OCR verification needed ({cn})",
                        "message": f"{fname} page {t.get('page_number')} block #{t.get('block_id')} requires confirmation.",
                        "created_at": t.get("created_at"),
                    })
            for it in repo.list_rfi_missing_doc_items(sb, case_id=cid):
                if it.get("requirement_type") == "MANDATORY" and it.get("fulfilment_status") in {"PENDING", "STILL_MISSING"}:
                    notifications.append({
                        "notification_id": f"rfi-{it['item_id']}",
                        "case_id": cid,
                        "type": "MISSING_DOCUMENT_RFI",
                        "title": f"Missing document requested ({cn})",
                        "message": f"{it.get('document_name')}: {it.get('reason') or 'Mandatory requirement.'}",
                        "created_at": it.get("updated_at") or it.get("created_at"),
                    })
        notifications.sort(key=lambda n: str(n.get("created_at") or ""), reverse=True)
        return Response({"success": True, "notifications": notifications})


class ProtectedPreviewView(BaseUploaderAPIView):
    def get(self, request):
        case_id = str(request.query_params.get("case_id") or "").strip()
        key = str(request.query_params.get("key") or "").strip()
        if not case_id or not key:
            return Response({"success": False, "status": "INVALID_REQUEST", "message": "case_id and key are required."}, status=400)
        sb = get_primary_client()
        case_row = repo.get_case(sb, case_id=case_id)
        if not case_row or not repo.user_can_access_case(case_row, request.user, sb=sb):
            return Response({"success": False, "status": "FORBIDDEN", "message": "Permission denied."}, status=403)
        try:
            data = download_private_preview(sb, key)
        except UploaderError as exc:
            return _error_response(exc)
        except Exception as exc:
            return Response({"success": False, "status": "PREVIEW_NOT_FOUND", "message": str(exc)}, status=404)
        return HttpResponse(data, content_type="image/png")
