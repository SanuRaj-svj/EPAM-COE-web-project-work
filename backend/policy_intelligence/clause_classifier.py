from __future__ import annotations

import re

from .classification_schema import (
    ClauseClassification,
    ClauseClassificationResult,
)


_CATEGORY_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "EXCLUSION": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:excluded|exclusion|does not cover|not covered|shall not be covered|ineligible for coverage)\b",
        r"\b(?:no benefit|no claim|not payable)\b",
    )),
    "WAITING_PERIOD": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:waiting period|waiting-period|during the first\s+\d+|after expiry of)\b",
        r"\b(?:months?|years?)\s+(?:of continuous|waiting)\b",
    )),
    "PRE_EXISTING_DISEASE": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:pre-existing (?:disease|condition)|preexisting|ped)\b",
        r"\b(?:disease or condition.*(?:before|existing prior)|existing prior to.*(?:policy|cover))\b",
    )),
    "SUB_LIMIT": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:sub[- ]?limit|limited to|maximum.*(?:room|per claim|per day|benefit)|cap(?:ped)?(?: at)? )\b",
        r"\b(?:not exceed(?:ing)?|ceiling)\b",
    )),
    "CO_PAYMENT": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:co[- ]?payment|co[- ]?pay|co[- ]?sharing)\b",
        r"\b(?:insured|member|customer).{0,30}\b(?:percentage|percent|share|bears)\b",
    )),
    "DEDUCTIBLE": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:deductible|excess|franchise)\b",
        r"\b(?:deducted|borne by.*(?:insured|member)).{0,30}\b(?:first)\b",
    )),
    "ELIGIBILITY": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:eligible|eligibility|qualify|entitled|entry age|admission age|age at entry)\b",
        r"\b(?:only (?:if|when|for)|may insure|persons? (?:aged|who))\b",
    )),
    "PREAUTHORIZATION": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:pre[- ]?(?:authorization|authorisation)|prior (?:approval|authorization|authorisation)|cashless approval)\b",
        r"\b(?:authorization|authorisation) (?:must|shall|has to) (?:be|obtained)\b",
    )),
    "DOCUMENT_REQUIREMENT": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:submit|provide|produce|submit the following|documents? required|documentary evidence)\b",
        r"\b(?:discharge summary|medical certificate|prescription|invoice|receipt|investigation report)\b",
    )),
    "CLAIM_PROCESS": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:claim (?:intimation|notification|submission|settlement)|file (?:a |the )?claim|claim form)\b",
        r"\b(?:within \d+\s*(?:days?|hours?)|notify(?:ication)?(?: the insurer)?|settlement)\b",
    )),
    "RENEWAL": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:renew(?:al|ed|able)?|continu(?:ed|ation)|lapse|grace period)\b",
    )),
    "DEFINITION": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:means|shall mean|refers to|is defined as|definition of)\b",
    )),
    "EXCEPTION": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:except|excepting|unless|exemption|notwithstanding|provided that|however)\b",
        r"\b(?:shall apply notwithstanding|does not apply (?:to|where))\b",
    )),
    "COVERAGE": tuple(re.compile(pattern, re.I) for pattern in (
        r"\b(?:we will pay|will cover|covered benefit|benefit covered|insured (?:for|event)|eligible expenses?|coverage includes)\b",
    )),
}

_CONTEXT_PATTERNS: dict[str, tuple[str, ...]] = {
    "EXCLUSION": ("exclusion", "what is not covered"),
    "WAITING_PERIOD": ("waiting period", "waiting-period"),
    "PRE_EXISTING_DISEASE": ("pre-existing", "pre existing", "ped"),
    "SUB_LIMIT": ("sub-limit", "sublimit", "limits"),
    "CO_PAYMENT": ("co-payment", "copayment", "co pay"),
    "DEDUCTIBLE": ("deductible", "excess"),
    "ELIGIBILITY": ("eligibility", "who can"),
    "PREAUTHORIZATION": ("pre-authorization", "preauthorization", "authorization"),
    "DOCUMENT_REQUIREMENT": ("documents", "documentation"),
    "CLAIM_PROCESS": ("claim", "claims"),
    "RENEWAL": ("renewal", "continuation"),
    "DEFINITION": ("definition", "definitions"),
    "EXCEPTION": ("exception", "exceptions"),
    "COVERAGE": ("benefit", "coverage", "benefits"),
}


def _matched_phrases(text: str, patterns: tuple[re.Pattern[str], ...]) -> list[str]:
    phrases: list[str] = []
    for pattern in patterns:
        match = pattern.search(text)
        if match:
            excerpt = re.sub(r"\s+", " ", match.group(0)).strip()
            if excerpt and excerpt not in phrases:
                phrases.append(excerpt)
    return phrases


