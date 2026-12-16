from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from integration.service import generate_or_get_rfi, get_primary_client
from OCR_reader.supabase_runner import (
    PREVIEW_BUCKET,
    RAW_BUCKET,
    process_single_document_by_id,
    reprocess_single_page_by_id,
)

from . import repository as repo
from .models import ProcessingJob
from .services import case_ready_for_downstream_pii, recompute_case_status
from .statuses import (
    DB_DOC_COMPLETED,
    DB_DOC_FAILED,
    DB_DOC_PENDING_FHIR,
    DB_DOC_RFI_BLURRY_SCAN,
    DOC_COMPLETED,
    DOC_FAILED,
    DOC_PROCESSING_OCR,
    DOC_REPROCESSING,
    JOB_CASE_EXTRACTION,
    JOB_CASE_PACKAGE_MATCHING,
    JOB_CASE_PII,
    JOB_CASE_RFI_EVALUATION,
    JOB_DOCUMENT_OCR,
    JOB_DOCUMENT_REPLACEMENT,
    JOB_PAGE_REPROCESS,
    PIPELINE_COMPLETED,
    PIPELINE_PENDING_FHIR,
    PIPELINE_PENDING_PII,
)

logger = logging.getLogger("uploader.jobs")


def enqueue_job(
    *,
    case_id: str,
    job_type: str,
    doc_id: str | None = None,
    page_number: int | None = None,
    idempotency_key: str = "",
    staging_key: str = "",
    actor_id: str | None = None,
    rfi_item_id: str | None = None,
) -> ProcessingJob:
    if idempotency_key:
        existing = ProcessingJob.objects.filter(
            idempotency_key=idempotency_key,
            status__in=[ProcessingJob.Status.QUEUED, ProcessingJob.Status.RUNNING],
        ).first()
        if existing:
            return existing

    try:
        with transaction.atomic():
            return ProcessingJob.objects.create(
                case_id=case_id,
                doc_id=doc_id,
                page_number=page_number,
                job_type=job_type,
                status=ProcessingJob.Status.QUEUED,
                idempotency_key=idempotency_key or "",
                staging_key=staging_key or "",
                actor_id=actor_id,
                rfi_item_id=rfi_item_id,
            )
    except IntegrityError:
        existing = ProcessingJob.objects.filter(
            idempotency_key=idempotency_key,
            status__in=[ProcessingJob.Status.QUEUED, ProcessingJob.Status.RUNNING],
        ).first()
        if existing:
            return existing
        raise


def claim_next_job(*, case_id: str | None = None, retry_failed: bool = False) -> ProcessingJob | None:
    statuses = [ProcessingJob.Status.QUEUED]
    if retry_failed:
        statuses.append(ProcessingJob.Status.FAILED)

    with transaction.atomic():
        qs = ProcessingJob.objects.filter(status__in=statuses).order_by("created_at")
        if case_id:
            qs = qs.filter(case_id=case_id)
        for candidate in qs[:10]:
            if candidate.status == ProcessingJob.Status.FAILED and candidate.retry_count >= candidate.max_retries:
                continue
            updated = ProcessingJob.objects.filter(
                job_id=candidate.job_id,
                status=candidate.status,
            ).update(
                status=ProcessingJob.Status.RUNNING,
                retry_count=candidate.retry_count + (1 if candidate.status == ProcessingJob.Status.FAILED else 0),
                error_message="",
            )
            if updated == 1:
                candidate.refresh_from_db()
                return candidate
    return None


def cleanup_old_completed_jobs(*, retention_days: int = 7) -> int:
    """Delete completed/cancelled job records older than `retention_days` while keeping
    pending and retryable failed jobs until resolved."""
    cutoff = timezone.now() - timedelta(days=max(1, retention_days))
    deleted, _ = ProcessingJob.objects.filter(
        status__in=[ProcessingJob.Status.COMPLETED, ProcessingJob.Status.CANCELLED],
        completed_at__lt=cutoff,
    ).delete()
    return int(deleted)


