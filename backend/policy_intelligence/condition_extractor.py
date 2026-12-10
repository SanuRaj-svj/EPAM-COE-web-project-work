from __future__ import annotations

import re


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(
        re.sub(r"\s+", " ", item).strip()
        for item in items
        if item.strip()
    ))


def extract_conditions(text: str) -> list[str]:
    patterns = (
        r"\b(?:if|when|where|provided that|subject to|on condition that)\b[^.;]*(?:[.;]|$)",
        r"\bonly (?:if|when|where)[^.;]*(?:[.;]|$)",
    )
    return _unique([
        match.group(0).strip()
        for pattern in patterns
        for match in re.finditer(pattern, text, re.I)
    ])


def extract_exceptions(text: str) -> list[str]:
    pattern = (
        r"\b(?:except|excepting|unless|notwithstanding|"
        r"provided that|however)\b[^.;]*(?:[.;]|$)"
    )
    return _unique([
        match.group(0).strip()
        for match in re.finditer(pattern, text, re.I)
    ])


def extract_obligations(text: str) -> list[str]:
    pattern = r"(?:\b(?:must|shall|has to|is required to)\b[^.;]*(?:[.;]|$))"
    return _unique([
        match.group(0).strip()
        for match in re.finditer(pattern, text, re.I)
    ])


def extract_permissions(text: str) -> list[str]:
    pattern = r"(?:\b(?:may|can|is entitled to|are entitled to)\b[^.;]*(?:[.;]|$))"
    return _unique([
        match.group(0).strip()
        for match in re.finditer(pattern, text, re.I)
    ])


def extract_negations(text: str) -> list[str]:
    pattern = (
        r"(?:\b(?:not|never|no|excluded|does not|shall not|"
        r"will not|cannot|is not)\b[^.;]*(?:[.;]|$))"
    )
    return _unique([
        match.group(0).strip()
        for match in re.finditer(pattern, text, re.I)
    ])


def extract_policy_terms(text: str) -> list[str]:
    pattern = (
        r"\b([A-Z][A-Za-z0-9 -]{2,60}?)\s"
        r"(?:means|shall mean|is defined as|refers to)\b[^.;]*(?:[.;]|$)"
    )
    terms = [
        match.group(1).strip()
        for match in re.finditer(pattern, text)
    ]
    return _unique(terms)


def extract_references(text: str) -> list[str]:
    pattern = (
        r"\b(?:Section|Sections|Clause|Clauses|Sub-clause|Sub-clause|"
        r"Schedule|Annexure|Table)\s+[A-Za-z0-9][A-Za-z0-9.\-/() ]{0,30}"
    )
    references = []
    for match in re.finditer(pattern, text, re.I):
        reference = re.sub(r"\s+", " ", match.group(0)).strip(" ,;:")
        if reference:
            references.append(reference)
    return _unique(references)
