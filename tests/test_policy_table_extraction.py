import io
import hashlib
from pathlib import Path
import uuid

import pymupdf
import pytest

from policy_intelligence.extraction_service import extract_registered_document
from policy_intelligence.models import PolicyDocument
from policy_intelligence.layout_analyzer import (
    LayoutAnalysisError,
    analyze_document_layout,
)
from policy_intelligence.pdf_extractor import extract_pdf_pages
from policy_intelligence.table_extractor import extract_policy_tables


POLICY_PDF = (
    Path(__file__).resolve().parents[1]
    / "sample_data"
    / "source_documents"
    / "elevate-policy-wordings.pdf"
)


def _policy_pdf_bytes():
    return POLICY_PDF.read_bytes()


def _draw_table_pdf():
    document = pymupdf.open()
    for top, bottom in ((620, 760), (60, 200)):
        page = document.new_page()
        left, middle, right = 72, 300, 520
        row_middle = (top + bottom) / 2
        for x in (left, middle, right):
            page.draw_line((x, top), (x, bottom))
        for y in (top, row_middle, bottom):
            page.draw_line((left, y), (right, y))
        page.insert_text((90, top + 25), "Header A")
        page.insert_text((320, top + 25), "Header B")
        page.insert_text((90, top + 25 + row_middle - top), "123")
        page.insert_text((320, top + 25 + row_middle - top), "456")
    output = io.BytesIO()
    document.save(output)
    document.close()
    return output.getvalue()


def test_actual_elevate_table_preserves_multilevel_headers_cells_and_pages():
    result = extract_policy_tables(
        _policy_pdf_bytes(),
        document_id=uuid.uuid4(),
        page_numbers={12},
    )

    assert result.page_count == 45
    assert result.analyzed_page_numbers == [12]
    assert len(result.tables) == 1
    table = result.tables[0]
    assert table.table_id == "TBL-001"
    assert table.page_number == 12
    assert table.page_numbers == [12]
    assert table.column_count == 10
    assert len(table.headers) == 10
    assert all(len(row) == table.column_count for row in table.rows)
    assert len(table.rows) == 10
    assert table.header_inference_confident
    assert table.ambiguous
    assert "MULTIROW_HEADER_REQUIRES_REVIEW" in table.ambiguity_reasons

    fragment = table.fragments[0]
    assert fragment.page_number == 12
    assert len(fragment.cells) == 13
    assert all(len(row) == table.column_count for row in fragment.cells)
    assert any(cell.bbox is not None for row in fragment.cells for cell in row)
    assert all(
        cell.page_number == 12
        for row in fragment.cells
        for cell in row
    )


def test_actual_single_column_candidate_is_marked_ambiguous():
    result = extract_policy_tables(
        _policy_pdf_bytes(),
        page_numbers={20},
    )

    assert len(result.tables) == 1
    table = result.tables[0]
    assert table.page_number == 20
    assert table.column_count == 1
    assert table.ambiguous
    assert "SINGLE_COLUMN_CANDIDATE" in table.ambiguity_reasons


def test_repeated_header_at_page_boundary_is_stitched_with_cell_provenance():
    result = extract_policy_tables(_draw_table_pdf())

    assert result.status == "COMPLETED"
    assert len(result.tables) == 1
    table = result.tables[0]
    assert table.table_id == "TBL-001"
    assert table.page_numbers == [1, 2]
    assert table.continuation_detected
    assert table.headers == ["Header A", "Header B"]
    assert table.rows == [["123", "456"], ["123", "456"]]
    assert [fragment.page_number for fragment in table.fragments] == [1, 2]
    assert {
        cell.page_number
        for fragment in table.fragments
        for row in fragment.cells
        for cell in row
    } == {1, 2}


@pytest.mark.django_db
def test_registered_document_persists_structured_layout_and_tables():
    content = _draw_table_pdf()
    document = PolicyDocument.objects.create(
        insurer_name="Example insurer",
        product_name="Example product",
        original_filename="table-policy.pdf",
        file_size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        storage_key=f"{uuid.uuid4()}.pdf",
        status=PolicyDocument.Status.REGISTERED,
    )

    class FakeStorage:
        def download(self, storage_key):
            assert storage_key == document.storage_key
            return content

    extract_registered_document(
        document.id,
        storage=FakeStorage(),
        low_text_threshold=1,
    )

    document.refresh_from_db()
    assert document.status == PolicyDocument.Status.COMPLETED
    assert document.extraction_result["layout"]["page_count"] == 2
    assert len(document.extraction_result["tables"]) == 1
    table = document.extraction_result["tables"][0]
    assert table["table_id"] == "TBL-001"
    assert table["page_numbers"] == [1, 2]
    assert table["rows"] == [["123", "456"], ["123", "456"]]
    assert document.extraction_result["table_extraction"]["status"] == "COMPLETED"


def test_layout_analysis_uses_page_geometry_and_text_block_coordinates():
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "A layout test with selectable text.")
    output = io.BytesIO()
    pdf.save(output)
    pdf.close()
    pdf_bytes = output.getvalue()

    extraction = extract_pdf_pages(uuid.uuid4(), pdf_bytes)
    layout = analyze_document_layout(pdf_bytes, extraction)

    assert layout.status == "COMPLETED"
    assert layout.page_count == 1
    page_layout = layout.pages[0]
    assert page_layout.page_number == 1
    assert page_layout.page_width > 0
    assert page_layout.page_height > 0
    assert page_layout.text_block_count == len(extraction.pages[0].blocks)
    assert page_layout.text_block_count > 0


def test_layout_analysis_rejects_mismatched_page_records():
    pdf = pymupdf.open()
    pdf.new_page()
    output = io.BytesIO()
    pdf.save(output)
    pdf.close()
    pdf_bytes = output.getvalue()
    extraction = extract_pdf_pages(uuid.uuid4(), pdf_bytes)
    extraction.pages.pop()

    with pytest.raises(LayoutAnalysisError, match="page numbers"):
        analyze_document_layout(pdf_bytes, extraction)
