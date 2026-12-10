import uuid

import pymupdf

from policy_intelligence.page_schema import (
    PDFExtractionResult,
    PageExtractionRecord,
    TextBlock,
)
from policy_intelligence.pdf_extractor import extract_pdf_pages
from policy_intelligence.text_normalizer import (
    normalize_extraction,
    source_offsets_for_normalized_span,
    source_text_span,
)


def _extraction(texts):
    return PDFExtractionResult(
        document_id=uuid.uuid4(),
        status="COMPLETED",
        pages=[
            PageExtractionRecord(
                page_number=page_number,
                text=text,
                status="SUCCESS" if text.strip() else "EMPTY",
            )
            for page_number, text in enumerate(texts, start=1)
        ],
    )


def _pdf_extraction(*, header_pages, page_count=4):
    pdf = pymupdf.open()
    for page_index in range(page_count):
        page = pdf.new_page(width=612, height=792)
        if page_index in header_pages:
            page.insert_text((72, 40), "Shared Policy Header")
        page.insert_text(
            (72, 250),
            f"Benefit {page_index + 1}: not excluded at 100%.",
        )
        page.insert_text((72, 760), "Shared Policy Footer")
    pdf_bytes = pdf.tobytes()
    pdf.close()
    return extract_pdf_pages(
        uuid.uuid4(),
        pdf_bytes,
        low_text_threshold=1,
    )


def test_wrapped_lines_preserve_wording_structure_and_source_spans():
    raw_text = (
        "SECTION 1: GENERAL\n"
        "1.1 Pre-existing condition restriction\n"
        "Conditions are not covered unless stated.\n\n"
        "1. The benefits are not\n"
        "excluded when the limit is 100%.\n"
        "2. Co-\n"
        "payment applies.\n"
        "3. pre-\n"
        "existing conditions remain subject to review."
    )

    page = normalize_extraction(_extraction([raw_text])).pages[0]

    assert page.raw_text == raw_text
    assert page.normalized_text == (
        "SECTION 1: GENERAL\n"
        "1.1 Pre-existing condition restriction\n"
        "Conditions are not covered unless stated.\n\n"
        "1. The benefits are not excluded when the limit is 100%.\n"
        "2. Co-payment applies.\n"
        "3. pre-existing conditions remain subject to review."
    )

    phrase = "1. The benefits are not excluded when the limit is 100%."
    normalized_start = page.normalized_text.index(phrase)
    source_start, source_end = source_offsets_for_normalized_span(
        page,
        normalized_start,
        normalized_start + len(phrase),
    )
    assert page.raw_text[source_start:source_end] == (
        "1. The benefits are not\n"
        "excluded when the limit is 100%."
    )


def test_confident_repeated_headers_and_footers_are_removed_only_from_normalized_text():
    extraction = _pdf_extraction(header_pages={0, 1, 2, 3})

    normalized = normalize_extraction(extraction)

    assert {element.region for element in normalized.repeated_page_elements} == {
        "HEADER",
        "FOOTER",
    }
    assert all(
        element.removed_from_pages == [1, 2, 3, 4]
        for element in normalized.repeated_page_elements
    )
    for page in normalized.pages:
        assert "Shared Policy Header" in page.raw_text
        assert "Shared Policy Footer" in page.raw_text
        assert "Shared Policy Header" not in page.normalized_text
        assert "Shared Policy Footer" not in page.normalized_text
        assert page.end_offset == len(page.raw_text)
        for block in page.blocks:
            if block.start_offset is not None:
                assert page.raw_text[block.start_offset:block.end_offset] == (
                    block.raw_text
                )

        body_start = page.normalized_text.index("Benefit")
        body_span = source_text_span(page, body_start, body_start + 7)
        assert page.raw_text[body_span.start_offset:body_span.end_offset] == (
            body_span.excerpt
        )
        assert body_span.excerpt.startswith("Benefit")


def test_repeated_element_below_page_coverage_threshold_is_retained():
    extraction = _pdf_extraction(header_pages={0, 1, 2})

    normalized = normalize_extraction(extraction)

    header = next(
        element
        for element in normalized.repeated_page_elements
        if element.region == "HEADER"
    )
    assert header.confidence == 0.75
    assert header.removed_from_pages == []
    assert all(
        "Shared Policy Header" in page.normalized_text
        for page in normalized.pages[:3]
    )


def test_repeated_element_on_fewer_than_three_pages_is_retained():
    extraction = _pdf_extraction(header_pages={0, 1}, page_count=2)

    normalized = normalize_extraction(extraction)

    header = next(
        element
        for element in normalized.repeated_page_elements
        if element.region == "HEADER"
    )
    assert header.confidence == 1.0
    assert header.removed_from_pages == []
    assert all(
        "Shared Policy Header" in page.normalized_text
        for page in normalized.pages
    )


def test_repeated_native_elements_are_not_removed_from_selected_ocr_text():
    extraction = _pdf_extraction(header_pages={0, 1, 2, 3})
    extraction.pages[3] = extraction.pages[3].model_copy(
        update={
            "status": "LOW_TEXT",
            "ocr_text": (
                "Shared Policy Header\n"
                "OCR benefit text\n"
                "Shared Policy Footer"
            ),
            "ocr_status": "SUCCESS",
        }
    )

    normalized = normalize_extraction(extraction)

    header = next(
        element
        for element in normalized.repeated_page_elements
        if element.region == "HEADER"
    )
    assert header.removed_from_pages == [1, 2, 3]
    ocr_page = normalized.pages[3]
    assert ocr_page.source_kind == "OCR"
    assert "Shared Policy Header" in ocr_page.normalized_text
    assert "Shared Policy Footer" in ocr_page.normalized_text


def test_block_without_a_traceable_page_offset_is_flagged_not_guessed():
    extraction = _extraction(["Page text"])
    extraction.pages[0] = extraction.pages[0].model_copy(
        update={
            "blocks": [
                TextBlock(
                    block_number=0,
                    bbox=(10, 10, 100, 20),
                    text="Text absent from the source page",
                )
            ]
        }
    )

    normalized = normalize_extraction(extraction)
    block = normalized.pages[0].blocks[0]

    assert block.start_offset is None
    assert block.end_offset is None
    assert "TEXT_BLOCK_OFFSETS_UNRESOLVED" in block.review_reasons
    assert any(
        issue.issue_code == "TEXT_BLOCK_OFFSETS_UNRESOLVED"
        for issue in normalized.issues
    )
