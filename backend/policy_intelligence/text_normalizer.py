import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

from .page_schema import PDFExtractionResult, PageExtractionRecord
from .structure_schema import (
    NormalizedPageText,
    NormalizedPolicyDocument,
    OffsetMapSegment,
    SourceTextSpan,
)


_HORIZONTAL_WHITESPACE = {" ", "\t", "\u00a0", "\u2007", "\u202f"}
_LIST_START = re.compile(
    r"^(?:\d+(?:\.\d+)*(?:[.)])?|[A-Za-z][.)]|\([A-Za-z0-9ivxlcdm]+\)|[-*•])\s+"
)
_EXPLICIT_HEADING = re.compile(
    r"^(?:section|part|chapter|annex(?:ure)?|appendix)\s+[A-Za-z0-9IVX]+",
    re.IGNORECASE,
)
_NUMBERED_HEADING = re.compile(r"^\d+(?:\.\d+)*[.)]?\s+\S.*$")


@dataclass(frozen=True)
class NormalizedLine:
    page_number: int
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class _LineRange:
    start: int
    end: int
    has_newline: bool


class _MappedTextBuilder:
    def __init__(self) -> None:
        self.parts: list[str] = []
        self.mappings: list[list[int]] = []
        self.length = 0

    def append_source_range(
        self,
        source_text: str,
        source_map: Sequence[OffsetMapSegment],
        start: int,
        end: int,
    ) -> None:
        if start >= end:
            return
        output_start = self.length
        self.parts.append(source_text[start:end])
        for segment in source_map:
            overlap_start = max(start, segment.normalized_start)
            overlap_end = min(end, segment.normalized_end)
            if overlap_start >= overlap_end:
                continue
            source_start, source_end = _mapped_source_range(
                source_map,
                overlap_start,
                overlap_end,
            )
            _append_mapping(
                self.mappings,
                normalized_start=output_start + overlap_start - start,
                normalized_end=output_start + overlap_end - start,
                source_start=source_start,
                source_end=source_end,
            )
        self.length += end - start

    def append_replacement(
        self,
        value: str,
        source_start: int,
        source_end: int,
    ) -> None:
        if not value:
            return
        self.parts.append(value)
        _append_mapping(
            self.mappings,
            normalized_start=self.length,
            normalized_end=self.length + len(value),
            source_start=source_start,
            source_end=source_end,
        )
        self.length += len(value)

    def build(self) -> tuple[str, list[OffsetMapSegment]]:
        return "".join(self.parts), [
            OffsetMapSegment(
                normalized_start=normalized_start,
                normalized_end=normalized_end,
                source_start=source_start,
                source_end=source_end,
            )
            for normalized_start, normalized_end, source_start, source_end
            in self.mappings
        ]


def iter_normalized_lines(
    document: NormalizedPolicyDocument,
) -> Iterator[NormalizedLine]:
    for page in document.pages:
        offset = 0
        for raw_line in page.normalized_text.splitlines(keepends=True):
            line = raw_line.rstrip("\n")
            yield NormalizedLine(
                page_number=page.page_number,
                start=offset,
                end=offset + len(line),
                text=line,
            )
            offset += len(raw_line)


def trim_normalized_line(line: NormalizedLine) -> tuple[str, int, int]:
    leading = len(line.text) - len(line.text.lstrip())
    trimmed = line.text.strip()
    start = line.start + leading
    return trimmed, start, start + len(trimmed)


def _append_mapping(
    mappings: list[list[int]],
    *,
    normalized_start: int,
    normalized_end: int,
    source_start: int,
    source_end: int,
) -> None:
    if mappings:
        previous = mappings[-1]
        previous_is_one_to_one = (
            previous[1] - previous[0] == previous[3] - previous[2]
        )
        new_is_one_to_one = (
            normalized_end - normalized_start == source_end - source_start
        )
        if (
            previous_is_one_to_one
            and new_is_one_to_one
            and previous[1] == normalized_start
            and previous[3] == source_start
        ):
            previous[1] = normalized_end
            previous[3] = source_end
            return
    mappings.append(
        [normalized_start, normalized_end, source_start, source_end]
    )