def _run_document_ocr_job(job: ProcessingJob, sb) -> None:
    case_id = str(job.case_id)
    doc_id = str(job.doc_id)
    case_row = repo.get_case(sb, case_id=case_id)
    if not case_row:
        raise ValueError(f"Case {case_id} not found")
    case_number = str(case_row.get("case_number") or "")

    repo.safe_update_document(sb, doc_id, {"document_status": DOC_PROCESSING_OCR})
    out = process_single_document_by_id(sb, case_id, case_number, doc_id, force=True)
    ocr_doc = out.get("doc") or {}
    doc_row = repo.get_document(sb, doc_id) or {}

    repo.sync_review_tasks_from_ocr(
        sb,
        case_id=case_id,
        doc_id=doc_id,
        ocr_doc=ocr_doc,
        created_by=str(job.actor_id) if job.actor_id else doc_row.get("uploaded_by_reviewer_id"),
    )

    if job.rfi_item_id:
        next_rfi_status = (
            "STILL_MISSING"
            if str(doc_row.get("processing_status") or "").upper() in {DB_DOC_RFI_BLURRY_SCAN, DB_DOC_FAILED}
            else "PROCESSING"
        )
        repo.update_rfi_missing_doc_item(sb, str(job.rfi_item_id), {"fulfilment_status": next_rfi_status})

    if case_ready_for_downstream_pii(sb, case_id):
        enqueue_job(
            case_id=case_id,
            job_type=JOB_CASE_PII,
            idempotency_key=f"case_pii:{case_id}:{job.job_id}",
            actor_id=str(job.actor_id) if job.actor_id else None,
        )


def _run_page_reprocess_job(job: ProcessingJob, sb) -> None:
    case_id = str(job.case_id)
    doc_id = str(job.doc_id)
    page_number = int(job.page_number)
    staged_key = job.staging_key
    if not staged_key:
        raise ValueError("Missing replacement page staging key.")

    case_row = repo.get_case(sb, case_id=case_id)
    if not case_row:
        raise ValueError(f"Case {case_id} not found")
    case_number = str(case_row.get("case_number") or "")

    replacement_bytes = sb.storage.from_(RAW_BUCKET).download(staged_key)
    repo.safe_update_document(sb, doc_id, {"document_status": DOC_REPROCESSING})

    out = reprocess_single_page_by_id(
        sb,
        case_id,
        case_number,
        doc_id,
        page_number,
        replacement_bytes,
        staged_key.split("/")[-1],
    )

    merged_doc = out["doc"]
    repo.sync_review_tasks_from_ocr(
        sb,
        case_id=case_id,
        doc_id=doc_id,
        ocr_doc=merged_doc,
        created_by=str(job.actor_id) if job.actor_id else None,
        resolved_by=str(job.actor_id) if job.actor_id else None,
        specific_page=page_number,
    )

    if out.get("active_processed_storage_path"):
        repo.safe_update_document(sb, doc_id, {
            "active_processed_storage_path": out["active_processed_storage_path"],
        })

    # Clean up temporary staged replacement page ONLY after OCR, task resolution & DB update succeed
    # so failed jobs retain staged_key for safe retries.
    repo.delete_storage_objects(sb, RAW_BUCKET, [staged_key])

    if case_ready_for_downstream_pii(sb, case_id):
        enqueue_job(
            case_id=case_id,
            job_type=JOB_CASE_PII,
            idempotency_key=f"case_pii:{case_id}:{job.job_id}",
            actor_id=str(job.actor_id) if job.actor_id else None,
        )


