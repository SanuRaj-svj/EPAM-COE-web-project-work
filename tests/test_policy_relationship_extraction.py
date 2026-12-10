import uuid

from policy_intelligence.page_schema import (
    PDFExtractionResult,
    PageExtractionRecord,
)
from policy_intelligence.reference_resolver import (
    extract_explicit_references,
    resolve_reference,
)
from policy_intelligence.relationship_extractor import (
    extract_clause_relationships,
)
from policy_intelligence.structure_pipeline import analyze_policy_structure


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


def test_explicit_reference_is_extracted():
    references = extract_explicit_references(
        "The benefit is subject to Clause 2.1 and Section 4."
    )

    assert "Clause 2.1" in references
    assert "Section 4" in references


def test_reference_resolves_to_matching_clause_number():
    result = _analyze(
        "1. Room rent coverage applies.\n"
        "2.1 This benefit is subject to Clause 1."
    )
    candidates = result.clause_candidates
    target = resolve_reference("Clause 1", candidates)

    assert target is not None
    assert target == next(
        candidate.candidate_id
        for candidate in candidates
        if candidate.clause_number == "1"
        or candidate.clause_number == "1."
    )


def test_relationship_pipeline_marks_unresolved_reference():
    result = _analyze(
        "This benefit is subject to Clause 99.1."
    )
    relationships = extract_clause_relationships(result)

    assert relationships.relationships
    reference = relationships.relationships[0]
    assert reference.relationship_type == "REFERS_TO"
    assert reference.resolved is False
    assert reference.review_required is True
    assert "UNRESOLVED_CLAUSE_REFERENCE" in reference.review_reasons
    assert relationships.unresolved_references == ["Clause 99.1"]


def test_definition_exception_and_condition_relationships_are_separate():
    result = _analyze(
        "Insured Person means the person named in the schedule.\n"
        "Coverage applies when the claim is preauthorized, "
        "except where the emergency exemption applies."
    )
    relationships = extract_clause_relationships(result)
    types = {item.relationship_type for item in relationships.relationships}

    assert "DEFINES" in types
    assert "CONDITION_OF" in types
    assert "EXCEPTION_TO" in types
    assert all(
        item.source_clause_id
        and item.source_spans
        for item in relationships.relationships
    )


def test_supersedes_is_not_resolved_without_an_explicit_target():
    result = _analyze(
        "This clause supersedes the previous benefit wording."
    )
    relationships = extract_clause_relationships(result)
    supersedes = next(
        item
        for item in relationships.relationships
        if item.relationship_type == "SUPERSEDES"
    )

    assert supersedes.resolved is False
    assert supersedes.review_required is True


def test_structure_pipeline_integrates_relationship_result():
    result = _analyze(
        "Section 4 defines a waiting period of 30 days."
    )

    assert result.relationships is not None
    assert result.relationships.document_id == str(result.document_id)
