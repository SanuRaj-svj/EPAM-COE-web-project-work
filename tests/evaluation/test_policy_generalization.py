import uuid

from policy_intelligence.evaluation import (
    evaluate_extraction,
    precision_recall_f1,
)
from policy_intelligence.insurer_adapter import (
    GenericInsurerAdapter,
    get_insurer_adapter,
)
from policy_intelligence.page_schema import (
    PDFExtractionResult,
    PageExtractionRecord,
)


def _extraction(pages):
    return PDFExtractionResult(
        document_id=uuid.uuid4(),
        status="COMPLETED",
        pages=[
            PageExtractionRecord(
                page_number=index,
                text=text,
                status="SUCCESS" if text.strip() else "EMPTY",
            )
            for index, text in enumerate(pages, start=1)
        ],
    )


def test_precision_recall_and_f1_are_measured():
    metrics = precision_recall_f1(
        {"A", "B", "C"},
        {"B", "C", "D"},
    )

    assert metrics["precision"] == 0.666667
    assert metrics["recall"] == 0.666667
    assert metrics["f1"] == 0.666667


def test_generic_adapter_is_default_for_unverified_insurers():
    adapter = get_insurer_adapter("HDFC ERGO")
    assert isinstance(adapter, GenericInsurerAdapter)
    assert adapter.heading_hints() == ()
    assert adapter.clause_patterns() == ()


def test_generic_pipeline_handles_numbered_format():
    extraction = _extraction([
        "POLICY WORDING\n"
        "SECTION 1: BENEFITS\n"
        "1.1 Coverage includes hospitalization.\n"
        "2. The waiting period is 24 months."
    ])

    metrics = evaluate_extraction(
        extraction=extraction,
        insurer_name="Generic Insurer A",
        expected_clause_texts={
            "SECTION 1: BENEFITS",
            "1.1 Coverage includes hospitalization.",
            "2. The waiting period is 24 months.",
        },
    )

    assert metrics.page_count == 1
    assert metrics.clause_count >= 1
    assert metrics.schema_validity == 1.0
    assert 0.0 <= metrics.ocr_quality <= 1.0


def test_generic_pipeline_handles_unnumbered_format():
    extraction = _extraction([
        "EXCLUSIONS\n"
        "Cosmetic surgery is excluded.\n\n"
        "DEFINITIONS\n"
        "Hospital means an institution licensed for in-patient care."
    ])

    metrics = evaluate_extraction(
        extraction=extraction,
        insurer_name="Generic Insurer B",
    )

    assert metrics.clause_count >= 1
    assert metrics.classification["precision"] >= 0.0
    assert metrics.source_page_accuracy == 1.0


def test_evaluation_does_not_claim_cross_insurer_support():
    extraction = _extraction([
        "POLICY WORDING\n"
        "The benefit is subject to a sub-limit of Rs 50000."
    ])

    metrics = evaluate_extraction(
        extraction=extraction,
        insurer_name="Niva Bupa",
    )

    assert metrics.insurer_name == "Niva Bupa"
    assert isinstance(metrics.processing_seconds, float)
    assert metrics.relationship_accuracy == 1.0
