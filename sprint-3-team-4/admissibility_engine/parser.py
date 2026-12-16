"""Load and validate Team 2 output JSON without changing its structure."""

import json
from pathlib import Path
from typing import Any


class InputValidationError(ValueError):
    """Raised when a Team 2 JSON file does not meet the expected input contract."""


def load_team2_json(file_path: str | Path) -> dict[str, Any]:
    """Read one Team 2 output JSON file and perform basic structural validation."""
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    if not path.is_file():
        raise InputValidationError(f"Input path is not a file: {path}")

    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except json.JSONDecodeError as exc:
        raise InputValidationError(
            f"Invalid JSON in {path.name}: line {exc.lineno}, column {exc.colno}"
        ) from exc

    validate_team2_data(data)
    return data


def validate_team2_data(data: Any) -> None:
    """Validate required Team 2 container fields; do not rewrite or normalize them."""
    if not isinstance(data, dict):
        raise InputValidationError("The JSON root must be an object.")

    if not data.get("case_number"):
        raise InputValidationError("Missing required field: case_number")

    if not isinstance(data.get("clinical_facts"), list):
        raise InputValidationError("clinical_facts must be a list.")

    policy = data.get("policy_verification")
    if not isinstance(policy, dict):
        raise InputValidationError("policy_verification must be an object.")

    if "overall_status" not in policy:
        raise InputValidationError(
            "Missing required field: policy_verification.overall_status"
        )

    for index, finding in enumerate(data["clinical_facts"]):
        if not isinstance(finding, dict):
            raise InputValidationError(
                f"clinical_facts[{index}] must be an object."
            )
        if not isinstance(finding.get("policy_match"), dict):
            raise InputValidationError(
                f"clinical_facts[{index}].policy_match must be an object."
            )

    missing = policy.get("missing_evidence", [])
    if missing is not None and not isinstance(missing, list):
        raise InputValidationError(
            "policy_verification.missing_evidence must be a list or null."
        )
