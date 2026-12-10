from typing import Literal

from pydantic import Field

from .structure_schema import StructureModel


ReviewStatus = Literal["PENDING", "APPROVED", "REJECTED", "NEEDS_REVIEW"]


class ClauseValidation(StructureModel):
    candidate_id: str
    evidence_valid: bool
    page_numbers_valid: bool
    references_valid: bool
    duplicate: bool
    extraction_confidence: float = Field(ge=0.0, le=1.0)
    evidence_confidence: float = Field(ge=0.0, le=1.0)
    review_status: ReviewStatus
    issues: list[str] = Field(default_factory=list)
    quality_score: float = Field(ge=0.0, le=1.0)


class ValidationResult(StructureModel):
    document_id: str
    validations: list[ClauseValidation] = Field(default_factory=list)
    status: Literal["COMPLETED", "PARTIAL"]
    issues: list[str] = Field(default_factory=list)
