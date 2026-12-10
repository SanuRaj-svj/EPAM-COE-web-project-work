import uuid

from policy_intelligence.clause_classifier import (
    classify_clause,
    classify_clauses,
)
from policy_intelligence.clause_taxonomy import CATEGORIES
from policy_intelligence.page_schema import (
    PDFExtractionResult,
    PageExtractionRecord,
)
from policy_intelligence.structure_pipeline import analyze_policy_structure


def _analyze(text: str):
    extraction = PDFExtractionResult(
        document_id=uuid.uuid4(),
        status="COMPLETED",
        pages=[
            PageExtractionRecord(
                page_number=1,
                text=text,
                status="SUCCESS",
            )
        ],
    )
    return analyze_policy_structure(extraction)


def test_taxonomy_contains_all_supported_categories():
    assert set(CATEGORIES) == {
        "COVERAGE",
        "EXCLUSION",
        "WAITING_PERIOD",
        "PRE_EXISTING_DISEASE",
        "SUB_LIMIT",
        "CO_PAYMENT",
        "DEDUCTIBLE",
        "ELIGIBILITY",
        "PREAUTHORIZATION",
        "DOCUMENT_REQUIREMENT",
        "CLAIM_PROCESS",
        "RENEWAL",
        "DEFINITION",
        "EXCEPTION",
        "OTHER",
        "NEEDS_REVIEW",
    }


def test_exclusion_clause_is_classified_with_source_evidence():
    result = _analyze(
        "EXCLUSIONS\n"
        "The policy does not cover cosmetic surgery."
    )
    candidate = result.clause_candidates[0]

    classification = classify_clause(
        candidate,
        section_heading="EXCLUSIONS",
    )

    assert classification.primary_category == "EXCLUSION"
    assert classification.confidence >= 0.50
    assert classification.classification_method == "CONTEXTUAL"
    assert classification.evidence_phrases
    assert classification.source_spans == candidate.source_spans


def test_waiting_period_and_pre_existing_clause_has_secondary_category():
    result = _analyze(
        "WAITING PERIOD\n"
        "A waiting period of 36 months applies to pre-existing disease."
    )
    candidate = result.clause_candidates[0]

    classification = classify_clauses(
        result,
        [candidate],
        section_candidates=result.section_detection.sections,
    ).classifications[0]

    assert classification.primary_category == "WAITING_PERIOD"
    assert "PRE_EXISTING_DISEASE" in classification.secondary_categories
    assert classification.document_id == str(result.document_id)


def test_claim_process_and_document_requirements_are_distinct():
    result = _analyze(
        "CLAIM PROCESS\n"
        "Submit the claim form and discharge summary within 30 days."
    )
    classification = classify_clauses(
        result,
        section_candidates=result.section_detection.sections,
    ).classifications[0]

    assert classification.primary_category in {
        "CLAIM_PROCESS",
        "DOCUMENT_REQUIREMENT",
    }
    assert classification.secondary_categories


def test_unrelated_text_is_routed_to_needs_review():
    result = _analyze("The weather is pleasant in April.")
    classification = classify_clauses(
        result,
        section_candidates=result.section_detection.sections,
    ).classifications[0]

    assert classification.primary_category == "NEEDS_REVIEW"
    assert classification.review_required is True
    assert "NO_CLASSIFICATION_PATTERN_MATCH" in classification.review_reasons


def test_sub_limit_co_payment_and_deductible_have_specific_labels():
    samples = {
        "The benefit is subject to a sub-limit of Rs 50000.": "SUB_LIMIT",
        "The insured shall bear a co-payment of 20 percent.": "CO_PAYMENT",
        "A deductible of Rs 10000 applies to each claim.": "DEDUCTIBLE",
        "Coverage is available for in-patient hospitalization.": "COVERAGE",
        "The term means the person named in the schedule.": "DEFINITION",
        "Renewal must be completed before the expiry date.": "RENEWAL",
    }

    for text, expected in samples.items():
        result = _analyze(text)
        classification = classify_clauses(
            result,
            section_candidates=result.section_detection.sections,
        ).classifications[0]
        assert classification.primary_category == expected