def _mapped_source_range(
    offset_map: Sequence[OffsetMapSegment],
    normalized_start: int,
    normalized_end: int,
) -> tuple[int, int]:
    source_spans = []
    for segment in offset_map:
        overlap_start = max(normalized_start, segment.normalized_start)
        overlap_end = min(normalized_end, segment.normalized_end)
        if overlap_start >= overlap_end:
            continue
        normalized_length = segment.normalized_end - segment.normalized_start
        source_length = segment.source_end - segment.source_start
        if normalized_length == source_length:
            source_start = segment.source_start + (
                overlap_start - segment.normalized_start
            )
            source_end = segment.source_start + (
                overlap_end - segment.normalized_start
            )
        else:
            source_start = segment.source_start
            source_end = segment.source_end
        source_spans.append((source_start, source_end))
    if not source_spans:
        raise ValueError("Normalized text range has no source offset mapping.")
    return source_spans[0][0], source_spans[-1][1]


def _line_ranges(text: str) -> list[_LineRange]:
    lines = []
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        has_newline = raw_line.endswith("\n")
        line = raw_line[:-1] if has_newline else raw_line
        lines.append(
            _LineRange(
                start=offset,
                end=offset + len(line),
                has_newline=has_newline,
            )
        )
        offset += len(raw_line)
    return lines


