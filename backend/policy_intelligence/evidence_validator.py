from __future__ import annotations


def validate_source_evidence(document, candidate) -> tuple[bool, list[str]]:
    issues: list[str] = []
    if not candidate.source_spans:
        return False, ["SOURCE_SPANS_MISSING"]

    for span in candidate.source_spans:
        if span.page_number < 1:
            return False, ["INVALID_PAGE_NUMBER"]
        if span.page_number > len(document.normalized_document.pages):
            return False, ["SOURCE_PAGE_OUT_OF_RANGE"]

        page = document.normalized_document.pages[span.page_number - 1]
        source_text = page.native_raw_text or page.raw_text
        if (
            span.excerpt
            and span.excerpt not in source_text
        ):
            issues.append("SOURCE_EXCERPT_NOT_PRESENT")

        if span.end_offset > len(source_text):
            issues.append("SOURCE_OFFSET_OUT_OF_RANGE")
        elif source_text[span.start_offset:span.end_offset] != span.excerpt:
            issues.append("SOURCE_OFFSET_MISMATCH")

    return not issues, list(dict.fromkeys(issues))
