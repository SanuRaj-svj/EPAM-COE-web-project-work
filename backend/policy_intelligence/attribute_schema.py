from typing import Literal

from pydantic import Field

from .structure_schema import SourceTextSpan, StructureModel


class AttributeEvidence(StructureModel):
    field_name: str
    excerpt: str = Field(min_length=1)
    source_spans: list[SourceTextSpan] = Field(min_length=1)


class StructuredClauseAttributes(StructureModel):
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


class ClauseAttributeExtraction(StructureModel):
    candidate_id: str
    document_id: str
    clause_number: str | None = None
    attributes: StructuredClauseAttributes
    evidence: list[AttributeEvidence] = Field(default_factory=list)
    source_spans: list[SourceTextSpan] = Field(min_length=1)
    review_required: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    extraction_method: Literal["RULE_BASED", "GEMINI"] = "RULE_BASED"


class AttributeExtractionResult(StructureModel):
    document_id: str
    extractions: list[ClauseAttributeExtraction] = Field(default_factory=list)
    status: Literal["COMPLETED", "PARTIAL"]
    issues: list[str] = Field(default_factory=list)
