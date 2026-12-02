
from __future__ import annotations

import copy
import math
import re
import uuid
from typing import Any


class UnsupportedTeam2Result(ValueError):
    """Raised when the Team 2 state cannot safely be represented by the RFI engine."""


_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def _is_valid_uuid(value: str) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return _UUID_RE.match(value) is not None


def _display_value(value: Any, fallback: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return fallback


def adapt_team2_output(
    output: dict[str, Any],
    *,
    database_case_id: str,
    database_case_number: str | None = None,
) -> dict[str, Any]:
    if not isinstance(database_case_id, str) or not database_case_id.strip():
        raise UnsupportedTeam2Result("database_case_id must be a non-empty string")
    if not _is_valid_uuid(database_case_id):
        raise UnsupportedTeam2Result(
            f"database_case_id is not a valid UUID: {database_case_id!r}"
        )

    if not isinstance(output, dict):
        raise UnsupportedTeam2Result("Team 2 output must be a JSON object")

    raw_db_case_number = database_case_number
    db_cn = raw_db_case_number.strip() if isinstance(raw_db_case_number, str) else ""
    t2_cn_raw = output.get("case_number")
    t2_cn = t2_cn_raw.strip() if isinstance(t2_cn_raw, str) else ""

    if not db_cn:
        raise UnsupportedTeam2Result(
            "database_case_number is missing or empty; cannot safely associate "
            "this Team 2 output with a database row"
        )
    if not t2_cn:
        raise UnsupportedTeam2Result(
            f"Team 2 output.case_number is missing or empty for database case {db_cn!r}; "
            "cannot verify cross-team case association"
        )
    if db_cn != t2_cn:
        raise UnsupportedTeam2Result(
            f"Case-number mismatch: database has {db_cn!r} but Team 2 output has {t2_cn!r}. "
            "Refusing to persist to prevent cross-case contamination."
        )

    # --- Package match status ---
    package = output.get("package_match")
    if not isinstance(package, dict):
        raise UnsupportedTeam2Result("Team 2 output is missing package_match")

    raw_match_status = str(package.get("status") or "").upper()
    if raw_match_status not in {"MATCHED", "NO_MATCH", "AMBIGUOUS", "NEEDS_REVIEW"}:
        raise UnsupportedTeam2Result(
            f"Unsupported Team 2 package_match.status: {raw_match_status or '(empty)'}"
        )

    adapted: dict[str, Any] = {
        "case_id": str(database_case_id),
        "case_number": db_cn,
        "medication_number": _display_value(
            output.get("medication_number"), "Not provided in source data"
        ),
        "diagnosis": _display_value(
            output.get("diagnosis"), "Not available in extracted clinical facts"
        ),
        "procedure": _display_value(
            output.get("procedure"), "Not available in extracted clinical facts"
        ),
        "hospital_name": _display_value(
            output.get("hospital_name"), "Not available in source records"
        ),
    }

    if raw_match_status != "MATCHED":
        adapted["package_match"] = {
            "status": "NO_MATCH",
            "selected_package_code": None,
        }
        return adapted

    package_code = package.get("selected_package_code")
    if not isinstance(package_code, str) or not package_code.strip():
        raise UnsupportedTeam2Result(
            "Team 2 marked the package MATCHED but supplied no selected_package_code"
        )
    confidence_raw = package.get("confidence_score")
    if confidence_raw is not None:
        if isinstance(confidence_raw, bool) or not isinstance(confidence_raw, (int, float)):
            raise UnsupportedTeam2Result(
                f"package_match.confidence_score must be a numeric value; "
                f"got {type(confidence_raw).__name__}: {confidence_raw!r}"
            )
        if not math.isfinite(confidence_raw):
            raise UnsupportedTeam2Result(
                f"package_match.confidence_score must be finite; got {confidence_raw!r}"
            )
        if not (0.0 <= confidence_raw <= 1.0):
            raise UnsupportedTeam2Result(
                f"package_match.confidence_score must be between 0 and 1; "
                f"got {confidence_raw!r}"
            )
    adapted["_confidence_score"] = confidence_raw

    # --- Completeness ---
    completeness = output.get("completeness")
    if not isinstance(completeness, dict):
        raise UnsupportedTeam2Result("Matched Team 2 result is missing completeness")
    raw_completeness = str(completeness.get("status") or "").upper()

    if raw_completeness == "COMPLETE":
        raise UnsupportedTeam2Result(
            "Team 2 completeness.status 'COMPLETE' is not a documented Team 2 output "
            "(Team 2 engine uses KNOWN_REQUIREMENTS_MET instead); "
            "reject to prevent false approval"
        )
    if raw_completeness == "KNOWN_REQUIREMENTS_MET":
        raise UnsupportedTeam2Result(
            "Team 2 status KNOWN_REQUIREMENTS_MET is not full COMPLETE; "
            "await authoritative package guidelines/reviewer decision"
        )
    if raw_completeness == "NEEDS_REVIEW":
        raise UnsupportedTeam2Result(
            "Team 2 completeness is NEEDS_REVIEW; manual review is required"
        )
    if raw_completeness == "NOT_CHECKED":
        raise UnsupportedTeam2Result(
            "Team 2 document checks are NOT_CHECKED; no RFI decision can be generated"
        )
    if raw_completeness not in {"INCOMPLETE"}:
        raise UnsupportedTeam2Result(
            f"Unsupported Team 2 completeness.status: {raw_completeness or '(empty)'}"
        )

    requirements = completeness.get("requirements")
    if not isinstance(requirements, list):
        raise UnsupportedTeam2Result("Team 2 completeness.requirements must be an array")

    adapted_requirements: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, requirement in enumerate(requirements, start=1):
        if not isinstance(requirement, dict):
            raise UnsupportedTeam2Result(
                f"Team 2 requirement #{index} must be a JSON object"
            )

        # Validate requirement_id and document_name as non-empty strings.
        req_id = requirement.get("requirement_id")
        if not isinstance(req_id, str) or not req_id.strip():
            raise UnsupportedTeam2Result(
                f"Team 2 requirement #{index} has a missing or empty requirement_id"
            )
        req_id = req_id.strip()
        if req_id in seen_ids:
            raise UnsupportedTeam2Result(
                f"Duplicate requirement_id {req_id!r} in Team 2 output"
            )
        seen_ids.add(req_id)

        doc_name = requirement.get("document_name")
        if not isinstance(doc_name, str) or not doc_name.strip():
            raise UnsupportedTeam2Result(
                f"Team 2 requirement #{index} ({req_id!r}) has a missing or empty document_name"
            )

        # Validate optional string fields.
        reason = requirement.get("reason")
        if reason is not None and not isinstance(reason, str):
            raise UnsupportedTeam2Result(
                f"Team 2 requirement {req_id!r} 'reason' must be a string when present"
            )
        source_ref = requirement.get("source_reference")
        if source_ref is not None and not isinstance(source_ref, str):
            raise UnsupportedTeam2Result(
                f"Team 2 requirement {req_id!r} 'source_reference' must be a string when present"
            )

        status = str(requirement.get("status") or "").upper()
        if status == "EXPIRED":
            status = "MISSING"
            if isinstance(reason, str) and reason.strip():
                reason = "Document is expired. " + reason.strip()
            else:
                reason = "Document is expired and a current copy is required."
        elif status == "NEEDS_REVIEW":
            raise UnsupportedTeam2Result(
                f"Requirement {req_id} needs manual review"
            )
        elif status not in {"PRESENT", "MISSING"}:
            raise UnsupportedTeam2Result(
                f"Unsupported status {status or '(empty)'} in requirement #{index}"
            )

        adapted_item: dict[str, Any] = {
            "requirement_id": req_id,
            "document_name": doc_name.strip(),
            "status": status,
        }
        if reason is not None:
            adapted_item["reason"] = reason
        if source_ref is not None:
            adapted_item["source_reference"] = source_ref
        adapted_requirements.append(adapted_item)

    adapted["package_match"] = {
        "status": "MATCHED",
        "selected_package_code": package_code.strip(),
    }
    adapted["completeness"] = {
        "status": raw_completeness,
        "requirements": adapted_requirements,
    }
    recommended = completeness.get("recommended_not_mandatory")
    if recommended is not None:
        if not isinstance(recommended, list):
            raise UnsupportedTeam2Result(
                "completeness.recommended_not_mandatory must be an array when present"
            )
        for i, item in enumerate(recommended, start=1):
            if not isinstance(item, str) or not item.strip():
                raise UnsupportedTeam2Result(
                    f"completeness.recommended_not_mandatory[{i}] must be a non-empty string"
                )
        adapted["completeness"]["recommended_not_mandatory"] = recommended

    return adapted
