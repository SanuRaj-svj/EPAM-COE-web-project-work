from __future__ import annotations

import os
import time
from typing import Literal

from pydantic import BaseModel, Field

from .prompt_manager import PROMPT_VERSION, build_clause_extraction_prompt


try:
    from google import genai
    from google.genai import types, errors
except ImportError:
    genai = None
    types = None

    class _MissingGenAIError(Exception):
        pass

    class _GenAIErrors:
        APIError = _MissingGenAIError

    errors = _GenAIErrors()


class LLMAttributeEvidence(BaseModel):
    field_name: str
    excerpt: str = Field(min_length=1)


class LLMClauseAttributes(BaseModel):
    amount: str | None = None
    currency: str | None = None
    percentage: str | None = None
    duration: str | None = None
    conditions: list[str] = Field(default_factory=list)
    exceptions: list[str] = Field(default_factory=list)
    obligations: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    negations: list[str] = Field(default_factory=list)
    policy_terms: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)
    evidence: list[LLMAttributeEvidence] = Field(default_factory=list)


class LLMExtractionUsage(BaseModel):
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class LLMExtractionResult(BaseModel):
    candidate_id: str
    document_id: str
    status: Literal["COMPLETED", "FAILED", "RETRY_EXHAUSTED"]
    attributes: LLMClauseAttributes | None = None
    model: str
    prompt_version: str = PROMPT_VERSION
    latency_ms: int = Field(ge=0)
    usage: LLMExtractionUsage = Field(default_factory=LLMExtractionUsage)
    error_code: str | None = None


_client = None


def _get_client():
    global _client
    if _client is not None:
        return _client

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is not set. Set it in the environment before "
            "using policy LLM extraction."
        )
    if genai is None:
        raise RuntimeError(
            "google-genai is not installed. Install the consolidated requirements."
        )
    _client = genai.Client(api_key=api_key)
    return _client


def reset_llm_client() -> None:
    global _client
    _client = None


def _usage_from_response(response) -> LLMExtractionUsage:
    metadata = getattr(response, "usage_metadata", None)
    if metadata is None:
        return LLMExtractionUsage()
    return LLMExtractionUsage(
        prompt_tokens=getattr(metadata, "prompt_token_count", None),
        output_tokens=getattr(metadata, "candidates_token_count", None),
        total_tokens=getattr(metadata, "total_token_count", None),
    )


def extract_clause_with_llm(
    candidate,
    *,
    document_id,
    section_heading: str | None = None,
    max_attempts: int | None = None,
    client=None,
) -> LLMExtractionResult:
    if max_attempts is None:
        max_attempts = int(os.getenv("POLICY_LLM_MAX_ATTEMPTS", "3"))
    max_attempts = max(1, max_attempts)
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    started = time.monotonic()
    prompt = build_clause_extraction_prompt(
        clause_text=candidate.normalized_text,
        clause_number=candidate.clause_number,
        section_heading=section_heading,
    )
    active_client = client or _get_client()

    for attempt in range(max_attempts):
        try:
            response = active_client.models.generate_content(
                model=model,
                contents=prompt,
                config=(
                    types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=LLMClauseAttributes,
                    )
                    if types is not None
                    else {
                        "response_mime_type": "application/json",
                        "response_schema": LLMClauseAttributes,
                    }
                ),
            )
            if not getattr(response, "text", None):
                raise ValueError("Gemini returned an empty response.")

            attributes = LLMClauseAttributes.model_validate_json(response.text)
            for evidence in attributes.evidence:
                if evidence.excerpt not in candidate.normalized_text:
                    raise ValueError(
                        "LLM evidence excerpt was not found in the source clause."
                    )

            latency_ms = int((time.monotonic() - started) * 1000)
            return LLMExtractionResult(
                candidate_id=candidate.candidate_id,
                document_id=str(document_id),
                status="COMPLETED",
                attributes=attributes,
                model=model,
                latency_ms=latency_ms,
                usage=_usage_from_response(response),
            )
        except (ValueError, errors.APIError) as exc:
            status_code = getattr(exc, "code", None)
            retryable = isinstance(exc, errors.APIError) and status_code in {
                429,
                500,
                502,
                503,
                504,
            }
            if isinstance(exc, ValueError) or not retryable:
                latency_ms = int((time.monotonic() - started) * 1000)
                return LLMExtractionResult(
                    candidate_id=candidate.candidate_id,
                    document_id=str(document_id),
                    status="FAILED",
                    model=model,
                    latency_ms=latency_ms,
                    error_code="INVALID_LLM_RESPONSE",
                )
            if attempt == max_attempts - 1:
                latency_ms = int((time.monotonic() - started) * 1000)
                return LLMExtractionResult(
                    candidate_id=candidate.candidate_id,
                    document_id=str(document_id),
                    status="RETRY_EXHAUSTED",
                    model=model,
                    latency_ms=latency_ms,
                    error_code=f"GEMINI_API_{status_code}",
                )
            time.sleep(2 ** (attempt + 1))

    raise RuntimeError("LLM extraction failed unexpectedly.")


def extract_clauses_with_llm(
    document,
    *,
    clause_candidates=None,
    section_candidates=None,
    max_attempts: int | None = None,
    client=None,
) -> list[LLMExtractionResult]:
    candidates = clause_candidates
    if candidates is None:
        candidates = getattr(document, "clause_candidates", [])
    sections = section_candidates
    if sections is None:
        sections = getattr(document, "section_detection", None)
        sections = getattr(sections, "sections", []) if sections else []
    section_by_id = {section.section_id: section for section in sections}

    return [
        extract_clause_with_llm(
            candidate,
            document_id=document.document_id,
            section_heading=(
                section_by_id[candidate.section_id].heading
                if candidate.section_id in section_by_id
                else None
            ),
            max_attempts=max_attempts,
            client=client,
        )
        for candidate in candidates
    ]
