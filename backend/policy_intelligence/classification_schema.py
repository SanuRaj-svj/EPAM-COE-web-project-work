from typing import Literal

from pydantic import Field

from .clause_taxonomy import ClauseCategory
from .structure_schema import SourceTextSpan, StructureModel


class ClauseClassification(StructureModel):
    candidate_id: str
    document_id: str
    primary_category: ClauseCategory
    secondary_categories: list[ClauseCategory] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    classification_method: Literal["RULE_BASED", "CONTEXTUAL", "NEEDS_REVIEW"]
    evidence_phrases: list[str] = Field(default_factory=list)
    source_spans: list[SourceTextSpan] = Field(min_length=1)
    section_heading: str | None = None
    clause_number: str | None = None
    review_required: bool = False
    review_reasons: list[str] = Field(default_factory=list)


class ClauseClassificationResult(StructureModel):
    document_id: str
    classifications: list[ClauseClassification] = Field(default_factory=list)
    status: Literal["COMPLETED", "PARTIAL"]
    issues: list[str] = Field(default_factory=list)
