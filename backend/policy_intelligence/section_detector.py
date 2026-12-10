import re
from dataclasses import dataclass, replace
from typing import Literal

from .structure_schema import (
    NormalizedPolicyDocument,
    SectionCandidate,
    SectionDetectionResult,
    StructureIssue,
)
from .text_normalizer import (
    NormalizedLine,
    iter_normalized_lines,
    source_text_span,
    trim_normalized_line,
)


_EXPLICIT_HEADING = re.compile(
    r"^(?P<kind>section|part|chapter|annex(?:ure)?|appendix|schedule)"
    r"\s+(?P<number>[A-Za-z0-9IVXLCDM]+)"
    r"(?:\s*[:.)\-–]\s*|\s+)?(?P<title>.*)$",
    re.IGNORECASE,
)
_NUMBERED_HEADING = re.compile(
    r"^(?P<number>\d+(?:\.\d+)*)(?:[.)])?\s+(?P<title>\S.*)$"
)
_DEFINITION_HEADING = re.compile(
    r"^(?:definitions?(?:\s+and\s+(?:interpretation|meanings?))?"
    r"|meaning\s+of\s+(?:terms|words)"
    r"|interpretation(?:\s+of\s+terms)?)$",
    re.IGNORECASE,
)
_PAGE_NUMBER_LINE = re.compile(
    r"^(?:page\s*)?\d+(?:\s*(?:of|/)\s*\d+)?[.)]?$",
    re.IGNORECASE,
)
_TITLE_WORDS = re.compile(r"[A-Za-z][A-Za-z'-]*")


@dataclass(frozen=True)
class _Heading:
    line: NormalizedLine
    evidence_lines: tuple[NormalizedLine, ...]
    heading: str
    numbering: str | None
    level: int
    node_type: Literal[
        "DOCUMENT_TITLE",
        "SECTION",
        "SUBSECTION",
        "DEFINITION_SECTION",
        "ANNEXURE",
        "SCHEDULE",
    ]
    confidence: float
    review_reasons: tuple[str, ...] = ()


def _layout_block_for_line(
    document: NormalizedPolicyDocument,
    line: NormalizedLine,
):
    page = document.pages[line.page_number - 1]
    if page.source_kind != "PDF_TEXT":
        return None
    target = line.text.strip()
    for block in page.blocks:
        block_lines = [
            item.strip()
            for item in block.normalized_text.splitlines()
            if item.strip()
        ]
        if block_lines == [target]:
            return block
    return None


def _layout_title_candidate(
    document: NormalizedPolicyDocument,
    line: NormalizedLine,
) -> bool:
    page = document.pages[line.page_number - 1]
    block = _layout_block_for_line(document, line)
    if page.page_height is None or block is None or block.bbox is None:
        return False
    return block.bbox[1] <= page.page_height * 0.35


def _looks_title_case(text: str) -> bool:
    words = _TITLE_WORDS.findall(text)
    if not 2 <= len(words) <= 16:
        return False
    capitalized = sum(word[0].isupper() for word in words)
    return capitalized >= max(2, len(words) * 0.65)


