import io
import logging
import re
from collections.abc import Iterable
from uuid import UUID

import pdfplumber

from .page_schema import PDFExtractionResult
from .table_schema import (
    DocumentLayoutAnalysis,
    PolicyTable,
    TableCell,
    TableExtractionIssue,
    TableExtractionResult,
    TableFragment,
)


logger = logging.getLogger(__name__)
_NUMERIC_CELL = re.compile(r"^[\s\d.,/%₹$()\-–]+$")


class TableExtractionError(Exception):
    code = "TABLE_EXTRACTION_FAILED"


def _clean_cell(value) -> str:
    return "" if value is None else str(value).strip()


def _numeric_cell(value: str) -> bool:
    return bool(
        value
        and any(character.isdigit() for character in value)
        and _NUMERIC_CELL.fullmatch(value)
    )


def _header_boundary(
    rows: list[list[str]],
) -> tuple[int, bool]:
    for row_index in range(1, len(rows)):
        values = [value for value in rows[row_index] if value]
        numeric_count = sum(_numeric_cell(value) for value in values)
        if len(values) >= 2 and numeric_count / len(values) >= 0.6:
            return row_index, True
    return 1, False


def _header_values(
    rows: list[list[str]],
    header_row_count: int,
    column_count: int,
) -> list[str]:
    headers = []
    for column_index in range(column_count):
        parts = [
            rows[row_index][column_index]
            for row_index in range(header_row_count)
            if rows[row_index][column_index]
        ]
        headers.append("\n".join(parts))
    return headers


def _fragment_cells(
    table,
    extracted_rows,
    page_number: int,
    column_count: int,
):
    table_rows = getattr(table, "rows", [])
    cell_matrix = []
    text_matrix = []
    issues = set()

    for row_index, row in enumerate(extracted_rows):
        if len(row) != column_count:
            issues.add("IRREGULAR_ROW_WIDTH")
        padded_row = [_clean_cell(value) for value in row[:column_count]]
        padded_row.extend([""] * (column_count - len(padded_row)))
        text_matrix.append(padded_row)

        row_geometry = (
            table_rows[row_index].cells
            if row_index < len(table_rows)
            else []
        )
        cells = []
        for column_index, text in enumerate(padded_row):
            raw_bbox = (
                row_geometry[column_index]
                if column_index < len(row_geometry)
                else None
            )
            bbox = tuple(float(value) for value in raw_bbox) if raw_bbox else None
            cells.append(
                TableCell(
                    page_number=page_number,
                    row_index=row_index,
                    column_index=column_index,
                    text=text,
                    bbox=bbox,
                )
            )
        cell_matrix.append(cells)

    return text_matrix, cell_matrix, issues


def _table_from_candidate(
    table,
    *,
    document_id: UUID | None,
    page_number: int,
    table_number: int,
    page_height: float,
    page_layout: DocumentLayoutAnalysis | None,
) -> PolicyTable:
    extracted_rows = table.extract()
    if not extracted_rows:
        raise TableExtractionError("The table candidate contained no rows.")
    column_count = max((len(row) for row in extracted_rows), default=0)
    if column_count == 0:
        raise TableExtractionError("The table candidate contained no columns.")

    text_matrix, cell_matrix, reasons = _fragment_cells(
        table,
        extracted_rows,
        page_number,
        column_count,
    )
    while text_matrix and not any(text_matrix[-1]):
        text_matrix.pop()
        cell_matrix.pop()
        reasons.add("EMPTY_TRAILING_ROW_REMOVED")
    if not text_matrix:
        raise TableExtractionError("The table candidate contained no non-empty rows.")

    header_row_count, header_boundary_confident = _header_boundary(text_matrix)
    headers = _header_values(text_matrix, header_row_count, column_count)
    if not header_boundary_confident:
        reasons.add("HEADER_BOUNDARY_UNCERTAIN")
    if header_row_count > 1:
        reasons.add("MULTIROW_HEADER_REQUIRES_REVIEW")
    if column_count == 1:
        reasons.add("SINGLE_COLUMN_CANDIDATE")
    if any(not header for header in headers):
        reasons.add("EMPTY_HEADER_CELLS")
        header_boundary_confident = False
    normalized_headers = [
        re.sub(r"\s+", " ", header).strip().casefold()
        for header in headers
        if header.strip()
    ]
    if len(normalized_headers) != len(set(normalized_headers)):
        reasons.add("DUPLICATE_HEADER_LABELS")

    rows = []
    for row in text_matrix[header_row_count:]:
        if any(row):
            rows.append(row)
        else:
            reasons.add("EMPTY_DATA_ROW_REMOVED")

    raw_bbox = table.bbox
    bbox = tuple(float(value) for value in raw_bbox)
    fragment = TableFragment(
        page_number=page_number,
        bbox=bbox,
        page_height=page_height,
        cells=cell_matrix,
    )
    if page_layout is not None:
        page_record = next(
            (item for item in page_layout.pages if item.page_number == page_number),
            None,
        )
        if page_record and page_record.ambiguous:
            reasons.add("PAGE_LAYOUT_AMBIGUOUS")
            reasons.update(
                f"LAYOUT_{issue}" for issue in page_record.issues
            )

    return PolicyTable(
        table_id=f"TBL-P{page_number:04d}-{table_number:03d}",
        document_id=document_id,
        page_number=page_number,
        page_numbers=[page_number],
        column_count=column_count,
        headers=headers,
        rows=rows,
        fragments=[fragment],
        header_inference_confident=header_boundary_confident,
        ambiguous=bool(reasons),
        ambiguity_reasons=sorted(reasons),
    )