def _cleanup_after_pii_and_redaction(sb, case_id: str) -> None:
    """Once PII masking succeeds and produces redacted_ocr_json (+ masked/ PNGs):
    1) Delete temporary preprocessed page images and clear preview_storage_paths.
    2) Clear raw_ocr_json ONLY when redacted_ocr_json is saved, processing_status is
       PENDING_FHIR/COMPLETED, and zero open uploader review tasks remain on the document.
    """
    tasks = repo.list_review_tasks(sb, case_id=case_id)
    open_doc_ids = {
        str(t.get("doc_id"))
        for t in tasks
        if t.get("task_status") in {"OPEN", "UPLOADED"}
    }
    to_remove: list[str] = []
    for d in repo.list_case_documents(sb, case_id):
        did = str(d["doc_id"])
        proc_status = str(d.get("processing_status") or "").upper()
        has_redacted = isinstance(d.get("redacted_ocr_json"), dict)
        if proc_status in {DB_DOC_PENDING_FHIR, DB_DOC_COMPLETED} and has_redacted and did not in open_doc_ids:
            updates: dict[str, Any] = {}
            paths = d.get("preview_storage_paths") or []
            if paths:
                to_remove.extend(paths)
                updates["preview_storage_paths"] = []
            if d.get("raw_ocr_json") is not None:
                updates["raw_ocr_json"] = None
                updates["is_raw_pii_purged"] = True
            if updates:
                repo.safe_update_document(sb, did, updates)
    if to_remove:
        repo.delete_storage_objects(sb, PREVIEW_BUCKET, to_remove)


_cleanup_temp_previews_after_pii = _cleanup_after_pii_and_redaction


def _run_case_pii_job(job: ProcessingJob, sb) -> None:
    case_id = str(job.case_id)
    case_row = repo.get_case(sb, case_id=case_id)
    if not case_row:
        raise ValueError(f"Case {case_id} not found")
    case_number = str(case_row.get("case_number") or "")

    if not case_ready_for_downstream_pii(sb, case_id):
        docs = repo.list_case_documents(sb, case_id)
        if docs and all(str(d.get("processing_status") or "").upper() == DB_DOC_PENDING_FHIR for d in docs):
            enqueue_job(
                case_id=case_id,
                job_type=JOB_CASE_EXTRACTION,
                idempotency_key=f"case_extract:{case_id}:{job.job_id}",
                actor_id=str(job.actor_id) if job.actor_id else None,
            )
        return

    repo.safe_update_case(sb, case_id, {"pipeline_stage": PIPELINE_PENDING_PII})
    from squad2_pii import db_runner as pii_runner
    pii_runner.run(sb, [case_number], dry=False)

    refreshed = repo.get_case(sb, case_id=case_id) or {}
    if str(refreshed.get("pipeline_stage") or "").upper() == PIPELINE_PENDING_FHIR:
        _cleanup_after_pii_and_redaction(sb, case_id)
        enqueue_job(
            case_id=case_id,
            job_type=JOB_CASE_EXTRACTION,
            idempotency_key=f"case_extract:{case_id}:{job.job_id}",
            actor_id=str(job.actor_id) if job.actor_id else None,
        )


def _run_case_extraction_job(job: ProcessingJob, sb) -> None:
    case_id = str(job.case_id)
    case_row = repo.get_case(sb, case_id=case_id)
    if not case_row:
        raise ValueError(f"Case {case_id} not found")
    case_number = str(case_row.get("case_number") or "")

    if str(case_row.get("pipeline_stage") or "").upper() != PIPELINE_PENDING_FHIR:
        return

    from squad3_extractor import db_runner as extractor_runner
    from squad3_extractor.extractor import extract_clinical_facts
    extractor_runner.run(sb, extract_clinical_facts, [case_number], dry=False, force=False)

    refreshed = repo.get_case(sb, case_id=case_id) or {}
    if str(refreshed.get("pipeline_stage") or "").upper() == PIPELINE_COMPLETED:
        for d in repo.list_case_documents(sb, case_id):
            if str(d.get("processing_status") or "").upper() == DB_DOC_COMPLETED:
                repo.safe_update_document(sb, str(d["doc_id"]), {"document_status": DOC_COMPLETED})
        _cleanup_after_pii_and_redaction(sb, case_id)
        enqueue_job(
            case_id=case_id,
            job_type=JOB_CASE_PACKAGE_MATCHING,
            idempotency_key=f"case_pkg_match:{case_id}:{job.job_id}",
            actor_id=str(job.actor_id) if job.actor_id else None,
        )


