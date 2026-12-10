from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


BoundingBox = tuple[float, float, float, float]
LayoutStatus = Literal["COMPLETED", "PARTIAL", "FAILED"]
TableStatus = Literal["COMPLETED", "PARTIAL", "FAILED"]


class PageLayoutAnalysis(BaseModel):
    page_number: int = Field(ge=1)
    page_width: float = Field(gt=0)
    page_height: float = Field(gt=0)
    text_block_count: int = Field(ge=0)
    parallel_text_regions: int = Field(ge=0)
    ambiguous: bool = False
    observations: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


class DocumentLayoutAnalysis(BaseModel):
    document_id: UUID
    status: LayoutStatus
    page_count: int = Field(ge=0)
    pages: list[PageLayoutAnalysis] = Field(default_factory=list)
    error_code: str | None = None


class TableCell(BaseModel):
    page_number: int = Field(ge=1)
    row_index: int = Field(ge=0)
    column_index: int = Field(ge=0)
    text: str
    bbox: BoundingBox | None = None


class TableFragment(BaseModel):
    page_number: int = Field(ge=1)
    bbox: BoundingBox
    coordinate_system: Literal["PDF_POINTS_TOP_LEFT"] = "PDF_POINTS_TOP_LEFT"
    page_height: float = Field(gt=0)
    cells: list[list[TableCell]]


class PolicyTable(BaseModel):
    table_id: str
    document_id: UUID | None = None
    page_number: int = Field(ge=1)
    page_numbers: list[int] = Field(min_length=1)
    column_count: int = Field(ge=1)
    headers: list[str]
    rows: list[list[str]]
    fragments: list[TableFragment] = Field(min_length=1)
    header_inference_confident: bool
    continuation_detected: bool = False
    ambiguous: bool = False
    ambiguity_reasons: list[str] = Field(default_factory=list)


class TableExtractionIssue(BaseModel):
    page_number: int | None = Field(default=None, ge=1)
    table_number: int | None = Field(default=None, ge=1)
    severity: Literal["WARNING", "ERROR"]
    error_code: str


class TableExtractionResult(BaseModel):
    document_id: UUID | None = None
    status: TableStatus
    page_count: int = Field(ge=0)
    analyzed_page_numbers: list[int]
    tables: list[PolicyTable] = Field(default_factory=list)
    issues: list[TableExtractionIssue] = Field(default_factory=list)
    error_code: str | None = None
