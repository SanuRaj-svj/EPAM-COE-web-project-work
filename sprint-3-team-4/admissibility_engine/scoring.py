
"""Initial scoring components for Team 4's Admissibility Confidence Engine."""

class ScoringInputError(ValueError):
    """Raised when Team 2 input cannot be scored using agreed rules."""


POLICY_STATUS_POINTS = {
    "SUPPORTS_COVERAGE": 40,
    "EVIDENCE_INCOMPLETE": 40,
    "NEEDS_REVIEW": 20,
    "INSUFFICIENT_PATIENT_EVIDENCE": 15,
    "CONFLICT_FOUND": 0,
    "NO_APPROVED_POLICY_CLAUSES": 0,
}


def score_policy_compliance(team2_data: dict) -> int:
    """Calculate Policy Compliance points (0–40)."""

    if not isinstance(team2_data, dict):
        raise ScoringInputError("Team 2 input must be a JSON object.")

    policy_verification = team2_data.get("policy_verification")

    if not isinstance(policy_verification, dict):
        raise ScoringInputError(
            "Missing or invalid 'policy_verification' object."
        )

    status = policy_verification.get("overall_status")

    if not isinstance(status, str) or not status:
        raise ScoringInputError(
            "Missing or invalid 'policy_verification.overall_status'."
        )

    if status not in POLICY_STATUS_POINTS:
        raise ScoringInputError(
            f"Unrecognized policy status: {status!r}. "
            "Check the Team 2 output before scoring."
        )

    return POLICY_STATUS_POINTS[status]

def _normalise_item_name(item: str) -> str:
    """Normalise an item name to identify duplicates."""
    return " ".join(item.casefold().replace("_", " ").split())


def _is_patient_information(item: str) -> bool:
    """Identify missing patient information or date fields."""
    item_lower = item.casefold()

    keywords = (
        "date",
        "patient information",
        "patient history",
        "pre-existing condition",
        "medical history",
    )

    return any(keyword in item_lower for keyword in keywords)


def score_evidence_availability(team2_data: dict) -> int:
    """Calculate Evidence Availability points (5–35)."""

    if not isinstance(team2_data, dict):
        raise ScoringInputError("Team 2 input must be a JSON object.")

    policy_verification = team2_data.get("policy_verification")

    if not isinstance(policy_verification, dict):
        raise ScoringInputError(
            "Missing or invalid 'policy_verification' object."
        )

    missing_evidence = policy_verification.get("missing_evidence", [])

    if not isinstance(missing_evidence, list):
        raise ScoringInputError(
            "'policy_verification.missing_evidence' must be a list."
        )

    deductions = 0
    counted_items = set()

    # Count missing evidence items.
    for entry in missing_evidence:

        if not isinstance(entry, dict):
            raise ScoringInputError(
                "Each missing evidence entry must be an object."
            )

        item = entry.get("item")
        source = entry.get("source")

        if not isinstance(item, str) or not item.strip():
            raise ScoringInputError(
                "Every missing evidence entry must have an item name."
            )

        if source not in ("policy", "sprint2_package", "patient"):
            raise ScoringInputError(
                f"Unrecognized missing evidence source: {source!r}"
            )

        normalised_item = _normalise_item_name(item)

        if normalised_item in counted_items:
            continue

        counted_items.add(normalised_item)

        # Sprint 2 requirements
        if source == "sprint2_package":
            deductions += 4

        # Missing patient-provided evidence 
        elif source == "patient":
            deductions += 6

        # Missing patient information/date under policy requirements.
        elif _is_patient_information(item):
            deductions += 6

        # Other policy-required missing evidence.
        else:
            deductions += 8

    # Check admission and discharge dates independently.
    for date_field in ("admission_date", "discharge_date"):

        if not team2_data.get(date_field):
            normalised_field = _normalise_item_name(date_field)

            if normalised_field not in counted_items:
                counted_items.add(normalised_field)
                deductions += 6

    # Apply the maximum deduction and minimum score.
    deductions = min(deductions, 30)

    return max(5, 35 - deductions)

EVIDENCE_STRENGTH_POINTS = {
    "CORROBORATED": 15,
    "SINGLE_SOURCE": 9,
    "NO_SOURCE_DOCUMENT": 3,
    "NO_EVIDENCE": 0,
    "NO_VALID_EVIDENCE": 0,
}

CLAUSE_MATCH_POINTS = {
    "strong": 10,
    "general": 6,
    "weak": 5,
}


