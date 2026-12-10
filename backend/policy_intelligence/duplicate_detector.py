from __future__ import annotations

import hashlib
import re


def clause_fingerprint(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text).strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def find_duplicate_candidate_ids(candidates) -> set[str]:
    seen: dict[str, str] = {}
    duplicates: set[str] = set()
    for candidate in candidates:
        fingerprint = clause_fingerprint(candidate.normalized_text)
        existing = seen.get(fingerprint)
        if existing is not None:
            duplicates.add(candidate.candidate_id)
            duplicates.add(existing)
        else:
            seen[fingerprint] = candidate.candidate_id
    return duplicates