def _run_case_package_matching_job(job: ProcessingJob, sb) -> None:
    case_id = str(job.case_id)
    case_row = repo.get_case(sb, case_id=case_id)
    if not case_row:
        raise ValueError(f"Case {case_id} not found")
    case_number = str(case_row.get("case_number") or "")

    docs = repo.list_case_documents(sb, case_id)
    if any(t.get("task_status") in {"OPEN", "UPLOADED"} for t in repo.list_review_tasks(sb, case_id=case_id)):
        return
    if any(str(d.get("processing_status") or "").upper() != DB_DOC_COMPLETED for d in docs):
        return

    result = generate_or_get_rfi(
        case_id=case_id,
        case_number=case_number,
        force_recheck=True,
    )
    rfi_record = result.get("rfi_record") or {}
    refreshed_case = repo.get_case(sb, case_id=case_id) or case_row
    team2_audit = ((refreshed_case.get("case_audit_summary") or {}).get("sprint2_team2")) or {}
    if rfi_record:
        repo.sync_rfi_missing_doc_items(sb, rfi_record, team2_audit=team2_audit)

    repo.log_audit(sb, case_id=case_id, action="RFI_FULFILMENT_UPDATED")

    try:
        from integration.reviewer_service import evaluate_and_persist_reviewer_results

        evaluate_and_persist_reviewer_results(sb, case_id, current_job_id=str(job.job_id))
    except Exception:
        logger.warning("Reviewer Team 1/2/4 persistence deferred for case %s", case_id, exc_info=True)


def execute_job(job: ProcessingJob, sb=None) -> ProcessingJob:
    sb = sb or get_primary_client()
    try:
        if job.job_type in {JOB_DOCUMENT_OCR, JOB_DOCUMENT_REPLACEMENT}:
            _run_document_ocr_job(job, sb)
        elif job.job_type == JOB_PAGE_REPROCESS:
            _run_page_reprocess_job(job, sb)
        elif job.job_type == JOB_CASE_PII:
            _run_case_pii_job(job, sb)
        elif job.job_type == JOB_CASE_EXTRACTION:
            _run_case_extraction_job(job, sb)
        elif job.job_type in {JOB_CASE_PACKAGE_MATCHING, JOB_CASE_RFI_EVALUATION}:
            _run_case_package_matching_job(job, sb)
        else:
            raise ValueError(f"Unsupported job type: {job.job_type}")

        job.status = ProcessingJob.Status.COMPLETED
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "completed_at", "updated_at"])
        recompute_case_status(sb, str(job.case_id))
        return job
    except Exception as exc:
        logger.exception("ProcessingJob %s (%s) failed", job.job_id, job.job_type)
        job.status = ProcessingJob.Status.FAILED
        job.error_message = f"{type(exc).__name__}: {str(exc)[:220]}"[:300]
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error_message", "completed_at", "updated_at"])
        if job.doc_id and job.job_type in {JOB_DOCUMENT_OCR, JOB_DOCUMENT_REPLACEMENT, JOB_PAGE_REPROCESS}:
            try:
                repo.safe_update_document(sb, str(job.doc_id), {
                    "document_status": DOC_FAILED,
                    "rfi_reason": job.error_message[:300],
                })
                recompute_case_status(sb, str(job.case_id))
            except Exception:
                pass
        return job


def process_pending_jobs(*, limit: int = 20, case_id: str | None = None, retry_failed: bool = False, sb=None) -> list[dict[str, Any]]:
    sb = sb or get_primary_client()
    processed = []
    for _ in range(limit):
        job = claim_next_job(case_id=case_id, retry_failed=retry_failed)
        if job is None:
            break
        finished = execute_job(job, sb=sb)
        processed.append(finished.to_dict())
    cleanup_old_completed_jobs(retention_days=7)
    return processed
