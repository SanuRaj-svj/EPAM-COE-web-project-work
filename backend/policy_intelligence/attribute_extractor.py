from __future__ import annotations

import re

from .attribute_schema import (
    AttributeEvidence,
    AttributeExtractionResult,
    ClauseAttributeExtraction,
    StructuredClauseAttributes,
)
from .condition_extractor import (
    extract_conditions,
    extract_exceptions,
    extract_negations,
    extract_obligations,
    extract_permissions,
    extract_policy_terms,
    extract_references,
)
from .limit_extractor import extract_limits


def _source_evidence(
    candidate,
    field_name: str,
    excerpt: str,
) -> AttributeEvidence:
    spans = candidate.source_spans
    for span in spans:
        if excerpt.lower() in span.excerpt.lower():
            return AttributeEvidence(
                field_name=field_name,
                excerpt=excerpt,
                source_spans=[span],
            )
    return AttributeEvidence(
        field_name=field_name,
        excerpt=excerpt,
        source_spans=spans,
    )


def extract_clause_attributes(
    candidate,
    *,
    document_id,
) -> ClauseAttributeExtraction:
    text = candidate.normalized_text
    limits = extract_limits(text)

    conditions = extract_conditions(text)
    exceptions = extract_exceptions(text)
    obligations = extract_obligations(text)
    permissions = extract_permissions(text)
    negations = extract_negations(text)
    policy_terms = extract_policy_terms(text)
    references = extract_references(text)

    attributes = StructuredClauseAttributes(
        amount=limits["amount"],
        currency=limits["currency"],
        percentage=limits["percentage"],
        duration=limits["duration"],
        conditions=conditions,
        exceptions=exceptions,
        obligations=obligations,
        permissions=permissions,
        negations=negations,
        policy_terms=policy_terms,
        references=references,
    )

    evidence: list[AttributeEvidence] = []
    for field_name, value in (
        ("amount", limits["amount"]),
        ("currency", limits["currency"]),
        ("percentage", limits["percentage"]),
        ("duration", limits["duration"]),
    ):
        if value:
            evidence.append(
                _source_evidence(candidate, field_name, value)
            )

    for field_name, values in (
        ("conditions", conditions),
        ("exceptions", exceptions),
        ("obligations", obligations),
        ("permissions", permissions),
        ("negations", negations),
        ("policy_terms", policy_terms),
        ("references", references),
    ):
        for value in values:
            evidence.append(
                _source_evidence(candidate, field_name, value)
            )

    review_reasons = list(candidate.review_reasons)
    if candidate.review_required:
        review_reasons.append("SOURCE_SEGMENT_REQUIRES_REVIEW")
    if not evidence and not any(
        (
            limits["amount"],
            limits["currency"],
            limits["percentage"],
            limits["duration"],
        )
    ):
        review_reasons.append("NO_STRUCTURED_ATTRIBUTE_EVIDENCE")

    return ClauseAttributeExtraction(
        candidate_id=candidate.candidate_id,
        document_id=str(document_id),
        clause_number=candidate.clause_number,
        attributes=attributes,
        evidence=evidence,
        source_spans=candidate.source_spans,
        review_required=bool(review_reasons),
        review_reasons=sorted(set(review_reasons)),
    )


def extract_clause_attributes_all(
    document,
    clause_candidates=None,
) -> AttributeExtractionResult:
    candidates = clause_candidates
    if candidates is None:
        candidates = getattr(document, "clause_candidates", [])

    extractions = [
        extract_clause_attributes(candidate, document_id=document.document_id)
        for candidate in candidates
    ]
    issues = []
    if not extractions:
        issues.append("NO_CLAUSE_CANDIDATES")

    return AttributeExtractionResult(
        document_id=str(document.document_id),
        extractions=extractions,
        status="COMPLETED" if extractions else "PARTIAL",
        issues=issues,
    )
