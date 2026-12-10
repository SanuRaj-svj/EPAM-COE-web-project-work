from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
import hashlib
import re
from typing import Literal

from .page_schema import PDFExtractionResult, PageExtractionRecord, TextBlock
from .structure_schema import (
    NormalizedPageText,
    NormalizedPolicyDocument,
    NormalizedTextBlock,
    RepeatedBlockOccurrence,
    RepeatedPageElement,
    StructureIssue,
)
from .text_normalizer import (
    normalize_text_with_offsets,
    select_page_source,
)


_HEADER_END_RATIO = 0.20
_FOOTER_START_RATIO = 0.80
_REPEAT_COVERAGE_THRESHOLD = 0.80
_MIN_REPEATED_PAGES = 3


@dataclass
class _PageWork:
    record: PageExtractionRecord
    source_kind: Literal["PDF_TEXT", "OCR"]
    raw_text: str
    review_reasons: list[str]
    blocks: list[NormalizedTextBlock]


def _collapse_whitespace_with_offsets(
    text: str,
) -> tuple[str, list[tuple[int, int]]]:
    normalized = []
    offsets = []
    source_index = 0
    while source_index < len(text):
        source_end = source_index + 1
        character = text[source_index]
        if character.isspace():
            while source_end < len(text) and text[source_end].isspace():
                source_end += 1
            normalized.append(" ")
        else:
            normalized.append(character)
        offsets.append((source_index, source_end))
        source_index = source_end
    return "".join(normalized), offsets


def _locate_block(
    page_text: str,
    block_text: str,
    search_from: int,
) -> tuple[int, int] | None:
    exact_start = page_text.find(block_text, search_from)
    if exact_start >= 0:
        return exact_start, exact_start + len(block_text)

    normalized_page, page_offsets = _collapse_whitespace_with_offsets(page_text)
    normalized_block, _ = _collapse_whitespace_with_offsets(block_text)
    normalized_block = normalized_block.strip()
    if not normalized_block:
        return None

    normalized_cursor = next(
        (
            index
            for index, (_, source_end) in enumerate(page_offsets)
            if source_end > search_from
        ),
        len(page_offsets),
    )
    match_start = normalized_page.find(normalized_block, normalized_cursor)
    if match_start < 0:
        return None
    match_end = match_start + len(normalized_block)
    return (
        page_offsets[match_start][0],
        page_offsets[match_end - 1][1],
    )


def _normalized_block(
    page: PageExtractionRecord,
    block: TextBlock,
    search_from: int,
) -> tuple[NormalizedTextBlock, int]:
    offsets = _locate_block(page.text, block.text, search_from)
    start_offset, end_offset = offsets if offsets is not None else (None, None)
    normalized_text, offset_map = normalize_text_with_offsets(
        block.text,
        source_offset=start_offset or 0,
    )
    review_reasons = []
    if offsets is None:
        offset_map = []
        review_reasons.append("TEXT_BLOCK_OFFSETS_UNRESOLVED")

    return (
        NormalizedTextBlock(
            page_number=page.page_number,
            block_number=block.block_number,
            raw_text=block.text,
            normalized_text=normalized_text,
            start_offset=start_offset,
            end_offset=end_offset,
            bbox=block.bbox,
            offset_map=offset_map,
            review_reasons=review_reasons,
        ),
        end_offset if end_offset is not None else search_from,
    )


def _block_region(
    block: NormalizedTextBlock,
    page_height: float | None,
) -> Literal["HEADER", "FOOTER"] | None:
    if page_height is None or block.bbox is None:
        return None
    _, top, _, bottom = block.bbox
    if 0 <= top and bottom <= page_height * _HEADER_END_RATIO:
        return "HEADER"
    if top >= page_height * _FOOTER_START_RATIO and bottom <= page_height * 1.05:
        return "FOOTER"
    return None


def _page_work(page: PageExtractionRecord) -> _PageWork:
    source_kind, raw_text, review_reasons = select_page_source(page)
    blocks = []
    search_from = 0
    for block in page.blocks:
        normalized_block, search_from = _normalized_block(
            page,
            block,
            search_from,
        )
        blocks.append(normalized_block)
    return _PageWork(
        record=page,
        source_kind=source_kind,
        raw_text=raw_text,
        review_reasons=review_reasons,
        blocks=blocks,
    )


