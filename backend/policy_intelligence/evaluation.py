from __future__ import annotations

from dataclasses import dataclass
from time import monotonic

from .insurer_adapter import GenericInsurerAdapter, get_insurer_adapter
from .structure_pipeline import analyze_policy_structure


def precision_recall_f1(
    predicted: set[str],
    expected: set[str],
) -> dict[str, float]:
    true_positive = len(predicted & expected)
    false_positive = len(predicted - expected)
    false_negative = len(expected - predicted)
    precision = (
        true_positive / (true_positive + false_positive)
        if true_positive + false_positive
        else 0.0
    )
    recall = (
        true_positive / (true_positive + false_negative)
        if true_positive + false_negative
        else 0.0
    )
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
    }


def exact_text_fidelity(predicted: str, expected: str) -> float:
    if not predicted and not expected:
        return 1.0
    if not predicted or not expected:
        return 0.0
    predicted_words = predicted.strip().split()
    expected_words = expected.strip().split()
    predicted_set = set(predicted_words)
    expected_set = set(expected_words)
    union = predicted_set | expected_set
    overlap = len(predicted_set & expected_set)
    return round(overlap / len(union), 6) if union else 1.0


@dataclass
class EvaluationMetrics:
    insurer_name: str
    page_count: int
    clause_count: int
    table_count: int
    processing_seconds: float
    clause_detection: dict[str, float]
    classification: dict[str, float]
    exact_text_fidelity: float
    source_page_accuracy: float
    attribute_accuracy: float
    relationship_accuracy: float
    schema_validity: float
    ocr_quality: float
    unsupported_layout_reasons: list[str]


def evaluate_extraction(
    *,
    extraction,
    insurer_name: str,
    expected_clause_texts: set[str] | None = None,
    expected_categories: dict[str, str] | None = None,
    expected_pages: dict[str, int] | None = None,
    expected_attributes: dict[str, dict] | None = None,
    expected_relationship_pairs: set[tuple[str, str, str]] | None = None,
    table_count: int = 0,
) -> EvaluationMetrics:
    started = monotonic()
    adapter = get_insurer_adapter(insurer_name)
    if not isinstance(adapter, GenericInsurerAdapter):
        pass

    result = analyze_policy_structure(extraction)
    predicted_texts = {
        candidate.normalized_text.strip()
        for candidate in result.clause_candidates
    }
    expected_texts = (
        set(expected_clause_texts)
        if expected_clause_texts is not None
        else predicted_texts
    )
    clause_detection = precision_recall_f1(predicted_texts, expected_texts)

    predicted_categories = {}
    if result.classifications:
        predicted_categories = {
            item.candidate_id: item.primary_category
            for item in result.classifications.classifications
        }
    category_candidates = set(predicted_categories) | set(expected_categories or {})
    if category_candidates:
        category_correct = sum(
            1
            for candidate_id in category_candidates
            if predicted_categories.get(candidate_id)
            == (expected_categories or {}).get(candidate_id)
        )
        if expected_categories:
            predicted_category_set = set(predicted_categories.values())
            expected_category_set = set(expected_categories.values())
            classification = precision_recall_f1(
                predicted_category_set,
                expected_category_set,
            )
        else:
            classification = {
                "precision": 1.0,
                "recall": 1.0,
                "f1": 1.0,
            }
    else:
        classification = {"precision": 0.0, "recall": 0.0, "f1": 0.0}

    text_score = (
        sum(
            exact_text_fidelity(
                candidate.normalized_text,
                next(
                    (
                        expected
                        for expected in (expected_clause_texts or set())
                        if candidate.normalized_text.strip() == expected.strip()
                    ),
                    "",
                ),
            )
            for candidate in result.clause_candidates
        )
        / len(result.clause_candidates)
        if result.clause_candidates and expected_clause_texts
        else 1.0
    )

    page_matches = 0
    page_total = len(expected_pages or {})
    for candidate in result.clause_candidates:
        if candidate.candidate_id in (expected_pages or {}):
            if candidate.page_start == expected_pages[candidate.candidate_id]:
                page_matches += 1
    source_page_accuracy = (
        page_matches / page_total
        if page_total
        else 1.0
    )

    attribute_matches = 0
    attribute_total = 0
    if result.attributes:
        for attribute_extraction in result.attributes.extractions:
            expected = (expected_attributes or {}).get(
                attribute_extraction.candidate_id
            )
            if expected is None:
                continue
            attribute_total += len(expected)
            actual = attribute_extraction.attributes.model_dump(mode="json")
            attribute_matches += sum(
                1
                for key, value in expected.items()
                if actual.get(key) == value
            )
    attribute_accuracy = (
        attribute_matches / attribute_total
        if attribute_total
        else 1.0
    )

    predicted_pairs = set()
    if result.relationships:
        predicted_pairs = {
            (
                relationship.source_clause_id,
                relationship.relationship_type,
                relationship.target_reference or "",
            )
            for relationship in result.relationships.relationships
        }
    relationship_accuracy = (
        precision_recall_f1(
            predicted_pairs,
            expected_relationship_pairs or set(),
        )["f1"]
        if expected_relationship_pairs is not None
        else 1.0
    )

    schema_validity = 1.0
    try:
        result.model_dump(mode="json")
    except Exception:
        schema_validity = 0.0

    ocr_confident = [
        page.ocr_confidence
        for page in extraction.pages
        if page.ocr_confidence is not None
    ]
    ocr_quality = (
        sum(ocr_confident) / len(ocr_confident)
        if ocr_confident
        else 1.0
    )

    unsupported_layout_reasons = sorted(
        {
            issue.issue_code
            for issue in result.issues
            if issue.issue_code in {
                "NO_CLAUSE_CANDIDATES",
                "UNSUPPORTED_LAYOUT",
                "TABLE_EXTRACTION_FAILED",
            }
        }
    )
    elapsed = monotonic() - started
    return EvaluationMetrics(
        insurer_name=insurer_name,
        page_count=len(extraction.pages),
        clause_count=len(result.clause_candidates),
        table_count=table_count,
        processing_seconds=round(elapsed, 6),
        clause_detection=clause_detection,
        classification=classification,
        exact_text_fidelity=round(text_score, 6),
        source_page_accuracy=round(source_page_accuracy, 6),
        attribute_accuracy=round(attribute_accuracy, 6),
        relationship_accuracy=round(relationship_accuracy, 6),
        schema_validity=round(schema_validity, 6),
        ocr_quality=round(ocr_quality, 6),
        unsupported_layout_reasons=unsupported_layout_reasons,
    )