def _heading_from_line(
    line: NormalizedLine,
    *,
    standalone: bool,
    document_title: bool = False,
    layout_title_candidate: bool = False,
) -> _Heading | None:
    text, start, end = trim_normalized_line(line)
    if not text:
        return None
    trimmed_line = NormalizedLine(line.page_number, start, end, text)

    explicit = _EXPLICIT_HEADING.match(text)
    if explicit and len(text) <= 180:
        kind = explicit.group("kind")
        kind_key = kind.casefold()
        title = explicit.group("title").strip()
        if kind_key == "schedule":
            node_type = "SCHEDULE"
        elif kind_key in {"annex", "annexure", "appendix"}:
            node_type = "ANNEXURE"
        elif _DEFINITION_HEADING.fullmatch(title):
            node_type = "DEFINITION_SECTION"
        else:
            node_type = "SECTION"
        return _Heading(
            line=trimmed_line,
            evidence_lines=(trimmed_line,),
            heading=text,
            numbering=f"{kind} {explicit.group('number')}",
            level=1,
            node_type=node_type,
            confidence=0.98,
        )

    numbered = _NUMBERED_HEADING.match(text)
    if (
        standalone
        and numbered
        and len(text) <= 140
        and len(text.split()) <= 14
    ):
        title = numbered.group("title")
        if title[-1] not in ".;?!" and title[0].isupper():
            numbering = numbered.group("number")
            level = numbering.count(".") + 1
            node_type = (
                "DEFINITION_SECTION"
                if _DEFINITION_HEADING.fullmatch(title)
                else "SUBSECTION" if level > 1 else "SECTION"
            )
            return _Heading(
                line=trimmed_line,
                evidence_lines=(trimmed_line,),
                heading=title.strip(),
                numbering=numbering,
                level=level,
                node_type=node_type,
                confidence=0.66 if level > 1 else 0.72,
                review_reasons=("NUMBERED_HEADING_MAY_BE_CLAUSE",),
            )

    if standalone and _DEFINITION_HEADING.fullmatch(text):
        return _Heading(
            line=trimmed_line,
            evidence_lines=(trimmed_line,),
            heading=text,
            numbering=None,
            level=1,
            node_type="DEFINITION_SECTION",
            confidence=0.90,
        )

    title_style = _looks_title_case(text) or (
        text.isupper() and len(text.split()) >= 2
    )
    title_not_sentence = text[-1] not in ".;?!"
    if (
        standalone
        and document_title
        and len(text) <= 180
        and any(character.isalpha() for character in text)
        and (
            (
                title_not_sentence
                and (title_style or text.isupper())
            )
            or layout_title_candidate
        )
    ):
        return _Heading(
            line=trimmed_line,
            evidence_lines=(trimmed_line,),
            heading=text,
            numbering=None,
            level=1,
            node_type="DOCUMENT_TITLE",
            confidence=0.90 if title_style else 0.62,
            review_reasons=(
                () if title_style else ("DOCUMENT_TITLE_REQUIRES_REVIEW",)
            ),
        )

    if (
        standalone
        and len(text) <= 120
        and len(text.split()) <= 16
        and any(character.isalpha() for character in text)
        and text.isupper()
        and text[-1] not in ".;?!"
    ):
        return _Heading(
            line=trimmed_line,
            evidence_lines=(trimmed_line,),
            heading=text,
            numbering=None,
            level=1,
            node_type="SECTION",
            confidence=0.82,
        )
    return None


def _standalone_lines(
    document: NormalizedPolicyDocument,
    lines: list[NormalizedLine],
) -> list[bool]:
    result = []
    for index, line in enumerate(lines):
        previous = lines[index - 1] if index > 0 else None
        following = lines[index + 1] if index + 1 < len(lines) else None
        separated_by_blank_lines = (
            (
                previous is None
                or previous.page_number != line.page_number
                or not previous.text.strip()
            )
            and (
                following is None
                or following.page_number != line.page_number
                or not following.text.strip()
            )
        )
        result.append(
            separated_by_blank_lines
            or _layout_block_for_line(document, line) is not None
        )
    return result


def _first_document_content_index(
    lines: list[NormalizedLine],
) -> int | None:
    return next(
        (
            index
            for index, line in enumerate(lines)
            if line.text.strip()
            and not _PAGE_NUMBER_LINE.fullmatch(line.text.strip())
        ),
        None,
    )


