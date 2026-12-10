from __future__ import annotations

import re


_CURRENCY_PATTERNS = (
    (re.compile(r"\b(?:Rs\.?|INR)\b", re.I), "INR"),
    (re.compile(r"\b(?:USD|US\$)\b", re.I), "USD"),
    (re.compile(r"₹"), "INR"),
    (re.compile(r"\$"), "USD"),
)

_AMOUNT_RE = re.compile(
    r"(?:Rs\.?|INR|USD|US\$|₹|\$)\s*[0-9][0-9,]*(?:\.[0-9]+)?",
    re.I,
)
_PERCENTAGE_RE = re.compile(
    r"\b(?:[0-9]+(?:\.[0-9]+)?\s*(?:%|percent|per cent))\b",
    re.I,
)
_DURATION_RE = re.compile(
    r"\b(?:[0-9]+\s*(?:day|days|month|months|year|years|hour|hours))\b",
    re.I,
)


def extract_limits(text: str) -> dict[str, str | None]:
    amount_match = _AMOUNT_RE.search(text)
    percentage_match = _PERCENTAGE_RE.search(text)
    duration_match = _DURATION_RE.search(text)

    currency = None
    if amount_match:
        amount_text = amount_match.group(0)
        for pattern, code in _CURRENCY_PATTERNS:
            if pattern.search(amount_text):
                currency = code
                break

    return {
        "amount": amount_match.group(0).strip() if amount_match else None,
        "currency": currency,
        "percentage": percentage_match.group(0).strip() if percentage_match else None,
        "duration": duration_match.group(0).strip() if duration_match else None,
    }
