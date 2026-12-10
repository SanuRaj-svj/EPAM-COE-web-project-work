import re
from collections import defaultdict
from dataclasses import dataclass, field

from .structure_schema import (
    ClauseCandidateDraft,
    NormalizedPolicyDocument,
    SectionCandidate,
    SectionDetectionResult,
    SourceTextSpan,
)
from .text_normalizer import (
    NormalizedLine,
    iter_normalized_lines,
    source_text_span,
)


_CLAUSE_MARKER = re.compile(
    r"^\s*(?P<number>"
    r"\d+(?:\.\d+)*(?:[.)])?"
    r"|[A-Za-z][.)]"
    r"|\([A-Za-z0-9ivxlcdm]+\)"
    r")\s+(?P<body>\S.*)$"
)


@dataclass
class _ActiveCandidate:
    lines: list[NormalizedLine]
    section_id: str | None
    clause_number: str | None
    review_reasons: set[str] = field(default_factory=set)


def _source_spans(
    document: NormalizedPolicyDocument,
    lines: list[NormalizedLine],
) -> list[SourceTextSpan]:
    grouped: dict[int, list[NormalizedLine]] = defaultdict(list)
    for line in lines:
        if line.text.strip():
            grouped[line.page_number].append(line)

    spans = []
    for page_number, page_lines in grouped.items():
        page = document.pages[page_number - 1]
        first_line = page_lines[0]
        last_line = page_lines[-1]
        normalized_start = first_line.start + (
            len(first_line.text) - len(first_line.text.lstrip())
        )
        normalized_end = last_line.end - (
            len(last_line.text) - len(last_line.text.rstrip())
        )
        spans.append(
            source_text_span(page, normalized_start, normalized_end)
        )
    return spans


def _candidate_from_active(
    document: NormalizedPolicyDocument,
    active: _ActiveCandidate,
    candidate_number: int,
) -> ClauseCandidateDraft:
    nonempty_lines = [line for line in active.lines if line.text.strip()]
    source_spans = _source_spans(document, nonempty_lines)
    normalized_text = "\n".join(line.text.strip() for line in nonempty_lines)
    review_reasons = set(active.review_reasons)
    for line in nonempty_lines:
        page = document.pages[line.page_number - 1]
        review_reasons.update(page.review_reasons)

    if len({line.page_number for line in nonempty_lines}) > 1:
        review_reasons.add("POSSIBLE_CROSS_PAGE_CONTINUATION")

    return ClauseCandidateDraft(
        candidate_id=f"CLAUSE-{candidate_number:05d}",
        section_id=active.section_id,
        clause_number=active.clause_number,
        normalized_text=normalized_text,
        source_spans=source_spans,
        page_start=source_spans[0].page_number,
        page_end=source_spans[-1].page_number,
        review_required=True,
        review_reasons=sorted(review_reasons),
    )


def _section_heading_lookup(
    sections: SectionDetectionResult,
) -> dict[tuple[int, int], SectionCandidate]:
    headings: dict[tuple[int, int], SectionCandidate] = {}
    for section in sections.sections:
        span = section.heading_spans[0]
        headings[(span.page_number, span.normalized_start_offset)] = section
    return headings


def segment_clauses(
    document: NormalizedPolicyDocument,
    sections: SectionDetectionResult,
) -> list[ClauseCandidateDraft]:
    if document.document_id != sections.document_id:
        raise ValueError("Section and normalized document IDs do not match.")

    lines_by_page: dict[int, list[NormalizedLine]] = defaultdict(list)
    for line in iter_normalized_lines(document):
        lines_by_page[line.page_number].append(line)

    headings = _section_heading_lookup(sections)
    candidates: list[ClauseCandidateDraft] = []
    active: _ActiveCandidate | None = None
    current_section_id: str | None = None

    def flush() -> None:
        nonlocal active
        if active and any(line.text.strip() for line in active.lines):
            candidates.append(
                _candidate_from_active(document, active, len(candidates) + 1)
            )
        active = None

    for page in document.pages:
        page_lines = lines_by_page.get(page.page_number, [])
        if not any(line.text.strip() for line in page_lines):
            if active:
                active.review_reasons.add("PAGE_TEXT_UNAVAILABLE")
                flush()
            continue

        for line in page_lines:
            trimmed = line.text.strip()
            if not trimmed:
                flush()
                continue

            line_start = line.start + (
                len(line.text) - len(line.text.lstrip())
            )
            section = headings.get((page.page_number, line_start))
            if section:
                flush()
                if section.review_reasons or section.confidence < 0.8:
                    current_section_id = None
                else:
                    current_section_id = section.section_id
                    continue

            marker = _CLAUSE_MARKER.match(line.text)
            if marker:
                flush()
                active = _ActiveCandidate(
                    lines=[line],
                    section_id=current_section_id,
                    clause_number=marker.group("number"),
                )
                continue

            if active is None:
                active = _ActiveCandidate(
                    lines=[line],
                    section_id=current_section_id,
                    clause_number=None,
                    review_reasons={"UNNUMBERED_PARAGRAPH"},
                )
            else:
                if (
                    active.lines[-1].page_number != line.page_number
                    and line.page_number not in {
                        item.page_number for item in active.lines
                    }
                ):
                    active.review_reasons.add(
                        "POSSIBLE_CROSS_PAGE_CONTINUATION"
                    )
                active.lines.append(line)

    flush()
    return candidates
