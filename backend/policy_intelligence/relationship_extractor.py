from __future__ import annotations

import re

from .relationship_schema import (
    ClauseRelationship,
    RelationshipExtractionResult,
)
from .reference_resolver import (
    extract_explicit_references,
    resolve_reference,
)


def _evidence_span(candidate, excerpt: str):
    for span in candidate.source_spans:
        if excerpt.lower() in span.excerpt.lower():
            return span
    return candidate.source_spans[0]


def extract_clause_relationships(
    document,
    clause_candidates=None,
) -> RelationshipExtractionResult:
    candidates = clause_candidates
    if candidates is None:
        candidates = getattr(document, "clause_candidates", [])

    relationships: list[ClauseRelationship] = []
    unresolved: list[str] = []

    for candidate in candidates:
        text = candidate.normalized_text
        references = extract_explicit_references(text)

        for reference in references:
            target_id = resolve_reference(reference, candidates)
            excerpt = reference
            relationship = ClauseRelationship(
                relationship_id=(
                    f"REL-{len(relationships) + 1:05d}"
                ),
                document_id=str(document.document_id),
                source_clause_id=candidate.candidate_id,
                target_clause_id=target_id,
                target_reference=reference,
                relationship_type="REFERS_TO",
                evidence_excerpt=excerpt,
                source_spans=[_evidence_span(candidate, excerpt)],
                resolved=target_id is not None,
                confidence=0.85 if target_id else 0.55,
                review_required=target_id is None,
                review_reasons=[]
                if target_id
                else ["UNRESOLVED_CLAUSE_REFERENCE"],
            )
            relationships.append(relationship)
            if target_id is None:
                unresolved.append(reference)

        definition_match = re.search(
            r"\b([A-Z][A-Za-z0-9 /_-]{2,60})"
            r"\s+(?:means|shall mean|is defined as|refers to)\b",
            text,
        )
        if definition_match:
            term = re.sub(r"\s+", " ", definition_match.group(1)).strip()
            relationships.append(
                ClauseRelationship(
                    relationship_id=f"REL-{len(relationships) + 1:05d}",
                    document_id=str(document.document_id),
                    source_clause_id=candidate.candidate_id,
                    target_clause_id=None,
                    target_reference=term,
                    relationship_type="DEFINES",
                    evidence_excerpt=term,
                    source_spans=[_evidence_span(candidate, term)],
                    resolved=False,
                    confidence=0.80,
                    review_required=True,
                    review_reasons=["DEFINITION_TERM_REQUIRES_USE_SITE_LINKING"],
                )
            )

        exception_match = re.search(
            r"\b(?:except|unless|notwithstanding|provided that|however)\b",
            text,
            re.I,
        )
        if exception_match:
            relationships.append(
                ClauseRelationship(
                    relationship_id=f"REL-{len(relationships) + 1:05d}",
                    document_id=str(document.document_id),
                    source_clause_id=candidate.candidate_id,
                    target_clause_id=None,
                    target_reference=None,
                    relationship_type="EXCEPTION_TO",
                    evidence_excerpt=exception_match.group(0),
                    source_spans=[_evidence_span(
                        candidate,
                        exception_match.group(0),
                    )],
                    resolved=False,
                    confidence=0.65,
                    review_required=True,
                    review_reasons=["EXCEPTION_TARGET_NOT_EXPLICITLY_RESOLVED"],
                )
            )

        condition_match = re.search(
            r"\b(?:if|when|where|subject to|provided that)\b",
            text,
            re.I,
        )
        if condition_match:
            relationships.append(
                ClauseRelationship(
                    relationship_id=f"REL-{len(relationships) + 1:05d}",
                    document_id=str(document.document_id),
                    source_clause_id=candidate.candidate_id,
                    target_clause_id=None,
                    target_reference=None,
                    relationship_type="CONDITION_OF",
                    evidence_excerpt=condition_match.group(0),
                    source_spans=[_evidence_span(
                        candidate,
                        condition_match.group(0),
                    )],
                    resolved=False,
                    confidence=0.70,
                    review_required=True,
                    review_reasons=["CONDITION_TARGET_REQUIRES_CONTEXT"],
                )
            )

        if re.search(
            r"\b(?:supersedes|replaces|instead of)\b",
            text,
            re.I,
        ):
            supersedes_match = re.search(
                r"\b(?:supersedes|replaces|instead of)\b[^.;]*",
                text,
                re.I,
            )
            relationships.append(
                ClauseRelationship(
                    relationship_id=f"REL-{len(relationships) + 1:05d}",
                    document_id=str(document.document_id),
                    source_clause_id=candidate.candidate_id,
                    target_clause_id=None,
                    target_reference=None,
                    relationship_type="SUPERSEDES",
                    evidence_excerpt=supersedes_match.group(0).strip(),
                    source_spans=[_evidence_span(
                        candidate,
                        supersedes_match.group(0),
                    )],
                    resolved=False,
                    confidence=0.75,
                    review_required=True,
                    review_reasons=["SUPERSEDES_TARGET_NOT_EXPLICITLY_RESOLVED"],
                )
            )

    unresolved = list(dict.fromkeys(unresolved))
    issues = []
    if not candidates:
        issues.append("NO_CLAUSE_CANDIDATES")
    if unresolved:
        issues.append("UNRESOLVED_CLAUSE_REFERENCES")

    return RelationshipExtractionResult(
        document_id=str(document.document_id),
        relationships=relationships,
        unresolved_references=unresolved,
        status="COMPLETED" if candidates else "PARTIAL",
        issues=issues,
    )
