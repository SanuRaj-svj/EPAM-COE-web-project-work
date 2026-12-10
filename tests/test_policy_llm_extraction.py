import uuid

import pytest

from policy_intelligence.llm_extractor import (
    LLMClauseAttributes,
    extract_clause_with_llm,
)
from policy_intelligence.prompt_manager import (
    PROMPT_VERSION,
    build_clause_extraction_prompt,
)
from policy_intelligence.structure_schema import ClauseCandidateDraft, SourceTextSpan


def _candidate(text: str):
    span = SourceTextSpan(
        page_number=1,
        source_kind="PDF_TEXT",
        start_offset=0,
        end_offset=len(text),
        normalized_start_offset=0,
        normalized_end_offset=len(text),
        excerpt=text,
    )
    return ClauseCandidateDraft(
        candidate_id="CLAUSE-00001",
        clause_number="2.",
        normalized_text=text,
        source_spans=[span],
        page_start=1,
        page_end=1,
    )


class _FakeResponse:
    def __init__(self, text):
        self.text = text
        self.usage_metadata = type(
            "Usage",
            (),
            {
                "prompt_token_count": 40,
                "candidates_token_count": 20,
                "total_token_count": 60,
            },
        )()


class _FakeModels:
    def __init__(self, text):
        self.text = text

    def generate_content(self, **kwargs):
        assert kwargs["model"]
        assert kwargs["contents"]
        assert kwargs["config"]
        return _FakeResponse(self.text)


class _FakeClient:
    def __init__(self, text):
        self.models = _FakeModels(text)


def test_prompt_is_versioned_and_contains_only_clause_context():
    prompt = build_clause_extraction_prompt(
        clause_text="The deductible is Rs 10000.",
        clause_number="2.",
        section_heading="DEDUCTIBLE",
    )

    assert PROMPT_VERSION == "policy-attribute-v1"
    assert "The deductible is Rs 10000." in prompt
    assert "Clause number: 2." in prompt
    assert "Section heading: DEDUCTIBLE" in prompt


def test_llm_result_is_strictly_validated(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    candidate = _candidate("The deductible is Rs 10000.")
    payload = (
        '{"amount":"Rs 10000","currency":"INR","percentage":null,'
        '"duration":null,"conditions":[],"exceptions":[],"obligations":[],' 
        '"permissions":[],"negations":[],"policy_terms":[],"references":[],' 
        '"evidence":[{"field_name":"amount","excerpt":"Rs 10000"}]}'
    )

    result = extract_clause_with_llm(
        candidate,
        document_id=uuid.uuid4(),
        section_heading="DEDUCTIBLE",
        client=_FakeClient(payload),
    )

    assert result.status == "COMPLETED"
    assert result.attributes.amount == "Rs 10000"
    assert result.model == "test-model"
    assert result.prompt_version == PROMPT_VERSION
    assert result.latency_ms >= 0
    assert result.usage.total_tokens == 60


def test_llm_rejects_evidence_outside_source_clause(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    candidate = _candidate("The deductible is Rs 10000.")
    payload = (
        '{"amount":"Rs 20000","currency":"INR","percentage":null,'
        '"duration":null,"conditions":[],"exceptions":[],"obligations":[],' 
        '"permissions":[],"negations":[],"policy_terms":[],"references":[],' 
        '"evidence":[{"field_name":"amount","excerpt":"Rs 20000"}]}'
    )

    result = extract_clause_with_llm(
        candidate,
        document_id=uuid.uuid4(),
        client=_FakeClient(payload),
    )

    assert result.status == "FAILED"
    assert result.error_code == "INVALID_LLM_RESPONSE"


def test_llm_rejects_malformed_json(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    candidate = _candidate("The deductible is Rs 10000.")

    result = extract_clause_with_llm(
        candidate,
        document_id=uuid.uuid4(),
        client=_FakeClient("not-json"),
    )

    assert result.status == "FAILED"
    assert result.error_code == "INVALID_LLM_RESPONSE"
