from __future__ import annotations

from io import BytesIO
import mimetypes
from pathlib import Path
from typing import Any

from integration.org_utils import classify_organization
from OCR_reader.ocr_pipeline import rebuild_document_ocr_summary
from OCR_reader.supabase_runner import (
    PREVIEW_BUCKET,
    RAW_BUCKET,
    _doc_id_from_name,
    _safe_filename,
    _safe_name,
)
from orchestrator.common import MAX_UPLOAD_BYTES, SUPPORTED_EXTS

from . import repository as repo
from .statuses import (
    BLOCKING_DOC_STATUSES,
    CASE_COMPLETED,
    CASE_FAILED,
    CASE_INTAKE,
    CASE_MISSING_DOCUMENTS,
    CASE_PACKAGE_MATCHING,
    CASE_PROCESSING,
    CASE_WAITING_FOR_HUMAN_REVIEW,
    CASE_WAITING_FOR_UPLOADER,
    DB_DOC_COMPLETED,
    DB_DOC_FAILED,
    DB_DOC_OCR_PROCESSING,
    DB_DOC_PENDING_FHIR,
    DB_DOC_PENDING_OCR,
    DB_DOC_PENDING_PII,
    DB_DOC_RFI_BLURRY_SCAN,
    DOC_ACTION_REQUIRED,
    DOC_COMPLETED,
    DOC_FAILED,
    DOC_OCR_COMPLETED,
    DOC_PROCESSING_OCR,
    DOC_QUEUED,
    DOC_REPROCESSING,
    DOC_RFI_RESCAN_REQUIRED,
    DOC_UPLOADED,
    IN_PROGRESS_DOC_STATUSES,
    JOB_CASE_PACKAGE_MATCHING,
    JOB_CASE_PII,
    JOB_DOCUMENT_OCR,
    JOB_PAGE_REPROCESS,
    PIPELINE_COMPLETED,
    PIPELINE_PENDING_OCR,
    PIPELINE_PENDING_PII,
    PIPELINE_PENDING_REVIEW,
    PIPELINE_RFI_RESCAN,
)


