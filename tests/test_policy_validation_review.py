import uuid

from policy_intelligence.duplicate_detector import (
    clause_fingerprint,
    find_duplicate_candidate_ids,
)
from policy_intelligence.review_service import ReviewAction, ReviewService
from policy_intelligence.page_schema import (
    PDFExtractionResult,
    PageExtractionRecord,
)
from policy_intelligence.structure_pipeline import analyze_policy_structure
from policy_intelligence.validation_service import validate_policy_structure


def _analyze(page_text: str):
    extraction = PDFExtractionResult(
        document_id=uuid.uuid4(),
        status="COMPLETED",
        pages=[
            PageExtractionRecord(
                page_number=1,
                text=page_text,
                status="SUCCESS",
            )
        ],
    )
    return analyze_policy_structure(extraction)


def test_duplicate_detector_flags_same_clause():
    result = _analyze(
        "2. The waiting period is 30 days.\n"
        "2. The waiting period is 30 days."
    )
    duplicates = find_duplicate_candidate_ids(result.clause_candidates)

    assert duplicates
    assert all(
        candidate.candidate_id in duplicates
        for candidate in result.clause_candidates
    )
    assert clause_fingerprint("  Same text ") == clause_fingerprint(
        "same text"
    )


def test_validation_separates_extraction_and_evidence_confidence():
    result = _analyze(
        "A waiting period of 30 days applies to hospitalization."
    )
    validation = validate_policy_structure(result)

    assert validation.validations
    item = validation.validations[0]
    assert 0.0 <= item.extraction_confidence <= 1.0
    assert 0.0 <= item.evidence_confidence <= 1.0
    assert 0.0 <= item.quality_score <= 1.0
    assert item.page_numbers_valid is True


def test_review_service_records_every_status_change():
    service = ReviewService()
    service.apply(
        ReviewAction(
            candidate_id="CLAUSE-00001",
            reviewer="Reviewer A",
            status="NEEDS_REVIEW",
            reason="Unclear OCR",
        )
    )
    audit = service.apply(
        ReviewAction(
            candidate_id="CLAUSE-00001",
            reviewer="Reviewer A",
            status="APPROVED",
            reason="Evidence verified",
        )
    )

    assert service.statuses["CLAUSE-00001"] == "APPROVED"
    assert audit.previous_status == "NEEDS_REVIEW"
    assert audit.new_status == "APPROVED"
    assert len(service.audit_records) == 2


def test_invalid_review_status_is_rejected():
    service = ReviewService()

    try:
        service.apply(
            ReviewAction(
                candidate_id="CLAUSE-00001",
                reviewer="Reviewer A",
                status="UNKNOWN",
            )
        )
    except ValueError:
        return
    raise AssertionError("Invalid review status was accepted")


def test_structure_pipeline_integrates_validation():
    result = _analyze(
        "The policy does not cover cosmetic surgery."
    )

    assert result.validation is not None
    assert result.validation.document_id == str(result.document_id)
    assert result.validation.validations
