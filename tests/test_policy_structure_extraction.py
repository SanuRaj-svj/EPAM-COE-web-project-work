import uuid
from pathlib import Path

import pytest

from policy_intelligence.page_schema import (
    PDFExtractionResult,
    PageExtractionRecord,
)
from policy_intelligence.pdf_extractor import extract_pdf_pages
from policy_intelligence.structure_pipeline import analyze_policy_structure
from policy_intelligence.text_normalizer import (
    normalize_extraction,
    source_offsets_for_normalized_span,
)


POLICY_PDF = (
    Path(__file__).resolve().parents[1]
    / "sample_data"
    / "source_documents"
    / "elevate-policy-wordings.pdf"
)


def _extraction(pages):
    document_id = uuid.uuid4()
    return PDFExtractionResult(
        document_id=document_id,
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


def test_normalization_maps_whitespace_changes_to_exact_source_offsets():
    source = "  A\t  B\r\nC\u00a0D"
    extraction = _extraction([source])

    normalized = normalize_extraction(extraction).pages[0]

    assert normalized.normalized_text == " A B\nC D"
    start = normalized.normalized_text.index("B")
    source_start, source_end = source_offsets_for_normalized_span(
        normalized,
        start,
        start + 1,
    )
    assert source[source_start:source_end] == "B"

    collapsed_space = normalized.normalized_text.index(
        " ",
        normalized.normalized_text.index("A"),
    )
    source_start, source_end = source_offsets_for_normalized_span(
        normalized,
        collapsed_space,
        collapsed_space + 1,
    )
    assert source[source_start:source_end] == "\t  "


def test_successful_ocr_is_selected_without_overwriting_native_text():
    extraction = _extraction(["Sparse native text"])
    extraction.pages[0] = extraction.pages[0].model_copy(
        update={
            "status": "LOW_TEXT",
            "ocr_text": "Recognized policy wording.",
            "ocr_status": "SUCCESS",
        }
    )

    normalized = normalize_extraction(extraction).pages[0]

    assert normalized.source_kind == "OCR"
    assert normalized.source_text == "Recognized policy wording."
    assert extraction.pages[0].text == "Sparse native text"


def test_structure_candidates_keep_sections_and_numbered_clause_evidence():
    extraction = _extraction(
        [
            "POLICY TERMS\n\n"
            "1. GENERAL INFORMATION\n\n"
            "The policy wording starts here and continues\n"
            "on a second extracted line.\n\n"
            "1.1 Pre-existing condition restriction\n\n"
            "Conditions are described in the source text.\n\n"
            "SECTION 2: BENEFITS\n"
            "2.1 Coverage begins here."
        ]
    )

    result = analyze_policy_structure(extraction)

    assert result.document_id == extraction.document_id
    assert result.section_detection.sections
    assert result.section_detection.sections[0].heading == "POLICY TERMS"
    assert any(
        "NUMBERED_HEADING_MAY_BE_CLAUSE" in section.review_reasons
        for section in result.section_detection.sections
    )
    assert all(
        extraction.pages[span.page_number - 1].text[
            span.start_offset:span.end_offset
        ] == span.excerpt
        for section in result.section_detection.sections
        for span in section.heading_spans
    )
    assert result.clause_candidates
    assert all(candidate.review_required for candidate in result.clause_candidates)
    assert any(candidate.clause_number == "1." for candidate in result.clause_candidates)
    assert any(candidate.clause_number == "1.1" for candidate in result.clause_candidates)
    assert all(
        extraction.pages[span.page_number - 1].text[span.start_offset:span.end_offset]
        == span.excerpt
        for candidate in result.clause_candidates
        for span in candidate.source_spans
    )


def test_clause_continuation_across_pages_retains_both_page_spans():
    extraction = _extraction(
        [
            "POLICY TERMS\n2. A clause begins on this page and",
            "continues on the next page.",
        ]
    )

    result = analyze_policy_structure(extraction)
    clause = next(
        candidate
        for candidate in result.clause_candidates
        if candidate.clause_number == "2."
    )

    assert clause.page_start == 1
    assert clause.page_end == 2
    assert [span.page_number for span in clause.source_spans] == [1, 2]
    assert "POSSIBLE_CROSS_PAGE_CONTINUATION" in clause.review_reasons


def test_numbered_section_hierarchy_is_candidate_only_and_reviewable():
    extraction = _extraction(
        ["SECTION 1: GENERAL\n\n1.1. Detail\n\n1.2. Another detail"]
    )

    result = analyze_policy_structure(extraction)
    sections = result.section_detection.sections

    assert len(sections) == 3
    assert sections[1].parent_section_id == sections[0].section_id
    assert sections[2].parent_section_id == sections[0].section_id
    assert all(section.review_reasons for section in sections[1:])


def test_actual_policy_structure_has_source_mapped_candidates():
    extraction = extract_pdf_pages(uuid.uuid4(), POLICY_PDF.read_bytes())
    pages = extraction.pages

    result = analyze_policy_structure(extraction)

    assert len(result.normalized_document.pages) == len(pages)
    assert result.clause_candidates
    assert all(
        span.excerpt
        == pages[span.page_number - 1].text[span.start_offset:span.end_offset]
        for candidate in result.clause_candidates
        for span in candidate.source_spans
    )
    assert result.section_tree.roots
    pending = list(result.section_tree.roots)
    while pending:
        node = pending.pop()
        assert node.source_spans
        assert all(
            result.normalized_document.pages[span.page_number - 1].raw_text[
                span.start_offset:span.end_offset
            ]
            == span.excerpt
            for span in node.source_spans
        )
        pending.extend(node.children)


def test_noncontiguous_page_records_are_rejected():
    extraction = _extraction(["Page one", "Page two"])
    extraction.pages.reverse()

    with pytest.raises(ValueError, match="ordered and contiguous"):
        normalize_extraction(extraction)
