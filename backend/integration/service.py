
from __future__ import annotations

import logging
import os
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = ROOT


TEAM3_DIR = ROOT / "Team-3_M2,M3,M4"
TEAM1_DIR = PROJECT_ROOT / "sprint-2-team1"
TEAM2_DIR = PROJECT_ROOT / "sprint-2-team2"


for directory in [TEAM2_DIR, TEAM1_DIR, TEAM3_DIR]:
    if directory.exists() and str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

load_dotenv(ROOT / ".env")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.html_generator import render_rfi_html
from services.rfi_generator import build_case_result, is_rfi_required
from services.team2_adapter import UnsupportedTeam2Result, adapt_team2_output
from services.supabase_repository import save_rfi_record


logger = logging.getLogger(__name__)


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
    """Return the primary AI_Prior_Authorization client.

    The legacy separate sprint-2 Supabase project (rjbllgqudwznitugytdt) has been
    consolidated into AI_Prior_Authorization (vshjpyqzdccdncdrclvf), so Team 2 reads
    and writes must always use the primary client.
    """
    if (
        os.getenv("TEAM2_SUPABASE_URL")
        or os.getenv("TEAM2_SUPABASE_SERVICE_KEY")
        or os.getenv("TEAM2_SUPABASE_SERVICE_ROLE_KEY")
    ):
        logger.warning(
            "TEAM2_SUPABASE_* environment variables are deprecated and ignored; "
            "using primary SUPABASE_URL client."
        )
    return primary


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


RFI_RECORD_COLUMNS = (
    "rfi_id, case_id, case_number, rfi_status, match_status, "
    "matched_package_code, confidence_score, missing_documents, "
    "rfi_message, rfi_payload, rfi_html, team2_input_payload, "
    "created_at, updated_at"
)


def _fetch_existing_rfi(primary, case_id: str):
    rows = _rows(primary.table("rfi_records").select(RFI_RECORD_COLUMNS).eq("case_id", case_id))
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

    table = team2_client.table("package_matching_records")

    try:
        sel = table.select("case_id, case_number")
        if hasattr(sel, "or_") and not any(ch in case_number for ch in (",", "(", ")", '"')):
            matches = _rows(sel.or_(f"case_number.eq.{case_number},case_id.eq.{case_id}"))
            by_number = [r for r in matches if str(r.get("case_number") or "") == case_number]
            by_id = [r for r in matches if str(r.get("case_id") or "") == case_id]
        else:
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
        import importlib.util
        runner_path = (TEAM2_DIR / "db_runner.py").resolve()
        db_runner = sys.modules.get("db_runner")
        loaded_path = Path(getattr(db_runner, "__file__", "")).resolve() if db_runner else None
        if loaded_path != runner_path:
            spec = importlib.util.spec_from_file_location("sprint2_team2_db_runner", runner_path)
            if spec is None or spec.loader is None:
                raise ImportError("Team 2 runner could not be loaded")
            db_runner = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = db_runner
            spec.loader.exec_module(db_runner)
        from pkg_engine.catalog import Catalog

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


    output = deepcopy(output)
    selected = team2_audit.get("selected_package") or {}
    package_match = output.get("package_match")
    if isinstance(package_match, dict) and selected.get("confidence") is not None:
        package_match.setdefault("confidence_score", selected.get("confidence"))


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

        existing = _fetch_existing_rfi(primary, case_id)
        if existing:
            return False, existing
        raise RuntimeError("Supabase did not confirm the processing marker.")
    except Exception as exc:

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


def _snapshot_previous_rfi(primary, existing_rfi: dict[str, Any]) -> None:
    """Record minimal audit marker when an existing RFI is reopened for re-evaluation
    without duplicating full RFI payload snapshots."""
    try:
        from uploader.repository import log_audit

        case_id = str(existing_rfi.get("case_id") or "")
        if case_id:
            log_audit(primary, case_id=case_id, action="RFI_REOPENED_FOR_REEVALUATION")
    except Exception:
        pass


