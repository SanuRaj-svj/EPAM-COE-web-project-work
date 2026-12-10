from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .page_schema import PageStatus


class StructureModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OffsetMapSegment(StructureModel):
    normalized_start: int = Field(ge=0)
    normalized_end: int = Field(gt=0)
    source_start: int = Field(ge=0)
    source_end: int = Field(gt=0)


class StructureIssue(StructureModel):
    page_number: int | None = Field(default=None, ge=1)
    severity: Literal["WARNING", "ERROR"]
    issue_code: str


class NormalizedTextBlock(StructureModel):
    page_number: int = Field(ge=1)
    block_number: int = Field(ge=0)
    source_kind: Literal["PDF_TEXT"] = "PDF_TEXT"
    raw_text: str
    normalized_text: str
    start_offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, gt=0)
    bbox: tuple[float, float, float, float] | None = None
    offset_map: list[OffsetMapSegment] = Field(default_factory=list)
    removed_from_page: bool = False
    removal_reason: Literal["REPEATED_HEADER", "REPEATED_FOOTER"] | None = None
    review_reasons: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_source_offsets(self):
        if (self.start_offset is None) != (self.end_offset is None):
            raise ValueError("Block source offsets must both be set or both be null.")
        if (
            self.start_offset is not None
            and self.end_offset is not None
            and self.end_offset <= self.start_offset
        ):
            raise ValueError("Block end_offset must follow start_offset.")
        return self


class RepeatedBlockOccurrence(StructureModel):
    page_number: int = Field(ge=1)
    block_number: int = Field(ge=0)
    start_offset: int = Field(ge=0)
    end_offset: int = Field(gt=0)


class RepeatedPageElement(StructureModel):
    region: Literal["HEADER", "FOOTER"]
    text_fingerprint: str
    occurrences: list[RepeatedBlockOccurrence] = Field(min_length=2)
    confidence: float = Field(ge=0.0, le=1.0)
    removed_from_pages: list[int] = Field(default_factory=list)


class NormalizedPageText(StructureModel):
    document_id: UUID
    page_number: int = Field(ge=1)
    source_kind: Literal["PDF_TEXT", "OCR"]
    raw_text: str
    normalized_text: str
    start_offset: int = Field(default=0, ge=0)
    end_offset: int = Field(ge=0)
    native_raw_text: str | None = None
    blocks: list[NormalizedTextBlock] = Field(default_factory=list)
    offset_map: list[OffsetMapSegment] = Field(default_factory=list)
    extraction_status: PageStatus
    page_width: float | None = Field(default=None, gt=0)
    page_height: float | None = Field(default=None, gt=0)
    removed_repeated_block_numbers: list[int] = Field(default_factory=list)
    review_reasons: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_page_offsets(self):
        if self.start_offset != 0 or self.end_offset != len(self.raw_text):
            raise ValueError("Page offsets must span its complete raw_text.")
        return self

    @property
    def source_text(self) -> str:
        return self.raw_text


class NormalizedPolicyDocument(StructureModel):
    document_id: UUID
    pages: list[NormalizedPageText]
    repeated_page_elements: list[RepeatedPageElement] = Field(default_factory=list)
    issues: list[StructureIssue] = Field(default_factory=list)


class SourceTextSpan(StructureModel):
    page_number: int = Field(ge=1)
    source_kind: Literal["PDF_TEXT", "OCR"]
    start_offset: int = Field(ge=0)
    end_offset: int = Field(gt=0)
    normalized_start_offset: int = Field(ge=0)
    normalized_end_offset: int = Field(gt=0)
    excerpt: str = Field(min_length=1)


class SectionCandidate(StructureModel):
    section_id: str
    parent_section_id: str | None = None
    node_type: Literal[
        "DOCUMENT_TITLE",
        "SECTION",
        "SUBSECTION",
        "DEFINITION_SECTION",
        "ANNEXURE",
        "SCHEDULE",
    ] = "SECTION"
    heading: str = Field(min_length=1)
    numbering: str | None = None
    level: int = Field(ge=1)
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    confidence: float = Field(ge=0.0, le=1.0)
    heading_spans: list[SourceTextSpan] = Field(min_length=1)
    review_reasons: list[str] = Field(default_factory=list)


class SectionDetectionResult(StructureModel):
    document_id: UUID
    sections: list[SectionCandidate] = Field(default_factory=list)
    issues: list[StructureIssue] = Field(default_factory=list)


class ClauseCandidateDraft(StructureModel):
    candidate_id: str
    section_id: str | None = None
    clause_number: str | None = None
    normalized_text: str = Field(min_length=1)
    source_spans: list[SourceTextSpan] = Field(min_length=1)
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    review_required: bool = True
    review_reasons: list[str] = Field(default_factory=list)

    @property
    def original_text(self) -> str:
        return "\n".join(span.excerpt for span in self.source_spans)


class PolicyStructureResult(StructureModel):
    document_id: UUID
    normalized_document: NormalizedPolicyDocument
    section_detection: SectionDetectionResult
    clause_candidates: list[ClauseCandidateDraft] = Field(default_factory=list)
    issues: list[StructureIssue] = Field(default_factory=list)
