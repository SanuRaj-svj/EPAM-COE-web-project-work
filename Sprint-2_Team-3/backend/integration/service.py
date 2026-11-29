"""Run Team 2 for new RFI requests, persist its result, then invoke Team 3.

Primary project: claims_cases, claim_documents, rfi_records.
Team 2 project: package_matching_records (destination for each fresh Team 2 result).
The existing Team 2 engine and Team 3 adapter/generator are reused.
"""
from __future__ import annotations

import os
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


from pathlib import Path
import sys

# Team 3 root directory
ROOT = Path(__file__).resolve().parents[2]

# Main project directory
PROJECT_ROOT = ROOT.parent

# Team directories
TEAM3_DIR = ROOT / "Team-3_M2,M3,M4"
TEAM1_DIR = PROJECT_ROOT / "sprint-2-team1"
TEAM2_DIR = PROJECT_ROOT / "sprint-2-team2"

# Add team directories to Python import path
for directory in [TEAM3_DIR, TEAM1_DIR, TEAM2_DIR]:
    if directory.exists() and str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

load_dotenv(ROOT / ".env")

from services.html_generator import render_rfi_html
from services.rfi_generator import build_case_result, is_rfi_required
from services.team2_adapter import UnsupportedTeam2Result, adapt_team2_output
from services.supabase_repository import save_rfi_record