def _adapt_known_requirements_met(
    team2_output: dict[str, Any],
    *,
    database_case_id: str,
    database_case_number: str,
) -> dict[str, Any]:
    package = team2_output.get("package_match") or {}
    completeness = team2_output.get("completeness") or {}
    requirements = []
    for req in completeness.get("requirements") or []:
        if not isinstance(req, dict) or req.get("status") != "PRESENT":
            raise IntegrationError(409, "MANUAL_REVIEW_REQUIRED", "Inconsistent requirements checklist.")
        item = {
            "requirement_id": str(req.get("requirement_id") or req.get("document_name") or "REQ"),
            "document_name": str(req.get("document_name") or ""),
            "status": "PRESENT" if str(req.get("status") or "").upper() == "PRESENT" else "MISSING",
        }
        if req.get("reason") is not None:
            item["reason"] = req["reason"]
        if req.get("source_reference") is not None:
            item["source_reference"] = req["source_reference"]
        requirements.append(item)

    adapted: dict[str, Any] = {
        "case_id": str(database_case_id),
        "case_number": database_case_number,
        "medication_number": str(team2_output.get("medication_number") or "").strip() or "Not provided in source data",
        "diagnosis": str(team2_output.get("diagnosis") or "").strip() or "Not available in extracted clinical facts",
        "procedure": str(team2_output.get("procedure") or "").strip() or "Not available in extracted clinical facts",
        "hospital_name": str(team2_output.get("hospital_name") or "").strip() or "Not available in source records",
        "package_match": {
            "status": "MATCHED",
            "selected_package_code": str(package.get("selected_package_code") or "").strip(),
        },
        "completeness": {
            "status": "COMPLETE",
            "requirements": requirements,
        },
        "_confidence_score": package.get("confidence_score"),
    }
    recommended = completeness.get("recommended_not_mandatory")
    if isinstance(recommended, list) and all(isinstance(x, str) and x.strip() for x in recommended):
        adapted["completeness"]["recommended_not_mandatory"] = recommended
    return adapted


def generate_or_get_rfi(
    *,
    case_id: str | None = None,
    case_number: str | None = None,
    _already_claimed: bool = False,
    force_recheck: bool = False,
):
    primary = get_primary_client()
    case_row = _fetch_case(primary, case_id, case_number)
    if not case_row:
        raise IntegrationError(404, "CASE_NOT_FOUND", "No claims_cases row matched the supplied identifier.")

    resolved_id = str(case_row["case_id"])
    resolved_number = str(case_row.get("case_number") or "")

    existing = _fetch_existing_rfi(primary, resolved_id)
    previous_rfi_backup = deepcopy(existing) if (existing and force_recheck and str(existing.get("rfi_status", "")).lower() != "processing") else None
    if existing and not (_already_claimed and str(existing.get("rfi_status", "")).lower() == "processing"):
        if not force_recheck or str(existing.get("rfi_status", "")).lower() == "processing":
            return _existing_response(existing)

    if str(case_row.get("pipeline_stage", "")).upper() != "COMPLETED":
        raise IntegrationError(409, "CASE_NOT_READY",
                               "The case has not reached pipeline_stage COMPLETED.")

    if _already_claimed:
        if not existing or str(existing.get("rfi_status", "")).lower() != "processing":
            raise IntegrationError(409, "PROCESSING_SLOT_MISSING", "The pipeline processing slot is no longer available.")
    elif previous_rfi_backup is not None:
        _snapshot_previous_rfi(primary, previous_rfi_backup)
        primary.table("rfi_records").update(
            {"rfi_status": "processing", "updated_at": datetime.now(timezone.utc).isoformat()}
        ).eq("case_id", resolved_id).execute()
    else:
        claimed, record = _claim_processing_slot(primary, resolved_id)
        if not claimed:
            return _existing_response(record)

    try:

        team2_client = get_team2_client(primary)
        team2_output = _run_team2_for_case(
            primary,
            team2_client,
            resolved_id,
            resolved_number,
        )

        package_status = str((team2_output.get("package_match") or {}).get("status") or "").upper()
        comp_status = str((team2_output.get("completeness") or {}).get("status") or "").upper()

        # Refresh controls cache reuse, not interpretation of a fresh checklist.
        if package_status == "MATCHED" and comp_status == "KNOWN_REQUIREMENTS_MET":
            adapted = _adapt_known_requirements_met(
                team2_output,
                database_case_id=resolved_id,
                database_case_number=resolved_number,
            )
        else:
            try:
                adapted = adapt_team2_output(
                    team2_output,
                    database_case_id=resolved_id,
                    database_case_number=resolved_number,
                )
            except UnsupportedTeam2Result as exc:
                raise IntegrationError(409, "MANUAL_REVIEW_REQUIRED", str(exc)) from exc

        rfi_result = build_case_result(adapted)
        if comp_status == "KNOWN_REQUIREMENTS_MET":
            rfi_result["completeness_scope"] = "KNOWN_REQUIREMENTS_ONLY"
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
            "status": "UPDATED" if previous_rfi_backup is not None else "CREATED",
            "message": "RFI evaluated and saved successfully.",
            "case_id": resolved_id,
            "case_number": resolved_number,
            "rfi_record": saved,
            "_http_status": 200 if previous_rfi_backup is not None else 201,
        }
    except Exception:
        try:
            current = _fetch_existing_rfi(primary, resolved_id)
            if current and str(current.get("rfi_status", "")).lower() == "processing":
                if previous_rfi_backup is not None:
                    restore_fields = {k: v for k, v in previous_rfi_backup.items() if k != "rfi_id"}
                    primary.table("rfi_records").update(restore_fields).eq("case_id", resolved_id).execute()
                else:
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
