import uuid

from policy_intelligence.attribute_extractor import (
    extract_clause_attributes,
    extract_clause_attributes_all,
)
from policy_intelligence.condition_extractor import (
    extract_conditions,
    extract_exceptions,
    extract_negations,
    extract_obligations,
)
from policy_intelligence.limit_extractor import extract_limits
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


def test_limit_extractor_preserves_explicit_amount_percentage_and_duration():
    limits = extract_limits(
        "A sub-limit of Rs 50,000 applies with a 20 percent co-payment "
        "after 36 months."
    )

    assert limits["amount"] == "Rs 50,000"
    assert limits["currency"] == "INR"
    assert limits["percentage"] == "20 percent"
    assert limits["duration"] == "36 months"


def test_condition_and_modality_extractors_do_not_infer_missing_values():
    text = (
        "The claim shall be submitted within 30 days if treatment was "
        "preauthorized. It may be payable unless excluded."
    )

    assert extract_conditions(text)
    assert extract_obligations(text)
    assert extract_exceptions(text)
    assert extract_negations(text)


def test_clause_attribute_extraction_contains_evidence_and_page_spans():
    result = _analyze(
        "The deductible of INR 10,000 shall apply after 24 months "
        "provided that the member submits the claim."
    )
    candidate = result.clause_candidates[0]
    extraction = extract_clause_attributes(
        candidate,
        document_id=result.document_id,
    )

    assert extraction.attributes.amount == "INR 10,000"
    assert extraction.attributes.currency == "INR"
    assert extraction.attributes.duration == "24 months"
    assert extraction.attributes.obligations
    assert extraction.attributes.conditions
    assert extraction.evidence
    assert all(
        span.page_number == 1
        for span in extraction.source_spans
    )


def test_reference_and_policy_term_extraction_is_explicit_only():
    result = _analyze(
        "As stated in Section 4.2, the Insured Person means "
        "the person named in the policy."
    )
    extraction = extract_clause_attributes_all(result)
    attributes = extraction.extractions[0].attributes

    assert "Section 4.2" in attributes.references
    assert "Insured Person" in attributes.policy_terms


def test_missing_attributes_remain_null_and_get_review_reason():
    result = _analyze(
        "The policy contains general administrative provisions."
    )
    candidate = result.clause_candidates[0]
    extraction = extract_clause_attributes(
        candidate,
        document_id=result.document_id,
    )

    assert extraction.attributes.amount is None
    assert extraction.attributes.currency is None
    assert extraction.attributes.percentage is None
    assert extraction.attributes.duration is None
    assert "NO_STRUCTURED_ATTRIBUTE_EVIDENCE" in (
        extraction.review_reasons
    )


def test_attribute_result_is_integrated_into_structure_pipeline():
    result = _analyze(
        "Coverage includes room rent of Rs 5000, subject to a 10 percent limit."
    )

    assert result.attributes is not None
    assert result.attributes.status == "COMPLETED"
    assert result.attributes.extractions