def _header_signature(headers: list[str]) -> tuple[str, ...]:
    return tuple(
        re.sub(r"\s+", " ", header).strip().casefold()
        for header in headers
    )


def _can_stitch(previous: PolicyTable, current: PolicyTable) -> bool:
    if current.page_number != previous.page_numbers[-1] + 1:
        return False
    if not previous.header_inference_confident or not current.header_inference_confident:
        return False
    if any(not header.strip() for header in previous.headers + current.headers):
        return False
    if previous.column_count != current.column_count:
        return False
    if _header_signature(previous.headers) != _header_signature(current.headers):
        return False

    previous_fragment = previous.fragments[-1]
    current_fragment = current.fragments[0]
    return (
        previous_fragment.bbox[3] >= previous_fragment.page_height * 0.68
        and current_fragment.bbox[1] <= current_fragment.page_height * 0.32
    )


def _stitch_continuations(tables: list[PolicyTable]) -> list[PolicyTable]:
    stitched = []
    for table in tables:
        if stitched and _can_stitch(stitched[-1], table):
            previous = stitched[-1]
            reasons = sorted(set(previous.ambiguity_reasons + table.ambiguity_reasons))
            stitched[-1] = previous.model_copy(
                update={
                    "page_numbers": previous.page_numbers + table.page_numbers,
                    "rows": previous.rows + table.rows,
                    "fragments": previous.fragments + table.fragments,
                    "continuation_detected": True,
                    "ambiguous": bool(reasons),
                    "ambiguity_reasons": reasons,
                }
            )
        else:
            stitched.append(table)

    return [
        table.model_copy(update={"table_id": f"TBL-{index:03d}"})
        for index, table in enumerate(stitched, start=1)
    ]


def extract_policy_tables(
    pdf_bytes: bytes,
    *,
    document_id: UUID | None = None,
    page_layout: DocumentLayoutAnalysis | None = None,
    extraction_result: PDFExtractionResult | None = None,
    page_numbers: Iterable[int] | None = None,
) -> TableExtractionResult:
    """Extract table candidates while retaining per-cell page and geometry evidence."""
    if not isinstance(pdf_bytes, bytes) or not pdf_bytes:
        raise TableExtractionError("The PDF source is empty or unavailable.")

    try:
        pdf = pdfplumber.open(io.BytesIO(pdf_bytes))
    except Exception as exc:
        raise TableExtractionError("The PDF tables could not be opened.") from exc

    issues: list[TableExtractionIssue] = []
    candidates = []
    with pdf:
        page_count = len(pdf.pages)
        selected_pages = (
            set(page_numbers)
            if page_numbers is not None
            else set(range(1, page_count + 1))
        )
        invalid_pages = [
            number
            for number in selected_pages
            if not isinstance(number, int)
            or isinstance(number, bool)
            or number < 1
            or number > page_count
        ]
        if invalid_pages:
            raise ValueError("Requested table-extraction page is outside the PDF.")

        for page_number, page in enumerate(pdf.pages, start=1):
            if page_number not in selected_pages:
                continue
            try:
                page_tables = page.find_tables()
            except Exception as exc:
                logger.warning(
                    "Table detection failed on page %s (%s).",
                    page_number,
                    type(exc).__name__,
                )
                issues.append(
                    TableExtractionIssue(
                        page_number=page_number,
                        severity="ERROR",
                        error_code="TABLE_DETECTION_FAILED",
                    )
                )
                continue

            for table_number, table in enumerate(page_tables, start=1):
                try:
                    candidates.append(
                        _table_from_candidate(
                            table,
                            document_id=document_id,
                            page_number=page_number,
                            table_number=table_number,
                            page_height=float(page.height),
                            page_layout=page_layout,
                        )
                    )
                except Exception as exc:
                    logger.warning(
                        "Table candidate %s on page %s could not be parsed (%s).",
                        table_number,
                        page_number,
                        type(exc).__name__,
                    )
                    issues.append(
                        TableExtractionIssue(
                            page_number=page_number,
                            table_number=table_number,
                            severity="ERROR",
                            error_code="TABLE_PARSE_FAILED",
                        )
                    )

    tables = _stitch_continuations(candidates)
    detected_pages = {
        page_number
        for table in tables
        for page_number in table.page_numbers
    }
    if extraction_result is not None:
        for page_result in extraction_result.pages:
            if (
                page_result.page_number in selected_pages
                and page_result.ocr_text
                and not page_result.text.strip()
                and page_result.page_number not in detected_pages
            ):
                issues.append(
                    TableExtractionIssue(
                        page_number=page_result.page_number,
                        severity="WARNING",
                        error_code="OCR_PAGE_TABLE_GEOMETRY_UNAVAILABLE",
                    )
                )
    status = (
        "PARTIAL"
        if any(issue.severity == "ERROR" for issue in issues)
        else "COMPLETED"
    )
    return TableExtractionResult(
        document_id=document_id,
        status=status,
        page_count=page_count,
        analyzed_page_numbers=sorted(selected_pages),
        tables=tables,
        issues=issues,
    )