def _repeated_candidates(
    pages: list[_PageWork],
) -> tuple[
    list[RepeatedPageElement],
    dict[int, list[tuple[int, int]]],
    dict[int, list[int]],
    list[StructureIssue],
]:
    eligible_pages: set[int] = {
        page.record.page_number
        for page in pages
        if page.source_kind == "PDF_TEXT"
        and page.record.page_height
        and any(
            block.start_offset is not None
            for block in page.blocks
        )
    }
    groups: dict[
        tuple[str, str],
        list[tuple[_PageWork, NormalizedTextBlock]],
    ] = defaultdict(list)

    for page in pages:
        if page.source_kind != "PDF_TEXT" or page.record.page_number not in eligible_pages:
            continue
        for block in page.blocks:
            region = _block_region(block, page.record.page_height)
            if (
                region is None
                or block.start_offset is None
                or block.end_offset is None
            ):
                continue
            signature = re.sub(
                r"\s+",
                " ",
                block.normalized_text,
            ).strip().casefold()
            if signature:
                groups[(region, signature)].append((page, block))

    repeated = []
    issues = []
    removed_ranges: dict[int, list[tuple[int, int]]] = defaultdict(list)
    removed_blocks: dict[int, list[int]] = defaultdict(list)

    for (region, signature), occurrences in groups.items():
        distinct_pages = {page.record.page_number for page, _ in occurrences}
        if len(distinct_pages) < 2:
            continue
        confidence = len(distinct_pages) / max(len(eligible_pages), 1)
        confirmed = (
            len(distinct_pages) >= _MIN_REPEATED_PAGES
            and confidence >= _REPEAT_COVERAGE_THRESHOLD
        )
        removed_pages: set[int] = set()
        for page, block in occurrences:
            page_number = page.record.page_number
            if confirmed:
                removal_span = _expand_to_line_boundaries(
                    page.raw_text,
                    block.start_offset,
                    block.end_offset,
                )
                if removal_span is not None:
                    removed_ranges[page_number].append(removal_span)
                    removed_blocks[page_number].append(block.block_number)
                    removed_pages.add(page_number)
                    page.blocks[page.blocks.index(block)] = block.model_copy(
                        update={
                            "removed_from_page": True,
                            "removal_reason": f"REPEATED_{region}",
                        }
                    )

        repeated.append(
            RepeatedPageElement(
                region=region,
                text_fingerprint=hashlib.sha256(
                    signature.encode("utf-8")
                ).hexdigest(),
                occurrences=[
                    RepeatedBlockOccurrence(
                        page_number=page.record.page_number,
                        block_number=block.block_number,
                        start_offset=block.start_offset,
                        end_offset=block.end_offset,
                    )
                    for page, block in occurrences
                    if block.start_offset is not None
                    and block.end_offset is not None
                ],
                confidence=confidence,
                removed_from_pages=sorted(removed_pages),
            )
        )
        if confirmed and len(removed_pages) != len(distinct_pages):
            issues.append(
                StructureIssue(
                    severity="WARNING",
                    issue_code="REPEATED_PAGE_ELEMENT_PARTIALLY_UNMAPPED",
                )
            )

    return repeated, removed_ranges, removed_blocks, issues


def _expand_to_line_boundaries(
    raw_text: str,
    start_offset: int,
    end_offset: int,
) -> tuple[int, int] | None:
    line_start = raw_text.rfind("\n", 0, start_offset) + 1
    line_break = raw_text.find("\n", end_offset)
    line_end = len(raw_text) if line_break < 0 else line_break
    if raw_text[line_start:start_offset].strip():
        return None
    if raw_text[end_offset:line_end].strip():
        return None
    if line_break >= 0:
        line_end += 1
    return line_start, line_end


def _merge_ranges(
    ranges: Sequence[tuple[int, int]],
) -> list[tuple[int, int]]:
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def reconstruct_document_structure(
    extraction: PDFExtractionResult,
) -> NormalizedPolicyDocument:
    page_numbers = [page.page_number for page in extraction.pages]
    if page_numbers != list(range(1, len(page_numbers) + 1)):
        raise ValueError("PDF extraction pages must be ordered and contiguous from page 1.")

    pages = [_page_work(page) for page in extraction.pages]
    repeated, removed_ranges, removed_blocks, issues = _repeated_candidates(pages)
    normalized_pages = []
    for page in pages:
        excluded_ranges = (
            _merge_ranges(removed_ranges[page.record.page_number])
            if page.source_kind == "PDF_TEXT"
            else []
        )
        normalized_text, offset_map = normalize_text_with_offsets(
            page.raw_text,
            excluded_ranges=excluded_ranges,
        )
        for block in page.blocks:
            issues.extend(
                StructureIssue(
                    page_number=page.record.page_number,
                    severity="WARNING",
                    issue_code=reason,
                )
                for reason in block.review_reasons
            )
        normalized_pages.append(
            NormalizedPageText(
                document_id=extraction.document_id,
                page_number=page.record.page_number,
                source_kind=page.source_kind,
                raw_text=page.raw_text,
                normalized_text=normalized_text,
                start_offset=0,
                end_offset=len(page.raw_text),
                native_raw_text=(
                    page.record.text if page.source_kind == "OCR" else None
                ),
                blocks=page.blocks,
                offset_map=offset_map,
                extraction_status=page.record.status,
                page_width=page.record.page_width,
                page_height=page.record.page_height,
                removed_repeated_block_numbers=sorted(
                    removed_blocks[page.record.page_number]
                ),
                review_reasons=page.review_reasons,
            )
        )

    return NormalizedPolicyDocument(
        document_id=extraction.document_id,
        pages=normalized_pages,
        repeated_page_elements=repeated,
        issues=issues,
    )