def score_clinical_finding_matches(team2_data: dict) -> dict:
    """Calculate Clinical Finding Matches (maximum 25 points)."""

    if not isinstance(team2_data, dict):
        raise ScoringInputError("Team 2 input must be a JSON object.")

    clinical_facts = team2_data.get("clinical_facts")

    if not isinstance(clinical_facts, list):
        raise ScoringInputError("'clinical_facts' must be a list.")

    evidence_scores = []
    clause_scores = []
    flags = []

    for finding in clinical_facts:

        if not isinstance(finding, dict):
            raise ScoringInputError(
                "Each clinical finding must be an object."
            )

        policy_match = finding.get("policy_match")

        if not isinstance(policy_match, dict):
            raise ScoringInputError(
                "Each clinical finding must contain policy_match."
            )

        # Supporting investigations are excluded.
        if policy_match.get("status") == "INVESTIGATION_SKIPPED":
            continue

        evidence_strength = policy_match.get("evidence_strength")

        if evidence_strength not in EVIDENCE_STRENGTH_POINTS:
            raise ScoringInputError(
                f"Unknown evidence strength: {evidence_strength!r}"
            )

        evidence_scores.append(
            EVIDENCE_STRENGTH_POINTS[evidence_strength]
        )

        clauses = policy_match.get("clauses", [])

        if not isinstance(clauses, list):
            raise ScoringInputError(
                "Clinical finding clauses must be a list."
            )

        best_clause_score = 0

        for clause in clauses:

            if not isinstance(clause, dict):
                raise ScoringInputError(
                    "Each policy clause must be an object."
                )

            match = clause.get("match")

            if match not in CLAUSE_MATCH_POINTS and match is not None:
                raise ScoringInputError(
                    f"Unknown clause match: {match!r}"
                )

            best_clause_score = max(
                best_clause_score,
                CLAUSE_MATCH_POINTS.get(match, 0)
            )

        clause_scores.append(best_clause_score)

        # Citation verification affects review flags, not points.
        citations = finding.get("citations", [])

        if not isinstance(citations, list):
            raise ScoringInputError(
                "Clinical finding citations must be a list."
            )

        for citation in citations:

            if not isinstance(citation, dict):
                raise ScoringInputError(
                    "Each citation must be an object."
                )

            verified = citation.get("verified")

            if verified is False:
                flags.append("CITATION_REQUIRES_MANUAL_REVIEW")

            elif verified is None:
                flags.append("CITATION_VERIFICATION_UNAVAILABLE")

    if not evidence_scores:
        return {
            "score": None,
            "evidence_strength_points": None,
            "clause_match_points": None,
            "eligible_findings": 0,
            "flags": ["NO_ELIGIBLE_CLINICAL_FINDINGS"],
        }

    average_evidence = sum(evidence_scores) / len(evidence_scores)
    average_clause = sum(clause_scores) / len(clause_scores)

    total_score = round(average_evidence + average_clause, 2)

    return {
        "score": total_score,
        "evidence_strength_points": round(average_evidence, 2),
        "clause_match_points": round(average_clause, 2),
        "eligible_findings": len(evidence_scores),
        "flags": sorted(set(flags)),
    }

def calculate_confidence_score(team2_data: dict) -> dict:
    """Calculate the final admissibility confidence score out of 100."""

    policy_points = score_policy_compliance(team2_data)
    evidence_points = score_evidence_availability(team2_data)
    clinical_result = score_clinical_finding_matches(team2_data)

    clinical_points = clinical_result["score"]

    if clinical_points is None:
        # Normalize using only the available 75 points.
        confidence_score = round(
            (policy_points + evidence_points) / 75 * 100, 2
        )
        score_status = "PARTIAL"
    else:
        confidence_score = round(
            policy_points + evidence_points + clinical_points, 2
        )
        score_status = "COMPLETE"

    flags = list(clinical_result["flags"])

    if clinical_points is None:
        flags.append("CLINICAL_FINDING_SCORE_UNAVAILABLE")

    policy_status = team2_data["policy_verification"]["overall_status"]

    justification = [
        f"Policy compliance: {policy_status} "
        f"({policy_points}/40 points).",
        f"Evidence availability: {evidence_points}/35 points.",
    ]

    if clinical_points is None:
        justification.append(
            "Clinical finding score unavailable; "
            "remaining components were proportionally normalized."
        )
    else:
        justification.append(
            f"Clinical finding matches: {clinical_points}/25 points "
            f"across {clinical_result['eligible_findings']} eligible findings."
        )

    return {
        "case_number": team2_data.get("case_number"),
        "confidence_score": confidence_score,
        "score_status": score_status,
        "components": {
            "policy_compliance": {
                "score": policy_points,
                "max_score": 40,
            },
            "evidence_availability": {
                "score": evidence_points,
                "max_score": 35,
            },
            "clinical_finding_matches": {
                "score": clinical_points,
                "max_score": 25,
                "eligible_findings": clinical_result["eligible_findings"],
            },
        },
        "justification": justification,
        "flags": sorted(set(flags)),
    }

def calculate_admissibility_confidence(team2_data: dict) -> dict:
    """Combine all scoring components into a confidence score out of 100."""

    policy_points = score_policy_compliance(team2_data)
    evidence_points = score_evidence_availability(team2_data)
    clinical_result = score_clinical_finding_matches(team2_data)

    clinical_points = clinical_result["score"]
    flags = list(clinical_result["flags"])

    if clinical_points is None:
        # Clinical findings are unavailable: normalise the available 75 points.
        available_points = policy_points + evidence_points
        overall_score = round((available_points / 75) * 100, 2)
        calculation_method = "NORMALISED_WITHOUT_CLINICAL_COMPONENT"
        flags.append("CLINICAL_COMPONENT_UNAVAILABLE")
    else:
        overall_score = round(
            policy_points + evidence_points + clinical_points, 2
        )
        calculation_method = "ALL_COMPONENTS_INCLUDED"

    return {
        "admissibility_confidence_score": overall_score,
        "score_range": "0-100",
        "calculation_method": calculation_method,
        "component_scores": {
            "policy_compliance": {
                "score": policy_points,
                "maximum": 40,
            },
            "evidence_availability": {
                "score": evidence_points,
                "maximum": 35,
            },
            "clinical_finding_matches": {
                "score": clinical_points,
                "maximum": 25,
                "eligible_findings": clinical_result["eligible_findings"],
            },
        },
        "justification": {
            "policy_compliance_points": policy_points,
            "evidence_availability_points": evidence_points,
            "clinical_evidence_strength_points":
                clinical_result["evidence_strength_points"],
            "clinical_clause_match_points":
                clinical_result["clause_match_points"],
        },
        "flags": sorted(set(flags)),
    }