class UploaderError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def validate_uploaded_file(
    uploaded_file,
    *,
    allow_pdf: bool = True,
    require_single_pdf_page: bool = False,
) -> tuple[str, bytes, str]:
    if uploaded_file is None:
        raise UploaderError(400, "FILE_REQUIRED", "A file must be provided.")
    original_name = _safe_filename(Path(getattr(uploaded_file, "name", "upload")).name)
    ext = Path(original_name).suffix.lower()
    allowed = SUPPORTED_EXTS if allow_pdf else {".png", ".jpg", ".jpeg"}
    if ext not in allowed:
        raise UploaderError(
            400,
            "UNSUPPORTED_FILE_TYPE",
            f"Unsupported file type '{ext}' for {original_name}. Allowed: {', '.join(sorted(allowed))}.",
        )
    size = getattr(uploaded_file, "size", None)
    if size is not None and size > MAX_UPLOAD_BYTES:
        limit_mb = MAX_UPLOAD_BYTES // (1024 * 1024)
        raise UploaderError(400, "FILE_TOO_LARGE", f"{original_name} exceeds the {limit_mb} MB size limit.")

    data = uploaded_file.read()
    if hasattr(uploaded_file, "seek"):
        uploaded_file.seek(0)
    if not data:
        raise UploaderError(400, "EMPTY_FILE", f"{original_name} is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        limit_mb = MAX_UPLOAD_BYTES // (1024 * 1024)
        raise UploaderError(400, "FILE_TOO_LARGE", f"{original_name} exceeds the {limit_mb} MB size limit.")

    head = data[:16]
    if ext == ".pdf":
        if b"%PDF-" not in data[:1024]:
            raise UploaderError(400, "INVALID_PDF_CONTENT", f"{original_name} does not have a valid PDF signature.")
        if require_single_pdf_page:
            try:
                import pymupdf as fitz
                pdf_doc = fitz.open(stream=data, filetype="pdf")
                try:
                    if len(pdf_doc) != 1:
                        raise UploaderError(
                            400,
                            "SINGLE_PAGE_REQUIRED",
                            f"Page replacement PDF must contain exactly 1 page (found {len(pdf_doc)}).",
                        )
                finally:
                    pdf_doc.close()
            except UploaderError:
                raise
            except Exception as exc:
                raise UploaderError(400, "INVALID_PDF_CONTENT", f"Could not inspect PDF {original_name}: {exc}") from exc
    elif ext == ".png":
        if not head.startswith(b"\x89PNG\r\n\x1a\n"):
            raise UploaderError(400, "INVALID_IMAGE_CONTENT", f"{original_name} does not have a valid PNG signature.")
    elif ext in {".jpg", ".jpeg"}:
        if not head.startswith(b"\xff\xd8\xff"):
            raise UploaderError(400, "INVALID_IMAGE_CONTENT", f"{original_name} does not have a valid JPEG signature.")

    if ext in {".png", ".jpg", ".jpeg"}:
        try:
            from PIL import Image
            with Image.open(BytesIO(data)) as img:
                img.verify()
            with Image.open(BytesIO(data)) as img:
                img.load()
        except Exception as exc:
            raise UploaderError(
                400,
                "INVALID_IMAGE_CONTENT",
                f"Corrupted or unreadable image file {original_name}.",
            ) from exc

    content_type = mimetypes.guess_type(original_name)[0] or "application/octet-stream"
    return original_name, data, content_type


def upload_to_private_bucket(sb, bucket: str, key: str, data: bytes, content_type: str) -> None:
    sb.storage.from_(bucket).upload(
        path=key,
        file=data,
        file_options={"content-type": content_type, "upsert": "true"},
    )


def download_private_preview(sb, key: str) -> bytes:
    if not key or ".." in key or key.startswith("/"):
        raise UploaderError(400, "INVALID_PREVIEW_KEY", "Invalid preview storage path.")
    return sb.storage.from_(PREVIEW_BUCKET).download(key)


def compute_document_status(
    sb,
    doc_row: dict[str, Any],
    *,
    doc_tasks: list[dict[str, Any]] | None = None,
    active_jobs: list[dict[str, Any]] | None = None,
) -> str:
    doc_id = str(doc_row["doc_id"])
    jobs = [j for j in (active_jobs or []) if str(j.get("doc_id") or "") == doc_id]
    if any(j.get("job_type") in {JOB_PAGE_REPROCESS, "DOCUMENT_REPLACEMENT"} and j.get("status") in {"QUEUED", "RUNNING"} for j in jobs):
        return DOC_REPROCESSING
    if any(j.get("job_type") == JOB_DOCUMENT_OCR and j.get("status") == "RUNNING" for j in jobs):
        return DOC_PROCESSING_OCR
    if any(j.get("job_type") == JOB_DOCUMENT_OCR and j.get("status") == "QUEUED" for j in jobs):
        return DOC_QUEUED

    ps = str(doc_row.get("processing_status") or "").upper()
    if ps == DB_DOC_FAILED:
        return DOC_FAILED

    tasks = doc_tasks if doc_tasks is not None else repo.list_review_tasks(sb, doc_id=doc_id)
    if ps == DB_DOC_RFI_BLURRY_SCAN or any(
        t.get("task_type") == "PAGE_RESCAN" and t.get("task_status") in {"OPEN", "UPLOADED"}
        for t in tasks
    ):
        return DOC_RFI_RESCAN_REQUIRED

    if ps == DB_DOC_OCR_PROCESSING:
        return DOC_PROCESSING_OCR
    if ps == DB_DOC_PENDING_OCR:
        return DOC_UPLOADED

    if ps == DB_DOC_PENDING_PII:
        has_open_text = any(
            t.get("task_type") == "TEXT_CORRECTION" and t.get("task_status") == "OPEN"
            for t in tasks
        )
        return DOC_ACTION_REQUIRED if has_open_text else DOC_OCR_COMPLETED

    if ps in {DB_DOC_PENDING_FHIR, DB_DOC_COMPLETED}:
        return DOC_COMPLETED

    return DOC_UPLOADED


def derive_case_uploader_status(
    sb,
    case_row: dict[str, Any],
    *,
    docs: list[dict[str, Any]] | None = None,
    tasks: list[dict[str, Any]] | None = None,
    rfi_items: list[dict[str, Any]] | None = None,
    rfis: list[dict[str, Any]] | None = None,
    active_jobs: list[dict[str, Any]] | None = None,
) -> tuple[str, list[str]]:
    from .models import ProcessingJob

    case_id = str(case_row["case_id"])
    docs = docs if docs is not None else repo.list_case_documents(sb, case_id)
    tasks = tasks if tasks is not None else repo.list_review_tasks(sb, case_id=case_id)
    rfi_items = rfi_items if rfi_items is not None else repo.list_rfi_missing_doc_items(sb, case_id=case_id)
    rfis = rfis if rfis is not None else repo.list_rfi_records(sb, case_id=case_id)
    if active_jobs is None:
        active_jobs = [
            j.to_dict()
            for j in ProcessingJob.objects.filter(case_id=case_id, status__in=["QUEUED", "RUNNING"])
        ]

    doc_statuses = []
    for d in docs:
        did = str(d["doc_id"])
        d_tasks = [t for t in tasks if str(t.get("doc_id")) == did]
        doc_statuses.append(compute_document_status(sb, d, doc_tasks=d_tasks, active_jobs=active_jobs))

    has_critical_unreadable = any(
        t.get("task_type") == "TEXT_CORRECTION"
        and t.get("task_status") == "UNREADABLE"
        and t.get("is_critical")
        for t in tasks
    )
    has_missing_mandatory = any(
        it.get("requirement_type") == "MANDATORY"
        and it.get("fulfilment_status") in {"PENDING", "STILL_MISSING", "UPLOADED", "PROCESSING"}
        for it in rfi_items
    ) or any(str(r.get("rfi_status") or "").lower() == "missing_documents" for r in rfis)

    pipeline_stage = str(case_row.get("pipeline_stage") or "").upper()
    has_active_case_matching = any(
        j.get("job_type") in {JOB_CASE_PACKAGE_MATCHING, "CASE_RFI_EVALUATION"}
        for j in active_jobs
    )
    has_active_processing = bool(active_jobs) or any(s in IN_PROGRESS_DOC_STATUSES for s in doc_statuses)

    if any(s == DOC_FAILED for s in doc_statuses) or pipeline_stage == "OCR_FAILED":
        status = CASE_FAILED
    elif any(s in {DOC_RFI_RESCAN_REQUIRED, DOC_ACTION_REQUIRED} for s in doc_statuses):
        status = CASE_WAITING_FOR_UPLOADER
    elif has_active_case_matching:
        status = CASE_PACKAGE_MATCHING
    elif has_active_processing:
        status = CASE_PROCESSING
    elif has_critical_unreadable or pipeline_stage == PIPELINE_PENDING_REVIEW:
        status = CASE_WAITING_FOR_HUMAN_REVIEW
    elif has_missing_mandatory:
        status = CASE_MISSING_DOCUMENTS
    elif docs and all(s == DOC_COMPLETED for s in doc_statuses) and pipeline_stage == PIPELINE_COMPLETED:
        status = CASE_COMPLETED
    elif docs and all(s in {DOC_OCR_COMPLETED, DOC_COMPLETED} for s in doc_statuses):
        status = CASE_PROCESSING
    else:
        status = CASE_INTAKE

    return status, doc_statuses


def recompute_case_status(sb, case_id: str) -> dict[str, Any]:
    case_row = repo.get_case(sb, case_id=case_id)
    if not case_row:
        raise UploaderError(404, "CASE_NOT_FOUND", "Case not found.")

    docs = repo.list_case_documents(sb, case_id)
    tasks = repo.list_review_tasks(sb, case_id=case_id)
    status, doc_statuses = derive_case_uploader_status(sb, case_row, docs=docs, tasks=tasks)

    pipeline_stage = str(case_row.get("pipeline_stage") or "").upper()
    has_open_rescan = any(
        t.get("task_type") == "PAGE_RESCAN" and t.get("task_status") in {"OPEN", "UPLOADED"}
        for t in tasks
    )
    has_critical_unreadable = any(
        t.get("task_type") == "TEXT_CORRECTION" and t.get("task_status") == "UNREADABLE" and t.get("is_critical")
        for t in tasks
    )

    case_updates: dict[str, Any] = {"total_documents": len(docs)}
    if has_open_rescan:
        case_updates["pipeline_stage"] = PIPELINE_RFI_RESCAN
    elif any(s == DOC_ACTION_REQUIRED for s in doc_statuses) or has_critical_unreadable:
        case_updates["pipeline_stage"] = PIPELINE_PENDING_REVIEW
    elif docs and all(s == DOC_OCR_COMPLETED for s in doc_statuses) and pipeline_stage in {
        PIPELINE_PENDING_OCR,
        PIPELINE_RFI_RESCAN,
        PIPELINE_PENDING_REVIEW,
    }:
        case_updates["pipeline_stage"] = PIPELINE_PENDING_PII
    elif (
        docs
        and any(s == DOC_OCR_COMPLETED for s in doc_statuses)
        and any(s == DOC_COMPLETED for s in doc_statuses)
        and not any(s in BLOCKING_DOC_STATUSES for s in doc_statuses)
    ):
        case_updates["pipeline_stage"] = PIPELINE_PENDING_PII

    updated = repo.safe_update_case(sb, case_id, case_updates) or case_row
    updated["uploader_status"] = status
    return updated


def case_ready_for_downstream_pii(sb, case_id: str) -> bool:
    docs = repo.list_case_documents(sb, case_id)
    if not docs:
        return False
    tasks = repo.list_review_tasks(sb, case_id=case_id)
    if any(t.get("task_status") in {"OPEN", "UPLOADED"} for t in tasks):
        return False
    for d in docs:
        ps = str(d.get("processing_status") or "").upper()
        if ps in {DB_DOC_PENDING_OCR, DB_DOC_OCR_PROCESSING, DB_DOC_RFI_BLURRY_SCAN, DB_DOC_FAILED}:
            return False
    return any(str(d.get("processing_status") or "").upper() == DB_DOC_PENDING_PII for d in docs)


def _invalidate_stale_reviewer_cache(case_row: dict[str, Any]) -> dict[str, Any]:
    """Clear previously cached Team 2/Team 4 evaluation when new/replaced docs trigger reprocessing."""
    updates: dict[str, Any] = {}
    audit = case_row.get("case_audit_summary")
    if isinstance(audit, dict) and any(k in audit for k in (
            "sprint3_team2", "sprint3_team4", "sprint3_revision", "reviewer_decision", "sprint3_policy_identity")):
        from integration.review_checks import supersede_decision
        cleaned = dict(audit)
        supersede_decision(cleaned)
        cleaned.pop("sprint3_revision", None)
        cleaned.pop("sprint3_policy_identity", None)
        cleaned.pop("sprint3_team2", None)
        cleaned.pop("sprint3_team4", None)
        updates["case_audit_summary"] = cleaned
    if case_row.get("admissibility_score") is not None:
        updates["admissibility_score"] = None
    if str(case_row.get("pipeline_stage") or "").upper() == PIPELINE_COMPLETED:
        updates["pipeline_stage"] = PIPELINE_PENDING_OCR
    return updates


def _is_patient_photo_doc(doc_row: dict[str, Any]) -> bool:
    audit_summary = doc_row.get("audit_summary")
    if isinstance(audit_summary, dict):
        if str(audit_summary.get("document_kind") or "").upper() in {"PATIENT_PHOTO", "PHOTO"}:
            return True
    raw_ocr = doc_row.get("raw_ocr_json")
    if isinstance(raw_ocr, dict):
        if str(raw_ocr.get("detected_doc_category") or "").upper() in {"PATIENT_PHOTO", "PHOTO"}:
            return True
    red = doc_row.get("redacted_ocr_json")
    if isinstance(red, dict):
        if str(red.get("doc_category") or "").upper() in {"PATIENT_PHOTO", "PHOTO"}:
            return True
    return False


def _build_case_context_updates(
    existing_case: dict[str, Any] | None,
    *,
    coordinator_org: str | None,
    organization_type: str = "",
    insurer_name: str = "",
    hospital_name: str = "",
    policy_selection: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Populate insurer or hospital identity separately using verified org type or explicit inputs.
    Never writes coordinator organization into hospital_reg_no.
    """
    audit = (
        dict(existing_case.get("case_audit_summary"))
        if existing_case and isinstance(existing_case.get("case_audit_summary"), dict)
        else {}
    )
    ctx = dict(audit.get("case_context")) if isinstance(audit.get("case_context"), dict) else {}

    explicit_insurer = str(insurer_name or "").strip()
    explicit_hospital = str(hospital_name or "").strip()
    org_kind = classify_organization(coordinator_org, explicit_type=organization_type)

    if coordinator_org and not ctx.get("coordinator_organization"):
        ctx["coordinator_organization"] = coordinator_org
    if org_kind != "UNKNOWN":
        ctx["organization_type"] = org_kind
    elif coordinator_org and not ctx.get("organization_type"):
        ctx["organization_type"] = "UNKNOWN"

    if explicit_insurer and (policy_selection or ctx.get("policy_version")) and ctx.get("insurer_name"):
        if explicit_insurer.casefold() != ctx["insurer_name"].casefold():
            raise UploaderError(409, "POLICY_CONFLICT", "The existing case has a different insurer.")
    if policy_selection:
        from integration.reviewer_service import _load_team1_clauses
        if any(ctx.get(k) and str(ctx[k]).casefold() != v.casefold() for k, v in policy_selection.items()):
            raise UploaderError(409, "POLICY_CONFLICT", "The existing policy cannot be overwritten.")
        ctx.update(policy_selection, insurer_name=explicit_insurer)
        proposed = {**(existing_case or {}), "case_audit_summary": {**audit, "case_context": ctx}}
        _, meta = _load_team1_clauses(proposed, include_clauses=False)
        if not meta["available"]:
            raise UploaderError(400, meta["status"], meta["message"])
        ctx["policy_document_id"] = meta["document_id"]

    if explicit_insurer:
        ctx["insurer_name"] = explicit_insurer
    elif coordinator_org and org_kind == "INSURER" and not ctx.get("insurer_name"):
        ctx["insurer_name"] = coordinator_org

    if explicit_hospital:
        ctx["hospital_name"] = explicit_hospital
    elif coordinator_org and org_kind == "HOSPITAL" and not ctx.get("hospital_name"):
        ctx["hospital_name"] = coordinator_org

    audit["case_context"] = ctx
    return audit


def upload_documents_to_case(
    sb,
    user,
    *,
    case_number: str,
    uploaded_files: list[Any],
    patient_photo: Any = None,
    patient_pseudo_id: str = "",
    patient_gender: str = "",
    organization_type: str = "",
    insurer_name: str = "",
    hospital_name: str = "",
    policy_selection: dict[str, str] | None = None,
    hospital_reg_no: str = "",
    replace_existing: bool = False,
    enqueue_jobs: bool = True,
) -> dict[str, Any]:
    """Upload medical documents and/or dedicated patient photograph for a case.
    Actor identity & org always come from `user` (request.user).
    """
    from .job_queue import enqueue_job

    case_number = str(case_number or "").strip()
    if not case_number:
        raise UploaderError(400, "CASE_NUMBER_REQUIRED", "case_number is required.")
    if not uploaded_files and patient_photo is None:
        raise UploaderError(
            400,
            "FILES_REQUIRED",
            "Select at least one medical document or a patient photograph.",
        )

    validated = []
    seen_doc_ids = {}
    if patient_photo is not None:
        p_name, p_data, p_ctype = validate_uploaded_file(patient_photo, allow_pdf=False)
        p_slug = _doc_id_from_name(p_name)
        seen_doc_ids[p_slug] = p_name
        validated.append((p_name, p_data, p_ctype, p_slug, True))

    for uf in uploaded_files or []:
        orig_name, data, ctype = validate_uploaded_file(uf, allow_pdf=True)
        did_slug = _doc_id_from_name(orig_name)
        if did_slug in seen_doc_ids:
            raise UploaderError(
                400,
                "DUPLICATE_DOCUMENT_ID",
                f"{orig_name} conflicts with {seen_doc_ids[did_slug]} in the same upload batch.",
            )
        seen_doc_ids[did_slug] = orig_name
        validated.append((orig_name, data, ctype, did_slug, False))

    coordinator_id = str(getattr(user, "reviewer_id", "") or "") or None
    coordinator_org = str(getattr(user, "organization_name", "") or "").strip() or None
    if not coordinator_id:
        raise UploaderError(401, "AUTH_REQUIRED", "Authenticated Medical Coordinator required.")

    existing_case = repo.get_case(sb, case_number=case_number)
    explicit_reg_no = str(hospital_reg_no or "").strip() or None
    org_type_hint = organization_type or str(getattr(user, "organization_type", "") or "")
    if existing_case:
        if not repo.user_can_access_case(existing_case, user, sb=sb):
            raise UploaderError(403, "FORBIDDEN_CASE", "You do not have permission to upload to this case.")
        case_row = existing_case
        case_id = str(case_row["case_id"])
        meta_update = _invalidate_stale_reviewer_cache(case_row)
        merged_audit = _build_case_context_updates(
            {**case_row, **({"case_audit_summary": meta_update["case_audit_summary"]} if "case_audit_summary" in meta_update else {})},
            coordinator_org=coordinator_org,
            organization_type=org_type_hint,
            insurer_name=insurer_name,
            hospital_name=hospital_name,
            policy_selection=policy_selection,
        )
        if merged_audit != (case_row.get("case_audit_summary") or {}):
            meta_update["case_audit_summary"] = merged_audit
        if explicit_reg_no and not case_row.get("hospital_reg_no"):
            meta_update["hospital_reg_no"] = explicit_reg_no
        if patient_pseudo_id.strip() and not case_row.get("patient_pseudo_id"):
            meta_update["patient_pseudo_id"] = patient_pseudo_id.strip()
        if patient_gender.strip() and not case_row.get("patient_gender"):
            meta_update["patient_gender"] = patient_gender.strip()
        if meta_update:
            case_row = repo.safe_update_case(sb, case_id, meta_update) or case_row
    else:
        insert_payload: dict[str, Any] = {
            "case_number": case_number,
            "pipeline_stage": PIPELINE_PENDING_OCR,
            "uploaded_by_reviewer_id": coordinator_id,
            "case_audit_summary": _build_case_context_updates(
                None,
                coordinator_org=coordinator_org,
                organization_type=org_type_hint,
                insurer_name=insurer_name,
                hospital_name=hospital_name,
                policy_selection=policy_selection,
            ),
        }
        if explicit_reg_no:
            insert_payload["hospital_reg_no"] = explicit_reg_no
        if patient_pseudo_id.strip():
            insert_payload["patient_pseudo_id"] = patient_pseudo_id.strip()
        if patient_gender.strip():
            insert_payload["patient_gender"] = patient_gender.strip()
        inserted = sb.table("claims_cases").insert(insert_payload).execute().data or []
        case_row = inserted[0] if inserted else repo.get_case(sb, case_number=case_number)
        case_id = str(case_row["case_id"])

    existing_all_docs = repo.list_case_documents(sb, case_id)
    existing_docs = {d["file_name"]: d for d in existing_all_docs}
    existing_slugs = {_doc_id_from_name(name): name for name in existing_docs}
    existing_photo_doc = next((d for d in existing_all_docs if _is_patient_photo_doc(d)), None)

    created_docs = []
    jobs = []
    safe_case = _safe_name(case_number)

    for orig_name, data, ctype, did_slug, is_photo in validated:
        photo_audit = (
            {"document_kind": "PATIENT_PHOTO", "source": "DASHBOARD_PATIENT_PHOTO"}
            if is_photo
            else None
        )
        target_existing = existing_docs.get(orig_name)
        if is_photo and existing_photo_doc is not None:
            prev_ps = str(existing_photo_doc.get("processing_status") or "").upper()
            is_prev_rejected = prev_ps in {DB_DOC_RFI_BLURRY_SCAN, DB_DOC_FAILED}
            if not replace_existing and not is_prev_rejected:
                raise UploaderError(
                    409,
                    "DUPLICATE_PATIENT_PHOTO",
                    f"A patient photograph ({existing_photo_doc['file_name']}) already exists in case {case_number}. Use document replacement instead.",
                )
            target_existing = existing_photo_doc

        if target_existing is not None:
            if not replace_existing and not (is_photo and str(target_existing.get("processing_status") or "").upper() in {DB_DOC_RFI_BLURRY_SCAN, DB_DOC_FAILED}):
                raise UploaderError(
                    409,
                    "DOCUMENT_ALREADY_EXISTS",
                    f"{orig_name} already exists in case {case_number}. Use document replacement instead.",
                )
            doc_row = target_existing
            doc_id = str(doc_row["doc_id"])
            ext = Path(orig_name).suffix.lower() or ".pdf"
            orig_raw_key = doc_row.get("raw_storage_path")
            old_active = doc_row.get("active_processed_storage_path")
            active_key = f"{safe_case}/processed/{doc_id}_active{ext}"
            upload_to_private_bucket(sb, RAW_BUCKET, active_key, data, ctype)
            if old_active and old_active not in {orig_raw_key, active_key}:
                repo.delete_storage_objects(sb, RAW_BUCKET, [old_active])
            repo.supersede_document_tasks(sb, doc_id)
            update_fields: dict[str, Any] = {
                "file_name": orig_name,
                "active_processed_storage_path": active_key,
                "processing_status": DB_DOC_PENDING_OCR,
                "raw_ocr_json": None,
                "redacted_ocr_json": None,
                "extracted_clinical_facts": None,
                "is_raw_pii_purged": False,
                "rfi_reason": None,
                "source_size_bytes": len(data),
                "uploaded_by_reviewer_id": coordinator_id,
            }
            if photo_audit is not None:
                update_fields["audit_summary"] = photo_audit
            updated = repo.safe_update_document(sb, doc_id, update_fields)
            doc_row = updated or doc_row
        else:
            clash = existing_slugs.get(did_slug)
            if clash and clash != orig_name:
                raise UploaderError(
                    409,
                    "DOCUMENT_ID_CONFLICT",
                    f"{orig_name} maps to the same document identifier as existing file {clash}. Rename the file.",
                )
            storage_key = f"{safe_case}/{orig_name}"
            upload_to_private_bucket(sb, RAW_BUCKET, storage_key, data, ctype)
            insert_doc: dict[str, Any] = {
                "case_id": case_id,
                "file_name": orig_name,
                "raw_storage_path": storage_key,
                "processing_status": DB_DOC_PENDING_OCR,
                "source_size_bytes": len(data),
                "uploaded_by_reviewer_id": coordinator_id,
            }
            if photo_audit is not None:
                insert_doc["audit_summary"] = photo_audit
            inserted_docs = sb.table("claim_documents").insert(insert_doc).execute().data or []
            doc_row = inserted_docs[0]
            doc_id = str(doc_row["doc_id"])

        doc_row = {**doc_row, "document_status": DOC_QUEUED if enqueue_jobs else DOC_UPLOADED}
        created_docs.append(doc_row)
        repo.log_audit(
            sb,
            case_id=case_id,
            doc_id=doc_id,
            action="PATIENT_PHOTO_UPLOADED" if is_photo else "DOCUMENT_UPLOADED",
            actor=user,
        )
        if enqueue_jobs:
            job = enqueue_job(
                case_id=case_id,
                doc_id=doc_id,
                job_type=JOB_DOCUMENT_OCR,
                idempotency_key=f"doc_ocr:{doc_id}:{len(data)}",
                actor_id=coordinator_id,
            )
            jobs.append(job.to_dict())

    updated_case = recompute_case_status(sb, case_id)
    return {"case": updated_case, "documents": created_docs, "jobs": jobs}


def submit_ocr_block_correction(
    sb,
    user,
    *,
    task_id: str | None = None,
    doc_id: str | None = None,
    page_number: int | None = None,
    block_id: int | str | None = None,
    action: str,
    corrected_text: str | None = None,
) -> dict[str, Any]:
    from .job_queue import enqueue_job

    action = str(action or "").upper().strip()
    if action not in {"CONFIRM", "EDIT", "UNREADABLE"}:
        raise UploaderError(400, "INVALID_CORRECTION_ACTION", "action must be CONFIRM, EDIT, or UNREADABLE.")
    if action == "EDIT" and not str(corrected_text or "").strip():
        raise UploaderError(400, "CORRECTED_TEXT_REQUIRED", "corrected_text is required when action is EDIT.")

    coordinator_id = str(getattr(user, "reviewer_id", "") or "") or None
    coordinator_name = getattr(user, "full_name", None) or "Medical Coordinator"
    if not coordinator_id:
        raise UploaderError(401, "AUTH_REQUIRED", "Authenticated Medical Coordinator required.")

    task = repo.get_review_task(sb, task_id) if task_id else None
    if task:
        doc_id = str(task["doc_id"])
        page_number = int(task["page_number"])
        block_id = task["block_id"]

    if not doc_id or page_number is None or block_id is None:
        raise UploaderError(400, "TASK_IDENTIFIER_REQUIRED", "Provide task_id or (doc_id, page_number, block_id).")

    doc_row = repo.get_document(sb, str(doc_id))
    if not doc_row:
        raise UploaderError(404, "DOCUMENT_NOT_FOUND", "Document not found.")
    case_id = str(doc_row["case_id"])
    case_row = repo.get_case(sb, case_id=case_id)
    if not case_row or not repo.user_can_access_case(case_row, user, sb=sb):
        raise UploaderError(403, "FORBIDDEN_CASE", "You do not have permission to update this case.")

    if not task:
        tasks = repo.list_review_tasks(sb, case_id=case_id, doc_id=str(doc_id), task_type="TEXT_CORRECTION")
        task = next(
            (t for t in tasks if int(t.get("page_number", 0)) == int(page_number) and str(t.get("block_id")) == str(block_id)),
            None,
        )

    raw_doc = doc_row.get("raw_ocr_json")
    if not isinstance(raw_doc, dict) or not isinstance(raw_doc.get("pages"), list):
        raise UploaderError(409, "OCR_NOT_AVAILABLE", "Active OCR output is not available for correction.")

    target_page = next(
        (pg for pg in raw_doc["pages"] if int(pg.get("page_number", 0)) == int(page_number)),
        None,
    )
    if target_page is None:
        raise UploaderError(404, "PAGE_NOT_FOUND", f"Page {page_number} not found in document.")
    if target_page.get("page_action") == "TRIGGER_PAGE_RFI_RESCAN":
        raise UploaderError(409, "PAGE_RESCAN_REQUIRED", "This page requires a page rescan before block corrections.")

    target_block = next(
        (
            b for b in target_page.get("text_blocks", [])
            if str(b.get("block_id")) == str(block_id) or str(b.get("evidence_id")) == str(block_id)
        ),
        None,
    )
    if target_block is None:
        raise UploaderError(404, "BLOCK_NOT_FOUND", f"Text block {block_id} not found on page {page_number}.")

    original_text = str(target_block.get("raw_text") or "")
    ts = repo.now_iso()

    target_block["human_review"] = {
        "action": action,
        "reviewer": f"{coordinator_name} ({coordinator_id})",
        "actor_role": getattr(user, "role", "UPLOADER"),
        "reviewed_at_utc": ts,
        "original_raw_text": original_text,
        "original_routing": target_block.get("routing_decision"),
        "original_calibrated_confidence": target_block.get("calibrated_confidence"),
    }

    if action == "UNREADABLE":
        target_block["downstream_value"] = None
        target_block["blocked_downstream"] = True
        target_block["verified_status"] = "UNREADABLE_REPORTED"
        target_block["requires_reviewer_exception"] = True
        final_text = None
        new_task_status = "UNREADABLE"
    else:
        final_text = original_text if action == "CONFIRM" else str(corrected_text).strip()
        target_block["downstream_value"] = final_text
        target_block["blocked_downstream"] = False
        target_block["verified_status"] = "HUMAN_VERIFIED"
        target_block["calibrated_confidence"] = 1.0
        target_block["requires_reviewer_exception"] = False
        new_task_status = "RESOLVED"

    # Clean up temporary snippet crop once resolved/marked unreadable
    snippet_to_delete = target_block.get("cropped_snippet_path") or (task.get("file_reference") if task else None)
    if snippet_to_delete:
        repo.delete_storage_objects(sb, PREVIEW_BUCKET, [snippet_to_delete])
    target_block["cropped_snippet_path"] = None

    if task:
        updated_tasks = repo.update_review_task(sb, task["task_id"], {
            "task_status": new_task_status,
            "corrected_text": final_text,
            "file_reference": None,
            "resolved_by": coordinator_id,
            "resolved_at": ts,
        })
        saved_task = updated_tasks[0] if updated_tasks else task
    else:
        saved_task = repo._table_insert(
            sb,
            "document_review_tasks",
            {
                "case_id": case_id,
                "doc_id": str(doc_id),
                "page_number": int(page_number),
                "task_type": "TEXT_CORRECTION",
                "task_status": new_task_status,
                "block_id": int(target_block["block_id"]),
                "original_text": original_text,
                "corrected_text": final_text,
                "confidence": target_block.get("human_review", {}).get("original_calibrated_confidence"),
                "is_critical": bool(target_block.get("is_critical_field")),
                "bounding_box": target_block.get("bounding_box") or [],
                "file_reference": None,
                "created_by": coordinator_id,
                "resolved_by": coordinator_id,
                "resolved_at": ts,
            },
            id_field="task_id",
        )

    rebuilt = rebuild_document_ocr_summary(raw_doc)
    remaining_open = [
        t for t in repo.list_review_tasks(sb, doc_id=str(doc_id), task_type="TEXT_CORRECTION")
        if t.get("task_status") == "OPEN"
    ]
    new_doc_status = DOC_ACTION_REQUIRED if remaining_open else DOC_OCR_COMPLETED

    repo.safe_update_document(sb, str(doc_id), {
        "raw_ocr_json": rebuilt,
        "low_conf_line_count": len(remaining_open),
    })

    if action == "UNREADABLE" and target_block.get("is_critical_field"):
        case_audit = dict(case_row.get("case_audit_summary") or {})
        excs = list(case_audit.get("human_review_exceptions") or [])
        excs.append({
            "doc_id": str(doc_id),
            "page_number": int(page_number),
            "block_id": int(target_block["block_id"]),
            "reason": "Critical text marked UNREADABLE by Medical Coordinator",
            "reported_at": ts,
        })
        case_audit["human_review_exceptions"] = excs
        repo.safe_update_case(sb, case_id, {
            "case_audit_summary": case_audit,
            "pipeline_stage": PIPELINE_PENDING_REVIEW,
        })

    audit_action = "OCR_BLOCK_UNREADABLE" if action == "UNREADABLE" else "OCR_CORRECTION_ACCEPTED"
    repo.log_audit(sb, case_id=case_id, doc_id=str(doc_id), action=audit_action, actor=user)

    updated_case = recompute_case_status(sb, case_id)
    downstream_job = None
    if case_ready_for_downstream_pii(sb, case_id) and str(updated_case.get("uploader_status")) != CASE_WAITING_FOR_HUMAN_REVIEW:
        downstream_job = enqueue_job(
            case_id=case_id,
            job_type=JOB_CASE_PII,
            idempotency_key=f"case_pii:{case_id}:{len(repo.list_case_documents(sb, case_id))}:{ts[:16]}",
            actor_id=coordinator_id,
        ).to_dict()

    return {
        "task": saved_task,
        "document_status": new_doc_status,
        "remaining_uncertain_blocks": len(remaining_open),
        "case": updated_case,
        "downstream_job": downstream_job,
    }


def submit_page_replacement(
    sb,
    user,
    *,
    doc_id: str,
    page_number: int,
    uploaded_file: Any,
    reason: str = "",
    enqueue_jobs: bool = True,
) -> dict[str, Any]:
    from .job_queue import enqueue_job

    coordinator_id = str(getattr(user, "reviewer_id", "") or "") or None
    if not coordinator_id:
        raise UploaderError(401, "AUTH_REQUIRED", "Authenticated Medical Coordinator required.")

    doc_row = repo.get_document(sb, doc_id)
    if not doc_row:
        raise UploaderError(404, "DOCUMENT_NOT_FOUND", "Document not found.")
    case_id = str(doc_row["case_id"])
    case_row = repo.get_case(sb, case_id=case_id)
    if not case_row or not repo.user_can_access_case(case_row, user, sb=sb):
        raise UploaderError(403, "FORBIDDEN_CASE", "You do not have permission to update this case.")

    raw_ocr = doc_row.get("raw_ocr_json") or {}
    pages = raw_ocr.get("pages") or []
    if not pages or not any(int(p.get("page_number", 0)) == int(page_number) for p in pages):
        raise UploaderError(404, "PAGE_NOT_FOUND", f"Page {page_number} does not exist in document {doc_row['file_name']}.")

    orig_name, data, ctype = validate_uploaded_file(uploaded_file, allow_pdf=True, require_single_pdf_page=True)
    safe_case = _safe_name(case_row["case_number"])
    ext = Path(orig_name).suffix.lower() or ".png"
    staged_key = f"{safe_case}/temp_pages/{doc_id}_p{page_number}_{len(data)}{ext}"
    upload_to_private_bucket(sb, RAW_BUCKET, staged_key, data, ctype)

    for t in repo.list_review_tasks(sb, case_id=case_id, doc_id=doc_id, task_type="PAGE_RESCAN"):
        if int(t.get("page_number", 0)) == int(page_number) and t.get("task_status") in {"OPEN", "UPLOADED"}:
            # Keep original blurry preview file_reference intact until PAGE_RESCAN resolves after OCR succeeds
            repo.update_review_task(sb, t["task_id"], {
                "task_status": "UPLOADED",
                "rescan_reason": reason.strip() or t.get("rescan_reason"),
            })

    cache_invalidation = _invalidate_stale_reviewer_cache(case_row)
    if cache_invalidation:
        repo.safe_update_case(sb, case_id, cache_invalidation)
    repo.log_audit(sb, case_id=case_id, doc_id=str(doc_id), action="PAGE_REPLACEMENT_SUBMITTED", actor=user)

    job = None
    if enqueue_jobs:
        job = enqueue_job(
            case_id=case_id,
            doc_id=str(doc_id),
            page_number=int(page_number),
            job_type=JOB_PAGE_REPROCESS,
            idempotency_key=f"page_reprocess:{doc_id}:p{page_number}:{len(data)}",
            staging_key=staged_key,
            actor_id=coordinator_id,
        ).to_dict()

    updated_case = recompute_case_status(sb, case_id)
    return {
        "case": updated_case,
        "doc_id": str(doc_id),
        "page_number": int(page_number),
        "job": job,
    }


def submit_document_replacement(
    sb,
    user,
    *,
    doc_id: str,
    uploaded_file: Any,
    reason: str = "",
    enqueue_jobs: bool = True,
) -> dict[str, Any]:
    from .job_queue import enqueue_job

    coordinator_id = str(getattr(user, "reviewer_id", "") or "") or None
    if not coordinator_id:
        raise UploaderError(401, "AUTH_REQUIRED", "Authenticated Medical Coordinator required.")

    doc_row = repo.get_document(sb, doc_id)
    if not doc_row:
        raise UploaderError(404, "DOCUMENT_NOT_FOUND", "Document not found.")
    case_id = str(doc_row["case_id"])
    case_row = repo.get_case(sb, case_id=case_id)
    if not case_row or not repo.user_can_access_case(case_row, user, sb=sb):
        raise UploaderError(403, "FORBIDDEN_CASE", "You do not have permission to replace this document.")

    is_photo = _is_patient_photo_doc(doc_row)
    orig_name, data, ctype = validate_uploaded_file(uploaded_file, allow_pdf=not is_photo)
    safe_case = _safe_name(case_row["case_number"])
    ext = Path(orig_name).suffix.lower() or ".pdf"
    old_key = doc_row.get("raw_storage_path")
    old_active_processed = doc_row.get("active_processed_storage_path")
    # Preserve the immutable original document at raw_storage_path; store replacement as active processed doc.
    new_active_key = f"{safe_case}/processed/{doc_id}_active{ext}"
    upload_to_private_bucket(sb, RAW_BUCKET, new_active_key, data, ctype)

    if old_active_processed and old_active_processed not in {old_key, new_active_key}:
        repo.delete_storage_objects(sb, RAW_BUCKET, [old_active_processed])

    repo.supersede_document_tasks(sb, str(doc_id))
    updated_doc = repo.safe_update_document(sb, str(doc_id), {
        "file_name": orig_name,
        "active_processed_storage_path": new_active_key,
        "processing_status": DB_DOC_PENDING_OCR,
        "raw_ocr_json": None,
        "redacted_ocr_json": None,
        "extracted_clinical_facts": None,
        "is_raw_pii_purged": False,
        "rfi_reason": None,
        "source_size_bytes": len(data),
        "uploaded_by_reviewer_id": coordinator_id,
    })
    if updated_doc:
        updated_doc["document_status"] = DOC_REPROCESSING if enqueue_jobs else DOC_UPLOADED

    cache_invalidation = _invalidate_stale_reviewer_cache(case_row)
    if cache_invalidation:
        repo.safe_update_case(sb, case_id, cache_invalidation)
    repo.log_audit(sb, case_id=case_id, doc_id=str(doc_id), action="DOCUMENT_REPLACED", actor=user)

    job = None
    if enqueue_jobs:
        job = enqueue_job(
            case_id=case_id,
            doc_id=str(doc_id),
            job_type=JOB_DOCUMENT_OCR,
            idempotency_key=f"doc_ocr:{doc_id}:{len(data)}",
            actor_id=coordinator_id,
        ).to_dict()

    updated_case = recompute_case_status(sb, case_id)
    return {"case": updated_case, "document": updated_doc, "job": job}


def upload_missing_document_for_rfi(
    sb,
    user,
    *,
    rfi_id: str,
    item_id: str,
    uploaded_file: Any,
    enqueue_jobs: bool = True,
) -> dict[str, Any]:
    from .job_queue import enqueue_job
    from .models import ProcessingJob

    coordinator_id = str(getattr(user, "reviewer_id", "") or "") or None
    if not coordinator_id:
        raise UploaderError(401, "AUTH_REQUIRED", "Authenticated Medical Coordinator required.")

    rfis = repo.list_rfi_records(sb)
    rfi = next((r for r in rfis if str(r.get("rfi_id")) == str(rfi_id)), None)
    if not rfi:
        raise UploaderError(404, "RFI_NOT_FOUND", "RFI record not found.")

    case_id = str(rfi["case_id"])
    case_row = repo.get_case(sb, case_id=case_id)
    if not case_row or not repo.user_can_access_case(case_row, user, sb=sb):
        raise UploaderError(403, "FORBIDDEN_CASE", "You do not have permission to upload to this RFI case.")

    items = repo.list_rfi_missing_doc_items(sb, case_id=case_id, rfi_id=str(rfi_id))
    item = next((it for it in items if str(it.get("item_id")) == str(item_id)), None)
    if not item:
        raise UploaderError(404, "RFI_ITEM_NOT_FOUND", "Missing-document RFI requirement item not found.")

    cur_fulfilment = str(item.get("fulfilment_status") or "PENDING").upper()
    if cur_fulfilment == "VERIFIED":
        raise UploaderError(
            409,
            "RFI_ITEM_ALREADY_VERIFIED",
            f"{item['document_name']} has already been verified for this case.",
        )

    if ProcessingJob.objects.filter(
        case_id=case_id,
        rfi_item_id=str(item_id),
        status__in=[ProcessingJob.Status.QUEUED, ProcessingJob.Status.RUNNING],
    ).exists():
        raise UploaderError(
            409,
            "RFI_UPLOAD_IN_PROGRESS",
            f"An upload for {item['document_name']} is already queued or processing.",
        )

    prev_doc_id = item.get("uploaded_doc_id")
    prev_doc = repo.get_document(sb, str(prev_doc_id)) if prev_doc_id else None
    if prev_doc:
        prev_ps = str(prev_doc.get("processing_status") or "").upper()
        if prev_ps not in {DB_DOC_RFI_BLURRY_SCAN, DB_DOC_FAILED} and cur_fulfilment in {"UPLOADED", "PROCESSING"}:
            raise UploaderError(
                409,
                "DUPLICATE_RFI_UPLOAD",
                f"{item['document_name']} has already been uploaded and is awaiting verification.",
            )

    orig_name, data, ctype = validate_uploaded_file(uploaded_file, allow_pdf=True)

    if prev_doc and str(prev_doc.get("processing_status") or "").upper() in {DB_DOC_RFI_BLURRY_SCAN, DB_DOC_FAILED}:
        repo.supersede_document_tasks(sb, str(prev_doc["doc_id"]))

    existing_docs = repo.list_case_documents(sb, case_id)
    existing_names = {d["file_name"] for d in existing_docs}
    existing_slugs = {_doc_id_from_name(n) for n in existing_names}
    stored_name = orig_name
    if stored_name in existing_names or _doc_id_from_name(stored_name) in existing_slugs:
        stem = Path(orig_name).stem
        ext = Path(orig_name).suffix
        stored_name = f"{stem}_rfi_{str(item_id)[:6]}{ext}"

    safe_case = _safe_name(case_row["case_number"])
    storage_key = f"{safe_case}/{stored_name}"
    upload_to_private_bucket(sb, RAW_BUCKET, storage_key, data, ctype)

    inserted = sb.table("claim_documents").insert({
        "case_id": case_id,
        "file_name": stored_name,
        "raw_storage_path": storage_key,
        "processing_status": DB_DOC_PENDING_OCR,
        "source_size_bytes": len(data),
        "uploaded_by_reviewer_id": coordinator_id,
    }).execute().data or []
    doc_row = inserted[0]
    doc_id = str(doc_row["doc_id"])

    updated_items = repo.update_rfi_missing_doc_item(sb, str(item_id), {
        "fulfilment_status": "UPLOADED",
        "uploaded_doc_id": doc_id,
        "uploaded_by": coordinator_id,
    })

    # Reopen existing case without creating a new case or erasing existing completed docs
    reopen_updates = {**_invalidate_stale_reviewer_cache(case_row), "pipeline_stage": PIPELINE_PENDING_OCR}
    repo.safe_update_case(sb, case_id, reopen_updates)
    repo.log_audit(sb, case_id=case_id, doc_id=doc_id, action="MISSING_DOCUMENT_UPLOADED", actor=user)

    job = None
    if enqueue_jobs:
        job = enqueue_job(
            case_id=case_id,
            doc_id=doc_id,
            job_type=JOB_DOCUMENT_OCR,
            idempotency_key=f"doc_ocr:{doc_id}:{len(data)}",
            actor_id=coordinator_id,
            rfi_item_id=str(item_id),
        ).to_dict()

    updated_case = recompute_case_status(sb, case_id)
    return {
        "case": updated_case,
        "document": {**doc_row, "document_status": DOC_QUEUED if enqueue_jobs else DOC_UPLOADED},
        "rfi_item": updated_items[0] if updated_items else item,
        "job": job,
    }
