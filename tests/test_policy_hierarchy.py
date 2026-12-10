import uuid

import pytest

from policy_intelligence.page_schema import (
    PDFExtractionResult,
    PageExtractionRecord,
    TextBlock,
)
from policy_intelligence.structure_pipeline import analyze_policy_structure


def _extraction(page_texts):
    return PDFExtractionResult(
        document_id=uuid.uuid4(),
        status="COMPLETED",
        pages=[
            PageExtractionRecord(
                page_number=page_number,
                text=text,
                status="SUCCESS" if text.strip() else "EMPTY",
            )
            for page_number, text in enumerate(page_texts, start=1)
        ],
    )


def _flatten(nodes):
    for node in nodes:
        yield node
        yield from _flatten(node.children)


def test_policy_hierarchy_detects_titles_sections_clauses_and_special_sections():
    extraction = _extraction(
        [
            "Elevate Health Policy Wording\n\n"
            "SECTION 1: BENEFITS\n\n"
            "1.1 Coverage\n\n"
            "1.1.1 Hospitalization expenses\n\n"
            "(a) Room rent limits apply.\n"
            "(i) Single occupancy is covered.\n\n"
            "1.2 Waiting Period\n\n"
            "2. Emergency services apply when required\n\n"
            "DEFINITIONS\n\n"
            "1. A covered person means the insured member.\n\n"
            "ANNEXURE A: EXCLUSIONS\n\n"
            "SCHEDULE I: BENEFIT LIMITS"
        ]
    )

    result = analyze_policy_structure(extraction)
    tree = result.section_tree
    nodes = list(_flatten(tree.roots))
    nodes_by_number = {node.numbering: node for node in nodes if node.numbering}

    assert tree.document_id == extraction.document_id
    assert tree.roots[0].node_type == "DOCUMENT_TITLE"
    assert tree.roots[0].heading == "Elevate Health Policy Wording"
    section = next(node for node in nodes if node.heading == "SECTION 1: BENEFITS")
    subsection = nodes_by_number["1.1"]
    clause = nodes_by_number["1.1.1"]
    lettered_subclause = nodes_by_number["(a)"]
    roman_subclause = nodes_by_number["(i)"]
    second_subsection = nodes_by_number["1.2"]
    top_level_clause = nodes_by_number["2."]

    assert subsection.node_type == "SUBSECTION"
    assert subsection.parent_id == section.node_id
    assert clause.node_type == "CLAUSE"
    assert clause.parent_id == subsection.node_id
    assert lettered_subclause.node_type == "SUBCLAUSE"
    assert lettered_subclause.parent_id == clause.node_id
    assert roman_subclause.node_type == "SUBCLAUSE"
    assert roman_subclause.parent_id == lettered_subclause.node_id
    assert second_subsection.parent_id == section.node_id
    assert top_level_clause.node_type == "CLAUSE"
    assert top_level_clause.parent_id == section.node_id
    assert any(node.node_type == "DEFINITION_SECTION" for node in nodes)
    assert any(node.node_type == "ANNEXURE" for node in nodes)
    assert any(node.node_type == "SCHEDULE" for node in nodes)
    assert len([node for node in nodes if node.numbering == "1.1"]) == 1

    for node in nodes:
        for span in node.source_spans:
            source_page = extraction.pages[span.page_number - 1]
            assert source_page.text[span.start_offset:span.end_offset] == (
                span.excerpt
            )


def test_document_title_detection_skips_leading_page_number():
    extraction = _extraction(
        ["1.\n\nPolicy Wording\n\nSECTION 1: GENERAL"]
    )

    result = analyze_policy_structure(extraction)

    assert result.section_tree.roots[0].node_type == "DOCUMENT_TITLE"
    assert result.section_tree.roots[0].heading == "Policy Wording"


def test_heading_split_across_pages_keeps_both_source_references():
    extraction = _extraction(
        [
            "POLICY WORDING\n\nSECTION 4: DEFINI-",
            "TIONS\n\n1. A term has a stated meaning.",
        ]
    )

    result = analyze_policy_structure(extraction)
    heading = next(
        section
        for section in result.section_detection.sections
        if section.heading == "SECTION 4: DEFINITIONS"
    )

    assert heading.page_start == 1
    assert [span.page_number for span in heading.heading_spans] == [1, 2]
    assert [span.excerpt for span in heading.heading_spans] == [
        "SECTION 4: DEFINI-",
        "TIONS",
    ]
    tree_heading = next(
        node
        for node in _flatten(result.section_tree.roots)
        if node.heading == "SECTION 4: DEFINITIONS"
    )
    assert [span.page_number for span in tree_heading.source_spans] == [1, 2]


def test_numbered_definition_heading_is_not_misclassified_as_a_clause():
    extraction = _extraction(
        [
            "POLICY WORDING\n\n"
            "SECTION 1: GENERAL\n\n"
            "2. Definitions and Interpretation\n\n"
            "1. A covered person means the insured member."
        ]
    )

    result = analyze_policy_structure(extraction)
    nodes = list(_flatten(result.section_tree.roots))
    definition = next(
        node for node in nodes if node.node_type == "DEFINITION_SECTION"
    )
    definition_clause = next(
        node
        for node in nodes
        if node.heading.startswith("1. A covered person")
    )

    assert definition.numbering == "2"
    assert definition_clause.node_type == "CLAUSE"
    assert definition_clause.parent_id == definition.node_id


def test_section_range_includes_page_with_content_before_next_heading():
    extraction = _extraction(
        [
            "SECTION 1: GENERAL\nOriginal section content.",
            "Continuation content.\nSECTION 2: BENEFITS\nBenefit text.",
        ]
    )

    result = analyze_policy_structure(extraction)
    section = next(
        candidate
        for candidate in result.section_detection.sections
        if candidate.heading == "SECTION 1: GENERAL"
    )

    assert section.page_start == 1
    assert section.page_end == 2


def test_separate_text_block_geometry_supports_heading_detection_without_blank_lines():
    extraction = PDFExtractionResult(
        document_id=uuid.uuid4(),
        status="COMPLETED",
        pages=[
            PageExtractionRecord(
                page_number=1,
                text=(
                    "Policy Contract\n"
                    "KEY BENEFITS\n"
                    "Coverage starts here."
                ),
                blocks=[
                    TextBlock(
                        block_number=0,
                        bbox=(72, 30, 240, 48),
                        text="Policy Contract",
                    ),
                    TextBlock(
                        block_number=1,
                        bbox=(72, 90, 220, 108),
                        text="KEY BENEFITS",
                    ),
                    TextBlock(
                        block_number=2,
                        bbox=(72, 140, 320, 158),
                        text="Coverage starts here.",
                    ),
                ],
                page_width=612,
                page_height=792,
                status="SUCCESS",
            )
        ],
    )

    result = analyze_policy_structure(extraction)

    assert any(
        section.heading == "KEY BENEFITS"
        for section in result.section_detection.sections
    )


def test_tree_builder_rejects_mismatched_document_ids():
    document = _extraction(["SECTION 1: BENEFITS"])
    result = analyze_policy_structure(document)

    other_document = result.normalized_document.model_copy(
        update={"document_id": uuid.uuid4()}
    )

    from policy_intelligence.hierarchy_builder import build_section_tree

    with pytest.raises(ValueError, match="IDs do not match"):
        build_section_tree(
            other_document,
            result.section_detection,
            result.clause_candidates,
        )
