import pymupdf

from .page_schema import PDFExtractionResult, TextBlock
from .table_schema import DocumentLayoutAnalysis, PageLayoutAnalysis


class LayoutAnalysisError(Exception):
    code = "LAYOUT_ANALYSIS_FAILED"


def _parallel_region_count(blocks: list[TextBlock]) -> int:
    if len(blocks) < 2:
        return len(blocks)

    sample_lines = {
        round((block.bbox[1] + block.bbox[3]) / 2, 1)
        for block in blocks
    }
    max_regions = 1
    for y in sample_lines:
        intervals = sorted(
            (block.bbox[0], block.bbox[2])
            for block in blocks
            if block.bbox[1] <= y <= block.bbox[3]
        )
        regions = 0
        right_edge = None
        for left_edge, next_right_edge in intervals:
            if right_edge is None or left_edge > right_edge + 2:
                regions += 1
                right_edge = next_right_edge
            else:
                right_edge = max(right_edge, next_right_edge)
        max_regions = max(max_regions, regions)
    return max_regions


def _analyze_page(page, page_result) -> PageLayoutAnalysis:
    page_width = float(page.rect.width)
    page_height = float(page.rect.height)
    issues = set()
    observations = set()
    blocks = page_result.blocks

    if page_result.text.strip() and not blocks:
        issues.add("NATIVE_TEXT_WITHOUT_BLOCK_GEOMETRY")
    if page_result.ocr_text and not blocks:
        issues.add("OCR_TEXT_WITHOUT_BLOCK_GEOMETRY")
    if page_result.status == "FAILED":
        issues.add("NATIVE_PAGE_EXTRACTION_FAILED")

    for block in blocks:
        x0, y0, x1, y1 = block.bbox
        if (
            x1 <= x0
            or y1 <= y0
            or x0 < -2
            or y0 < -2
            or x1 > page_width + 2
            or y1 > page_height + 2
        ):
            issues.add("INVALID_BLOCK_BOUNDS")
            break

    previous_top = None
    order_drops = 0
    for block in sorted(blocks, key=lambda item: item.block_number):
        if previous_top is not None and block.bbox[1] + 2 < previous_top:
            order_drops += 1
        previous_top = block.bbox[1]

    parallel_regions = _parallel_region_count(blocks)
    if order_drops:
        observations.add("NON_MONOTONIC_SOURCE_BLOCK_ORDER")
    if parallel_regions > 1:
        observations.add("MULTIPLE_PARALLEL_TEXT_REGIONS")
    if (
        blocks
        and order_drops / len(blocks) > 0.15
        and parallel_regions >= 4
    ):
        issues.add("COLUMN_READING_ORDER_AMBIGUOUS")

    return PageLayoutAnalysis(
        page_number=page_result.page_number,
        page_width=page_width,
        page_height=page_height,
        text_block_count=len(blocks),
        parallel_text_regions=parallel_regions,
        ambiguous=bool(issues),
        observations=sorted(observations),
        issues=sorted(issues),
    )


def analyze_document_layout(
    pdf_bytes: bytes,
    extraction_result: PDFExtractionResult,
) -> DocumentLayoutAnalysis:
    if not isinstance(pdf_bytes, bytes) or not pdf_bytes:
        raise LayoutAnalysisError("The PDF source is empty or unavailable.")

    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise LayoutAnalysisError(
            "The PDF layout could not be opened."
        ) from exc

    with document:
        expected_page_numbers = list(range(1, document.page_count + 1))
        actual_page_numbers = [
            page_result.page_number for page_result in extraction_result.pages
        ]
        if actual_page_numbers != expected_page_numbers:
            raise LayoutAnalysisError(
                "The PDF page numbers do not match the extracted page records."
            )
        pages = []
        for page_result in extraction_result.pages:
            try:
                source_page = document.load_page(page_result.page_number - 1)
                pages.append(_analyze_page(source_page, page_result))
            except Exception as exc:
                raise LayoutAnalysisError(
                    f"Layout analysis failed on page {page_result.page_number}."
                ) from exc

    status = (
        "PARTIAL"
        if any(page_result.status == "FAILED" for page_result in extraction_result.pages)
        else "COMPLETED"
    )
    return DocumentLayoutAnalysis(
        document_id=extraction_result.document_id,
        status=status,
        page_count=len(pages),
        pages=pages,
    )
