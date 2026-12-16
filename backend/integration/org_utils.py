from __future__ import annotations

import re

_INSURER_PHRASES = (
    "star health",
    "hdfc ergo",
    "icici lombard",
    "bajaj allianz",
    "care health",
    "niva bupa",
    "max bupa",
    "new india assurance",
    "united india",
    "oriental insurance",
    "national insurance",
    "tata aig",
    "aditya birla",
    "sbi general",
    "manipalcigna",
    "reliance general",
    "future generali",
    "iffco tokio",
    "cholamandalam",
    "bharti axa",
    "go digit",
)

_INSURER_WORD_RE = re.compile(
    r"\b(?:insurance|insurer|assurance|underwriter|mediclaim|tpa)\b",
    re.IGNORECASE,
)

_HOSPITAL_WORD_RE = re.compile(
    r"\b(?:hospital|hospitals|clinic|clinics|infirmary|multispeciality|multispecialty)\b"
    r"|\b(?:nursing\s+home|medical\s+cent(?:er|re)|healthcare\s+cent(?:er|re)|"
    r"health\s+cent(?:er|re)|eye\s+care|research\s+institute)\b",
    re.IGNORECASE,
)


def classify_organization(
    organization_name: str | None,
    *,
    explicit_type: str | None = None,
) -> str:
    """Return 'INSURER', 'HOSPITAL', or 'UNKNOWN' without assuming ambiguous org names."""
    explicit = str(explicit_type or "").strip().upper()
    if explicit == "TPA":
        return "INSURER"
    if explicit in {"INSURER", "HOSPITAL"}:
        return explicit

    name = str(organization_name or "").strip().lower()
    if not name:
        return "UNKNOWN"
    if any(phrase in name for phrase in _INSURER_PHRASES) or _INSURER_WORD_RE.search(name):
        return "INSURER"
    if _HOSPITAL_WORD_RE.search(name):
        return "HOSPITAL"
    return "UNKNOWN"


def is_insurer_name(value: str | None) -> bool:
    return classify_organization(value) == "INSURER"
