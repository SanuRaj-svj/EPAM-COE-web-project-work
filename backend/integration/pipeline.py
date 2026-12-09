from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEAM3_DIR = ROOT / "Team-3_M2,M3,M4"
OCR_DIR = ROOT / "OCR_reader"
PII_DIR = ROOT / "squad2_pii"
EXTRACTOR_DIR = ROOT / "squad3_extractor"
TEAM1_DIR = ROOT / "sprint-2-team1"
TEAM2_DIR = ROOT / "sprint-2-team2"

for directory in (TEAM2_DIR, TEAM1_DIR, TEAM3_DIR, OCR_DIR, PII_DIR, EXTRACTOR_DIR):
    value = str(directory)
    if value not in sys.path:
        sys.path.insert(0, value)

from .service import (
    IntegrationError,
    _claim_processing_slot,
    _existing_response,
    _fetch_case,
    _fetch_existing_rfi,
    _remove_processing_marker,
    generate_or_get_rfi,
    get_primary_client,
)


def _case_stage(primary, case_id: str) -> str:
    rows = primary.table("claims_cases").select("pipeline_stage").eq("case_id", case_id).execute().data or []
    if not rows:
        raise IntegrationError(404, "CASE_NOT_FOUND", "The case disappeared during processing.")
    return str(rows[0].get("pipeline_stage") or "").upper()


def _stage_response(case_id: str, case_number: str, stage: str, message: str, extra: dict | None = None):
    result = {
        "success": True,
        "status": stage,
        "case_id": case_id,
        "case_number": case_number,
        "pipeline_stage": stage,
        "message": message,
        "requires_action": stage in {"PENDING_HUMAN_REVIEW", "RFI_RESCAN_REQUIRED"},
    }
    if extra:
        result.update(extra)
    result["_http_status"] = 202
    return result


def _run_ocr(primary, case_number: str):
    from OCR_reader.supabase_runner import run_supabase_batch_pipeline
    manifest = run_supabase_batch_pipeline(primary, case_numbers=[case_number])
    if not manifest:
        raise IntegrationError(503, "OCR_NO_RESULT", "OCR did not return a processing manifest.")
    return manifest


def _run_pii(primary, case_number: str):
    from squad2_pii import db_runner as pii_runner
    pii_runner.run(primary, [case_number], dry=False)


def _run_extractor(primary, case_number: str):
    from squad3_extractor import db_runner as extractor_runner
    from squad3_extractor.extractor import extract_clinical_facts
    extractor_runner.run(primary, extract_clinical_facts, [case_number], dry=False, force=False)


def _hold_for_human_review(primary, case_number: str) -> int:
    from orchestrator.human_review import hold_cases_for_review, get_review_queue
    held = hold_cases_for_review(primary)
    count = sum(n for cn, n in held if cn == case_number)
    if count:
        return count
    return len(get_review_queue(primary, case_number))


def _rescan_documents(primary, case_id: str) -> list[dict]:
    return primary.table("claim_documents").select(
        "doc_id, file_name, rfi_reason, processing_status"
    ).eq("case_id", case_id).eq("processing_status", "RFI_BLURRY_SCAN").execute().data or []


def process_case_pipeline(*, case_id: str | None = None, case_number: str | None = None):
    primary = get_primary_client()
    case = _fetch_case(primary, case_id, case_number)
    if not case:
        raise IntegrationError(404, "CASE_NOT_FOUND", "No claims_cases row matched the supplied identifier.")

    resolved_id = str(case["case_id"])
    resolved_number = str(case.get("case_number") or "")
    existing = _fetch_existing_rfi(primary, resolved_id)
    if existing:
        return _existing_response(existing)

    claimed, marker = _claim_processing_slot(primary, resolved_id)
    if not claimed:
        return _existing_response(marker)

    try:
        stage = _case_stage(primary, resolved_id)
        if stage == "PENDING_OCR":
            _run_ocr(primary, resolved_number)
            stage = _case_stage(primary, resolved_id)

        if stage == "PENDING_PII":
            review_count = _hold_for_human_review(primary, resolved_number)
            stage = _case_stage(primary, resolved_id)
            if stage == "PENDING_HUMAN_REVIEW" or review_count:
                _remove_processing_marker(primary, resolved_id)
                return _stage_response(
                    resolved_id,
                    resolved_number,
                    "PENDING_HUMAN_REVIEW",
                    "OCR output needs human verification before PII masking can continue.",
                    {"pending_review_blocks": review_count},
                )
            _run_pii(primary, resolved_number)
            stage = _case_stage(primary, resolved_id)

        if stage == "PENDING_HUMAN_REVIEW":
            review_count = _hold_for_human_review(primary, resolved_number)
            _remove_processing_marker(primary, resolved_id)
            return _stage_response(
                resolved_id,
                resolved_number,
                stage,
                "This case is waiting for human verification of OCR text.",
                {"pending_review_blocks": review_count},
            )

        if stage == "RFI_RESCAN_REQUIRED":
            _remove_processing_marker(primary, resolved_id)
            return _stage_response(
                resolved_id,
                resolved_number,
                stage,
                "One or more pages need a clearer scan. Upload replacement documents and submit the case again.",
                {"rescan_documents": _rescan_documents(primary, resolved_id)},
            )

        if stage == "PENDING_FHIR":
            _run_extractor(primary, resolved_number)
            stage = _case_stage(primary, resolved_id)

        if stage != "COMPLETED":
            _remove_processing_marker(primary, resolved_id)
            return _stage_response(
                resolved_id,
                resolved_number,
                stage or "NOT_READY",
                f"The pipeline stopped at {stage or 'an unknown stage'}. Check document statuses and logs before retrying.",
            )

        return generate_or_get_rfi(
            case_id=resolved_id,
            case_number=resolved_number,
            _already_claimed=True,
        )
    except Exception:
        try:
            current = _fetch_existing_rfi(primary, resolved_id)
            if current and str(current.get("rfi_status", "")).lower() == "processing":
                _remove_processing_marker(primary, resolved_id)
        except Exception:
            pass
        raise


def intake_uploaded_case(case_number: str, uploaded_files, replace: bool = False):
    from orchestrator.common import MAX_UPLOAD_BYTES, SUPPORTED_EXTS, safe_filename
    from orchestrator.intake import IntakeError, intake_case
    with tempfile.TemporaryDirectory(prefix="claim_intake_") as temporary:
        paths = []
        for uploaded in uploaded_files:
            original_name = safe_filename(Path(uploaded.name).name)
            suffix = Path(original_name).suffix.lower()
            if suffix not in SUPPORTED_EXTS:
                raise IntegrationError(400, "UNSUPPORTED_DOCUMENT", f"Unsupported file type: {original_name}")
            if uploaded.size > MAX_UPLOAD_BYTES:
                limit_mb = MAX_UPLOAD_BYTES // (1024 * 1024)
                raise IntegrationError(400, "DOCUMENT_TOO_LARGE", f"{original_name} exceeds the {limit_mb} MB limit.")
            destination = Path(temporary) / original_name
            if destination.exists():
                raise IntegrationError(400, "DUPLICATE_FILENAME", f"A document named {original_name} was uploaded more than once.")
            with destination.open("wb") as stream:
                for chunk in uploaded.chunks():
                    stream.write(chunk)
            paths.append(destination)
        try:
            summary = intake_case(get_primary_client(), case_number, paths, replace=replace, dry=False)
        except IntakeError as exc:
            raise IntegrationError(400, "INTAKE_REJECTED", str(exc)) from exc
    return summary