def _page_spanning_headings(
    document: NormalizedPolicyDocument,
    lines: list[NormalizedLine],
) -> tuple[dict[int, _Heading], set[int]]:
    nonempty_by_page: dict[int, list[int]] = {}
    for index, line in enumerate(lines):
        if line.text.strip():
            nonempty_by_page.setdefault(line.page_number, []).append(index)

    merged: dict[int, _Heading] = {}
    consumed: set[int] = set()
    first_page_line = _first_document_content_index(lines)

    for page_number in range(1, len(document.pages)):
        current_page = nonempty_by_page.get(page_number, [])
        next_page = nonempty_by_page.get(page_number + 1, [])
        if not current_page or not next_page:
            continue
        first_index = current_page[-1]
        continuation_index = next_page[0]
        first_line = lines[first_index]
        continuation = lines[continuation_index]
        first_text = first_line.text.strip()
        continuation_text = continuation.text.strip()
        if (
            not first_text.endswith("-")
            or not continuation_text
            or not continuation_text[0].isalpha()
            or len(continuation_text) > 80
            or _EXPLICIT_HEADING.match(continuation_text)
            or _NUMBERED_HEADING.match(continuation_text)
        ):
            continue

        first_heading = _heading_from_line(
            first_line,
            standalone=True,
            document_title=first_index == first_page_line,
            layout_title_candidate=_layout_title_candidate(
                document,
                first_line,
            ),
        )
        if (
            first_heading is None
            or not (
                _EXPLICIT_HEADING.match(first_text)
                or _NUMBERED_HEADING.match(first_text)
            )
        ):
            continue

        combined_text = first_text[:-1] + continuation_text
        combined_line = NormalizedLine(
            first_line.page_number,
            first_line.start,
            first_line.end,
            combined_text,
        )
        combined_heading = _heading_from_line(
            combined_line,
            standalone=True,
            document_title=first_index == first_page_line,
            layout_title_candidate=_layout_title_candidate(
                document,
                first_line,
            ),
        )
        if combined_heading is None:
            continue
        continuation_trimmed = trim_normalized_line(continuation)
        merged[first_index] = replace(
            combined_heading,
            line=first_heading.line,
            evidence_lines=(
                first_heading.line,
                NormalizedLine(
                    continuation.page_number,
                    continuation_trimmed[1],
                    continuation_trimmed[2],
                    continuation_trimmed[0],
                ),
            ),
        )
        consumed.add(continuation_index)

    return merged, consumed


def detect_sections(
    document: NormalizedPolicyDocument,
) -> SectionDetectionResult:
    lines = list(iter_normalized_lines(document))
    standalone_flags = _standalone_lines(document, lines)
    first_nonempty = _first_document_content_index(lines)
    merged_headings, consumed_lines = _page_spanning_headings(document, lines)
    headings = []
    for index, line in enumerate(lines):
        if index in consumed_lines:
            continue
        if index in merged_headings:
            headings.append(merged_headings[index])
            continue
        heading = _heading_from_line(
            line,
            standalone=standalone_flags[index],
            document_title=index == first_nonempty,
            layout_title_candidate=_layout_title_candidate(document, line),
        )
        if heading:
            headings.append(heading)

    sections: list[SectionCandidate] = []
    stack: list[int] = []
    issues: list[StructureIssue] = []

    for heading in headings:
        ambiguous_level_one = (
            heading.level == 1
            and heading.node_type != "DEFINITION_SECTION"
            and "NUMBERED_HEADING_MAY_BE_CLAUSE" in heading.review_reasons
        )
        if not ambiguous_level_one:
            while stack and sections[stack[-1]].level >= heading.level:
                closing_index = stack.pop()
                closing = sections[closing_index]
                heading_page_text = document.pages[
                    heading.line.page_number - 1
                ].normalized_text
                has_prior_page_content = bool(
                    heading_page_text[:heading.line.start].strip()
                )
                closing_page_end = (
                    heading.line.page_number
                    if has_prior_page_content
                    else heading.line.page_number - 1
                )
                sections[closing_index] = closing.model_copy(
                    update={"page_end": max(closing.page_start, closing_page_end)}
                )

        heading_spans = [
            source_text_span(
                document.pages[line.page_number - 1],
                line.start,
                line.end,
            )
            for line in heading.evidence_lines
        ]
        section_id = f"SEC-{len(sections) + 1:04d}"
        parent_section_id = (
            sections[stack[-1]].section_id if stack else None
        )
        section = SectionCandidate(
            section_id=section_id,
            parent_section_id=parent_section_id,
            node_type=heading.node_type,
            heading=heading.heading,
            numbering=heading.numbering,
            level=heading.level,
            page_start=heading.line.page_number,
            page_end=len(document.pages),
            confidence=heading.confidence,
            heading_spans=heading_spans,
            review_reasons=list(heading.review_reasons),
        )
        sections.append(section)
        if not ambiguous_level_one:
            stack.append(len(sections) - 1)

        for reason in heading.review_reasons:
            issues.append(
                StructureIssue(
                    page_number=heading.line.page_number,
                    severity="WARNING",
                    issue_code=reason,
                )
            )

    return SectionDetectionResult(
        document_id=document.document_id,
        sections=sections,
        issues=issues,
    )