def classify_clause(
    candidate,
    *,
    section_heading: str | None = None,
) -> ClauseClassification:
    text = candidate.normalized_text
    combined_context = f"{section_heading or ''}\n{text}"
    scores: dict[str, float] = {}
    evidence: dict[str, list[str]] = {}

    for category, patterns in _CATEGORY_PATTERNS.items():
        score = 0.0
        matches = _matched_phrases(text, patterns)
        if matches:
            score += 2.0 * len(matches)
            evidence[category] = matches
        if category == "WAITING_PERIOD" and re.search(
            r"\b\d+\s+(?:day|days|month|months|year|years)\b",
            text,
            re.I,
        ):
            score += 1.5

        heading = (section_heading or "").lower()
        for term in _CONTEXT_PATTERNS.get(category, ()):
            if term in heading:
                score += 1.25
                evidence.setdefault(category, []).append(
                    f"Section context: {section_heading}"
                )
            if term in text.lower():
                score += 0.25
        if score:
            scores[category] = score

    if not scores:
        return ClauseClassification(
            candidate_id=candidate.candidate_id,
            document_id=str(combined_context and getattr(candidate, "document_id", "")),
            primary_category="NEEDS_REVIEW",
            secondary_categories=[],
            confidence=0.20,
            classification_method="NEEDS_REVIEW",
            evidence_phrases=[],
            source_spans=candidate.source_spans,
            section_heading=section_heading,
            clause_number=candidate.clause_number,
            review_required=True,
            review_reasons=["NO_CLASSIFICATION_PATTERN_MATCH"],
        )

    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    primary_category, primary_score = ranked[0]
    runner_up_score = ranked[1][1] if len(ranked) > 1 else 0.0
    margin = primary_score - runner_up_score
    confidence = min(0.98, 0.55 + 0.08 * margin + 0.05 * (primary_score - 1))
    ambiguous = margin < 1.0 and len(ranked) > 1

    secondary = [
        category
        for category, score in ranked[1:]
        if score >= 1.0 and category != primary_category
    ][:3]
    if ambiguous:
        secondary = [
            category
            for category, _ in ranked[1:]
            if category != primary_category
        ][:3]

    review_reasons: list[str] = []
    if candidate.review_required:
        review_reasons.extend(candidate.review_reasons)
    if ambiguous:
        review_reasons.append("AMBIGUOUS_CATEGORY_MATCH")
    if not evidence.get(primary_category):
        review_reasons.append("CLASSIFICATION_RELIES_ON_SECTION_CONTEXT")
    if section_heading is None:
        review_reasons.append("NO_SECTION_CONTEXT")

    if ambiguous or not evidence.get(primary_category):
        review_required = True
    else:
        review_required = candidate.review_required

    if confidence < 0.50:
        review_required = True
        confidence = max(confidence, 0.40)
        if "LOW_CLASSIFICATION_CONFIDENCE" not in review_reasons:
            review_reasons.append("LOW_CLASSIFICATION_CONFIDENCE")

    return ClauseClassification(
        candidate_id=candidate.candidate_id,
        document_id=getattr(candidate, "document_id", ""),
        primary_category=primary_category,
        secondary_categories=secondary,
        confidence=round(confidence, 3),
        classification_method="CONTEXTUAL" if section_heading else "RULE_BASED",
        evidence_phrases=list(dict.fromkeys(evidence.get(primary_category, [])))[:8],
        source_spans=candidate.source_spans,
        section_heading=section_heading,
        clause_number=candidate.clause_number,
        review_required=review_required,
        review_reasons=sorted(set(review_reasons)),
    )


def classify_clauses(
    document,
    clause_candidates=None,
    *,
    section_candidates=None,
) -> ClauseClassificationResult:
    candidates = clause_candidates
    if candidates is None:
        candidates = getattr(document, "clause_candidates", [])
    sections = section_candidates
    if sections is None:
        sections = getattr(document, "section_detection", None)
        sections = getattr(sections, "sections", []) if sections else []

    sections_by_id = {
        section.section_id: section
        for section in sections
    }
    classifications: list[ClauseClassification] = []
    issues: list[str] = []

    for candidate in candidates:
        section = sections_by_id.get(candidate.section_id)
        classification = classify_clause(
            candidate,
            section_heading=section.heading if section else None,
        )
        classification.document_id = str(document.document_id)
        classifications.append(classification)

    if not classifications:
        issues.append("NO_CLAUSE_CANDIDATES")

    return ClauseClassificationResult(
        document_id=str(document.document_id),
        classifications=classifications,
        status="COMPLETED" if classifications else "PARTIAL",
        issues=issues,
    )
