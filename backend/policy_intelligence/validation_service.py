from __future__ import annotations

from .duplicate_detector import find_duplicate_candidate_ids
from .evidence_validator import validate_source_evidence
from .validation_schema import ClauseValidation, ValidationResult


def validate_policy_structure(document) -> ValidationResult:
    candidates = getattr(document, "clause_candidates", [])
    duplicates = find_duplicate_candidate_ids(candidates)
    classifications = getattr(document, "classifications", None)
    classification_by_id = {
        item.candidate_id: item
        for item in (
            classifications.classifications
            if classifications is not None
            else []
        )
    }
    relationships = getattr(document, "relationships", None)
    unresolved_source_ids = {
        item.source_clause_id
        for item in (
            relationships.relationships
            if relationships is not None
            else []
        )
        if not item.resolved
    }
    validations: list[ClauseValidation] = []
    issues: list[str] = []

    for candidate in candidates:
        evidence_valid, evidence_issues = validate_source_evidence(
            document,
            candidate,
        )
        page_numbers_valid = (
            candidate.page_start >= 1
            and candidate.page_end >= candidate.page_start
            and candidate.page_end <= len(document.normalized_document.pages)
        )
        classification = classification_by_id.get(candidate.candidate_id)
        extraction_confidence = (
            classification.confidence
            if classification is not None
            else 0.0
        )
        references_valid = candidate.candidate_id not in unresolved_source_ids
        duplicate = candidate.candidate_id in duplicates

        clause_issues = list(evidence_issues)
        if not page_numbers_valid:
            clause_issues.append("INVALID_SOURCE_PAGE_RANGE")
        if duplicate:
            clause_issues.append("DUPLICATE_CLAUSE")
        if not references_valid:
            clause_issues.append("UNRESOLVED_CLAUSE_REFERENCE")
        if candidate.review_required:
            clause_issues.extend(candidate.review_reasons)

        evidence_confidence = 1.0 if evidence_valid else 0.35
        if not page_numbers_valid:
            evidence_confidence = min(evidence_confidence, 0.50)
        if duplicate:
            evidence_confidence = min(evidence_confidence, 0.70)

        quality_score = (
            0.40 * evidence_confidence
            + 0.35 * extraction_confidence
            + 0.25 * (1.0 if page_numbers_valid else 0.0)
        )
        if duplicate:
            quality_score *= 0.85

        if (
            not evidence_valid
            or duplicate
            or not page_numbers_valid
            or not references_valid
            or classification is None
            or classification.review_required
            or candidate.review_required
        ):
            review_status = "NEEDS_REVIEW"
        else:
            review_status = "PENDING"

        validations.append(
            ClauseValidation(
                candidate_id=candidate.candidate_id,
                evidence_valid=evidence_valid,
                page_numbers_valid=page_numbers_valid,
                references_valid=references_valid,
                duplicate=duplicate,
                extraction_confidence=round(extraction_confidence, 3),
                evidence_confidence=round(evidence_confidence, 3),
                review_status=review_status,
                issues=sorted(set(clause_issues)),
                quality_score=round(min(1.0, quality_score), 3),
            )
        )

    if not candidates:
        issues.append("NO_CLAUSE_CANDIDATES")
    if any(item.review_status == "NEEDS_REVIEW" for item in validations):
        issues.append("HUMAN_REVIEW_REQUIRED")

    return ValidationResult(
        document_id=str(document.document_id),
        validations=validations,
        status="COMPLETED" if candidates else "PARTIAL",
        issues=issues,
    )
