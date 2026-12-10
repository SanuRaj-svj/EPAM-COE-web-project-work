from __future__ import annotations

import re


_REFERENCE_RE = re.compile(
    r"\b(?:Section|Sections|Clause|Clauses|Sub-clause|Subclauses?|"
    r"Schedule|Annexure|Table)\s+"
    r"[A-Za-z0-9][A-Za-z0-9.\-/()]*",
    re.I,
)


def extract_explicit_references(text: str) -> list[str]:
    references: list[str] = []
    for match in _REFERENCE_RE.finditer(text):
        reference = re.sub(r"\s+", " ", match.group(0)).strip(" ,;:.")
        if reference and reference not in references:
            references.append(reference)
    return references


def normalize_reference(reference: str) -> str:
    normalized = re.sub(r"\s+", " ", reference.strip())
    normalized = re.sub(r"\bClause\b", "CLAUSE", normalized, flags=re.I)
    normalized = re.sub(r"\bSection\b", "SECTION", normalized, flags=re.I)
    normalized = re.sub(r"\bSchedule\b", "SCHEDULE", normalized, flags=re.I)
    normalized = re.sub(r"\bAnnexure\b", "ANNEXURE", normalized, flags=re.I)
    normalized = re.sub(r"\bTable\b", "TABLE", normalized, flags=re.I)
    normalized = normalized.upper().strip(" .")
    return normalized


def resolve_reference(
    reference: str,
    candidates: list,
) -> str | None:
    target = normalize_reference(reference)
    target_number = re.search(
        r"(?:[A-Z]+\s+)?([A-Z0-9][A-Z0-9.\-/()]*)$",
        target,
    )
    number = target_number.group(1).strip(".") if target_number else target.strip(".")

    for candidate in candidates:
        candidate_number = (candidate.clause_number or "").strip().strip(".")
        candidate_number = candidate_number.upper()
        if candidate_number and (
            candidate_number == number
            or candidate_number.startswith(f"{number}.")
        ):
            return candidate.candidate_id
    return None