def _is_structural_line(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    if _EXPLICIT_HEADING.match(stripped):
        return True
    numbered_heading = _NUMBERED_HEADING.match(stripped)
    if numbered_heading:
        heading_text = stripped[numbered_heading.end():]
        if re.match(r"^\d+(?:\.\d+)+", stripped) or heading_text.isupper():
            return True
        words = re.findall(r"[A-Za-z][A-Za-z'-]*", heading_text)
        title_case_exceptions = {
            "a", "an", "and", "by", "for", "in", "is", "of", "on", "or",
            "the", "to", "with",
        }
        if len(words) >= 2 and all(
            word[0].isupper() or word.casefold() in title_case_exceptions
            for word in words
        ):
            return True
    return (
        len(stripped) <= 120
        and len(stripped.split()) <= 16
        and any(character.isalpha() for character in stripped)
        and stripped.isupper()
    )


def _can_join_lines(previous: str, following: str) -> bool:
    previous = previous.strip()
    following = following.strip()
    if not previous or not following:
        return False
    if _LIST_START.match(following):
        return False
    if _is_structural_line(previous) or _is_structural_line(following):
        return False
    if previous.endswith(("\u00ad", "-", "\u2010", "\u2011")):
        return following[0].islower()
    return True


def _join_wrapped_lines(
    text: str,
    offset_map: Sequence[OffsetMapSegment],
) -> tuple[str, list[OffsetMapSegment]]:
    lines = _line_ranges(text)
    builder = _MappedTextBuilder()
    index = 0
    continuation_line = False

    while index < len(lines):
        line = lines[index]
        raw_line = text[line.start:line.end]
        leading = len(raw_line) - len(raw_line.lstrip())
        trailing = len(raw_line) - len(raw_line.rstrip())
        content_start = line.start + leading
        content_end = line.end - trailing if trailing else line.end
        content = text[content_start:content_end]
        next_line = lines[index + 1] if index + 1 < len(lines) else None
        next_text = (
            text[next_line.start:next_line.end]
            if next_line is not None
            else ""
        )

        if (
            line.has_newline
            and next_line is not None
            and _can_join_lines(content, next_text)
        ):
            soft_hyphen = content.endswith("\u00ad")
            builder.append_source_range(
                text,
                offset_map,
                content_start if continuation_line else line.start,
                content_end - 1 if soft_hyphen else content_end,
            )
            if not content.endswith(("-", "\u2010", "\u2011", "\u00ad")):
                newline_source_start, newline_source_end = _mapped_source_range(
                    offset_map,
                    line.end,
                    line.end + 1,
                )
                builder.append_replacement(
                    " ",
                    newline_source_start,
                    newline_source_end,
                )
            index += 1
            continuation_line = True
            continue

        builder.append_source_range(
            text,
            offset_map,
            content_start if continuation_line else line.start,
            line.end + (1 if line.has_newline else 0),
            )
        continuation_line = False
        index += 1

    return builder.build()


def normalize_text_with_offsets(
    raw_text: str,
    *,
    source_offset: int = 0,
    excluded_ranges: Sequence[tuple[int, int]] = (),
) -> tuple[str, list[OffsetMapSegment]]:
    if source_offset < 0:
        raise ValueError("source_offset must not be negative.")
    ranges = sorted(excluded_ranges)
    previous_end = 0
    for start, end in ranges:
        if start < previous_end or start < 0 or end <= start or end > len(raw_text):
            raise ValueError("Excluded text ranges must be ordered and in bounds.")
        previous_end = end

    normalized_parts: list[str] = []
    mappings: list[list[int]] = []
    source_index = 0
    normalized_length = 0
    range_index = 0

    while source_index < len(raw_text):
        if range_index < len(ranges):
            range_start, range_end = ranges[range_index]
            if range_start <= source_index < range_end:
                source_index = range_end
                range_index += 1
                continue

        character = raw_text[source_index]
        source_end = source_index + 1
        if character == "\r":
            if source_end < len(raw_text) and raw_text[source_end] == "\n":
                source_end += 1
            normalized_character = "\n"
        elif character in {"\n", "\v", "\f"}:
            normalized_character = "\n"
        elif character in _HORIZONTAL_WHITESPACE:
            while (
                source_end < len(raw_text)
                and raw_text[source_end] in _HORIZONTAL_WHITESPACE
            ):
                source_end += 1
            normalized_character = " "
        elif ord(character) < 32 or ord(character) == 127:
            normalized_character = " "
        else:
            normalized_character = character

        normalized_parts.append(normalized_character)
        next_normalized_length = normalized_length + len(normalized_character)
        _append_mapping(
            mappings,
            normalized_start=normalized_length,
            normalized_end=next_normalized_length,
            source_start=source_offset + source_index,
            source_end=source_offset + source_end,
        )
        normalized_length = next_normalized_length
        source_index = source_end

    normalized_text = "".join(normalized_parts)
    initial_map = [
        OffsetMapSegment(
            normalized_start=normalized_start,
            normalized_end=normalized_end,
            source_start=source_start,
            source_end=source_end,
        )
        for normalized_start, normalized_end, source_start, source_end in mappings
    ]
    return _join_wrapped_lines(normalized_text, initial_map)


def select_page_source(
    page: PageExtractionRecord,
) -> tuple[Literal["PDF_TEXT", "OCR"], str, list[str]]:
    review_reasons = []
    if page.ocr_text and page.ocr_text.strip() and page.ocr_status in {
        "SUCCESS",
        "LOW_CONFIDENCE",
    }:
        if page.ocr_status == "LOW_CONFIDENCE":
            review_reasons.append("OCR_LOW_CONFIDENCE")
        return "OCR", page.ocr_text, review_reasons

    if page.ocr_status in {"FAILED", "NOT_CONFIGURED", "EMPTY"}:
        review_reasons.append(f"OCR_{page.ocr_status}")
    if page.status == "FAILED":
        review_reasons.append("PAGE_EXTRACTION_FAILED")
    if not page.text.strip() and not page.ocr_text:
        review_reasons.append("NO_TEXT_AVAILABLE")
    return "PDF_TEXT", page.text, review_reasons


def source_offsets_for_normalized_span(
    page: NormalizedPageText,
    normalized_start: int,
    normalized_end: int,
) -> tuple[int, int]:
    if (
        normalized_start < 0
        or normalized_end <= normalized_start
        or normalized_end > len(page.normalized_text)
    ):
        raise ValueError("Normalized text span is outside the page text.")
    return _mapped_source_range(
        page.offset_map,
        normalized_start,
        normalized_end,
    )


def source_text_span(
    page: NormalizedPageText,
    normalized_start: int,
    normalized_end: int,
) -> SourceTextSpan:
    source_start, source_end = source_offsets_for_normalized_span(
        page,
        normalized_start,
        normalized_end,
    )
    excerpt = page.raw_text[source_start:source_end]
    if not excerpt.strip():
        raise ValueError("Mapped source text span is empty.")
    return SourceTextSpan(
        page_number=page.page_number,
        source_kind=page.source_kind,
        start_offset=source_start,
        end_offset=source_end,
        normalized_start_offset=normalized_start,
        normalized_end_offset=normalized_end,
        excerpt=excerpt,
    )


def normalize_extraction(
    extraction: PDFExtractionResult,
) -> NormalizedPolicyDocument:
    from .structure_reconstructor import reconstruct_document_structure

    return reconstruct_document_structure(extraction)