class IntegrationError(Exception):
    def __init__(self, status_code: int, status: str, message: str, details: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.status = status
        self.message = message
        self.details = details


def _client(url_name: str, key_names: tuple[str, ...]):
    url = os.getenv(url_name)
    key = next((os.getenv(name) for name in key_names if os.getenv(name)), None)
    if not url or not key:
        raise RuntimeError(f"Missing server-side Supabase settings: {url_name} and service key.")
    from supabase import create_client
    return create_client(url, key)


def get_primary_client():
    return _client("SUPABASE_URL", ("SUPABASE_SERVICE_KEY", "SUPABASE_SERVICE_ROLE_KEY"))


def get_team2_client(primary):
    url = os.getenv("TEAM2_SUPABASE_URL")
    key = os.getenv("TEAM2_SUPABASE_SERVICE_KEY") or os.getenv("TEAM2_SUPABASE_SERVICE_ROLE_KEY")
    if not url and not key:
        # Supports a single-project deployment where package_matching_records
        # is created in the same Supabase project as claims_cases.
        return primary
    if not url or not key:
        raise RuntimeError("Set both TEAM2_SUPABASE_URL and TEAM2_SUPABASE_SERVICE_KEY, or neither.")
    from supabase import create_client
    return create_client(url, key)


def _rows(query):
    response = query.execute()
    return response.data or []


def _fetch_case(primary, case_id: str | None, case_number: str | None) -> dict[str, Any] | None:
    if case_id:
        rows = _rows(
            primary.table("claims_cases")
            .select("case_id, case_number, pipeline_stage, case_audit_summary")
            .eq("case_id", case_id)
        )
        row = rows[0] if rows else None
        if row and case_number and str(row.get("case_number", "")).strip() != case_number.strip():
            raise IntegrationError(400, "CASE_IDENTIFIER_MISMATCH",
                                   "case_id and case_number refer to different cases.")
        return row

    rows = _rows(
        primary.table("claims_cases")
        .select("case_id, case_number, pipeline_stage, case_audit_summary")
        .eq("case_number", case_number)
    )
    return rows[0] if rows else None


def _fetch_existing_rfi(primary, case_id: str):
    rows = _rows(primary.table("rfi_records").select("*").eq("case_id", case_id))
    return rows[0] if rows else None


def _team2_audit_from_case(row: dict[str, Any]) -> dict[str, Any] | None:
    """Return the complete Team 2 audit result written by db_runner into claims_cases."""
    audit = row.get("case_audit_summary") or {}
    if not isinstance(audit, dict):
        return None
    team2 = audit.get("sprint2_team2")
    return team2 if isinstance(team2, dict) else None


def _team2_output_from_case(row):
    team2 = _team2_audit_from_case(row)
    if not team2:
        return None
    output = team2.get("output")
    return output if isinstance(output, dict) else None


def _persist_team2_output(
    team2_client,
    *,
    case_id: str,
    case_number: str,
    team2_audit: dict[str, Any],
    output: dict[str, Any],
) -> None:
    """Persist the freshly executed Team 2 result in package_matching_records.

    The table's natural primary key is case_number; case_id is also unique.
    Existing rows for the same case are refreshed with the newest run.
    """
    table = team2_client.table("package_matching_records")

    try:
        by_number = _rows(
            table.select("case_id, case_number")
            .eq("case_number", case_number)
        )
        by_id = _rows(
            table.select("case_id, case_number")
            .eq("case_id", case_id)
        )
    except Exception as exc:
        raise IntegrationError(
            503,
            "TEAM2_DATABASE_UNAVAILABLE",
            "Could not verify Team 2 package_matching_records. Check Team 2 Supabase credentials and SELECT permission.",
            details={"error_type": type(exc).__name__},
        ) from exc

    if by_number and str(by_number[0].get("case_id") or "") not in ("", case_id):
        raise IntegrationError(
            409,
            "TEAM2_CASE_NUMBER_CONFLICT",
            "package_matching_records already associates this case number with a different case_id.",
        )
    if by_id and str(by_id[0].get("case_number") or "") not in ("", case_number):
        raise IntegrationError(
            409,
            "TEAM2_CASE_ID_CONFLICT",
            "package_matching_records already associates this case_id with a different case number.",
        )

    package_match = output.get("package_match") or {}
    completeness = output.get("completeness") or {}
    selected = team2_audit.get("selected_package") or {}
    patient = team2_audit.get("patient") or {}
    preauthorization = team2_audit.get("preauthorization") or {}
    missing = team2_audit.get("missing_mandatory_docs") or []

    # source_file is NOT NULL in the supplied Team 2 table. This value identifies
    # that the row was generated by the API's live Team 2 run (not a source upload).
    record = {
        "case_number": case_number,
        "case_id": case_id,
        "matching_output": output,
        "source_file": f"api-generated:{case_number}",
        "medication_number": output.get("medication_number"),
        "diagnosis": output.get("diagnosis"),
        "procedure_performed": output.get("procedure"),
        "hospital_name": output.get("hospital_name"),
        "patient_age": patient.get("age"),
        "patient_sex": patient.get("sex"),
        "treatment_date": team2_audit.get("treatment_date"),
        "match_status": package_match.get("status"),
        "package_code": package_match.get("selected_package_code"),
        "procedure_code": selected.get("procedure_code"),
        "package_name": selected.get("package_name"),
        "confidence_score": selected.get("confidence"),
        "preauth_status": preauthorization.get("status"),
        "completeness_status": completeness.get("status"),
        "missing_count": len(missing),
        "rfi_message": team2_audit.get("rfi_draft"),
        "engine_version": team2_audit.get("engine_version"),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        # Upsert replaces the result for this case number after the fresh run.
        table.upsert(record, on_conflict="case_number").execute()
    except Exception as exc:
        raise IntegrationError(
            503,
            "TEAM2_PERSIST_FAILED",
            "Team 2 ran successfully, but its output could not be saved to package_matching_records. "
            "Grant SELECT, INSERT and UPDATE to service_role on that table.",
            details={"error_type": type(exc).__name__},
        ) from exc


def _run_team2_for_case(primary, team2_client, case_id: str, case_number: str) -> dict[str, Any]:
    """Execute Team 2 for this new RFI request, then persist its fresh output.

    This intentionally does not read a previous package_matching_records row or
    reuse an old case_audit_summary output. A new RFI request with no existing RFI
    always invokes the supplied Team 2 engine against current Sprint 1 inputs.
    """
    if not case_number:
        raise IntegrationError(400, "CASE_NUMBER_REQUIRED", "The resolved case has no case_number.")

    try:
        from pkg_engine.catalog import Catalog
        import db_runner

        catalogue = Catalog()
        completed = db_runner.run(
            primary,
            catalogue,
            case_numbers=[case_number],
            dry=False,
            force=True,
        )
    except Exception as exc:
        raise IntegrationError(
            503,
            "TEAM2_EXECUTION_FAILED",
            "Team 2 could not evaluate this case. Verify the Team 1 SQLite catalogue, "
            "Sprint 1 FHIR bundle, claim documents and Team 2 dependencies.",
            details={"error_type": type(exc).__name__},
        ) from exc

    if not completed:
        raise IntegrationError(
            409,
            "TEAM2_EXECUTION_NO_RESULT",
            "Team 2 did not process this case. Confirm pipeline_stage is COMPLETED, "
            "master_fhir_bundle_json is present, and claim_documents contain the masked OCR data.",
        )

    refreshed_case = _fetch_case(primary, case_id, case_number)
    team2_audit = _team2_audit_from_case(refreshed_case or {})
    output = team2_audit.get("output") if team2_audit else None
    if not isinstance(output, dict):
        raise IntegrationError(
            409,
            "TEAM2_OUTPUT_MISSING",
            "Team 2 reported completion but no output was found in claims_cases.case_audit_summary.sprint2_team2.output.",
        )

    # The Team 2 report adapter currently omits confidence from package_match,
    # while Team 3's adapter accepts it there. Enrich a copy from the same
    # freshly computed selected_package score; do not mutate Team 2's source audit.
    output = deepcopy(output)
    selected = team2_audit.get("selected_package") or {}
    package_match = output.get("package_match")
    if isinstance(package_match, dict) and selected.get("confidence") is not None:
        package_match.setdefault("confidence_score", selected.get("confidence"))

    # Protect against writing a result under the wrong case if upstream data is stale.
    if str(output.get("case_id") or "") != case_id:
        raise IntegrationError(
            409,
            "TEAM2_CASE_ID_MISMATCH",
            "Team 2 output case_id does not match the requested claims case.",
        )
    if str(output.get("case_number") or "").strip() != case_number.strip():
        raise IntegrationError(
            409,
            "TEAM2_CASE_NUMBER_MISMATCH",
            "Team 2 output case_number does not match the requested claims case.",
        )

    _persist_team2_output(
        team2_client,
        case_id=case_id,
        case_number=case_number,
        team2_audit=team2_audit,
        output=output,
    )
    return output


def _claim_processing_slot(primary, case_id: str):
    """Insert a unique processing marker; the DB unique case_id prevents duplicate work."""
    marker = {
        "case_id": case_id,
        "match_status": "uncertain",
        "rfi_status": "processing",
        "missing_documents": [],
        "rfi_payload": {"status": "PROCESSING"},
        "team2_input_payload": {},
    }
    try:
        inserted = _rows(primary.table("rfi_records").insert(marker))
        if inserted:
            return True, inserted[0]
        # PostgREST may return an empty representation; verify the row exists.
        existing = _fetch_existing_rfi(primary, case_id)
        if existing:
            return False, existing
        raise RuntimeError("Supabase did not confirm the processing marker.")
    except Exception as exc:
        # A concurrent request may have won the unique case_id insert.
        existing = _fetch_existing_rfi(primary, case_id)
        if existing:
            return False, existing
        raise exc


def _remove_processing_marker(primary, case_id: str):
    primary.table("rfi_records").delete().eq("case_id", case_id).execute()


def _existing_response(record):
    is_processing = str(record.get("rfi_status", "")).lower() == "processing"
    return {
        "success": True,
        "status": "PROCESSING" if is_processing else "ALREADY_EXISTS",
        "message": (
            "An RFI generation request for this case is already in progress."
            if is_processing else
            "An RFI record already exists. The pipeline was not run again."
        ),
        "case_id": record.get("case_id"),
        "case_number": record.get("case_number"),
        "rfi_record": record,
        "_http_status": 202 if is_processing else 200,
    }


def generate_or_get_rfi(*, case_id: str | None = None, case_number: str | None = None):
    primary = get_primary_client()
    case_row = _fetch_case(primary, case_id, case_number)
    if not case_row:
        raise IntegrationError(404, "CASE_NOT_FOUND", "No claims_cases row matched the supplied identifier.")

    resolved_id = str(case_row["case_id"])
    resolved_number = str(case_row.get("case_number") or "")

    # Fast idempotency check: existing RFI means do not execute any Team 2/Team 3 work.
    existing = _fetch_existing_rfi(primary, resolved_id)
    if existing:
        return _existing_response(existing)

    if str(case_row.get("pipeline_stage", "")).upper() != "COMPLETED":
        raise IntegrationError(409, "CASE_NOT_READY",
                               "The case has not reached pipeline_stage COMPLETED.")

    # Claim the unique row before doing work. The UNIQUE(case_id) constraint ensures
    # another API worker cannot independently start the same case at the same time.
    claimed, record = _claim_processing_slot(primary, resolved_id)
    if not claimed:
        return _existing_response(record)

    try:
        # A case with no existing RFI is a new RFI-generation job: run Team 2 now.
        # Do not require a pre-existing row in package_matching_records; Team 2 creates it.
        team2_client = get_team2_client(primary)
        team2_output = _run_team2_for_case(
            primary,
            team2_client,
            resolved_id,
            resolved_number,
        )

        try:
            adapted = adapt_team2_output(
                team2_output,
                database_case_id=resolved_id,
                database_case_number=resolved_number,
            )
        except UnsupportedTeam2Result as exc:
            raise IntegrationError(409, "MANUAL_REVIEW_REQUIRED", str(exc)) from exc

        rfi_result = build_case_result(adapted)
        html_text = render_rfi_html(rfi_result) if is_rfi_required(rfi_result) else None

        saved = save_rfi_record(
            primary,
            case_id=resolved_id,
            team2_input=team2_output,
            rfi_result=rfi_result,
            rfi_html=html_text,
            case_number=adapted.get("case_number") or resolved_number,
            confidence_score=adapted.get("_confidence_score"),
        )
        return {
            "success": True,
            "status": "CREATED",
            "message": "RFI generated and saved successfully.",
            "case_id": resolved_id,
            "case_number": resolved_number,
            "rfi_record": saved,
            "_http_status": 201,
        }
    except Exception:
        # Remove only our processing marker. If a final record was committed
        # despite a transport/response error, preserve it and keep idempotency.
        try:
            current = _fetch_existing_rfi(primary, resolved_id)
            if current and str(current.get("rfi_status", "")).lower() == "processing":
                _remove_processing_marker(primary, resolved_id)
        except Exception:
            pass
        raise


def api_result_for_exception(exc: IntegrationError):
    return {
        "success": False,
        "status": exc.status,
        "message": exc.message,
        "details": exc.details,
        "_http_status": exc.status_code,
    }
