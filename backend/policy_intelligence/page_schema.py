from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


PageStatus = Literal["SUCCESS", "LOW_TEXT", "EMPTY", "FAILED"]
ExtractionStatus = Literal["COMPLETED", "PARTIAL", "FAILED"]
OCRStatus = Literal["SUCCESS", "EMPTY", "LOW_CONFIDENCE", "FAILED", "NOT_CONFIGURED"]


class TextBlock(BaseModel):
    block_number: int = Field(ge=0)
    bbox: tuple[float, float, float, float]
    text: str


class PageExtractionRecord(BaseModel):
    page_number: int = Field(ge=1)
    extraction_method: Literal["PDF_TEXT"] = "PDF_TEXT"
    text: str
    blocks: list[TextBlock] = Field(default_factory=list)
    page_width: float | None = Field(default=None, gt=0)
    page_height: float | None = Field(default=None, gt=0)
    status: PageStatus
    error_code: str | None = None
    ocr_text: str | None = None
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    ocr_provider: str | None = None
    ocr_status: OCRStatus | None = None
    ocr_error_code: str | None = None


class PDFExtractionResult(BaseModel):
    document_id: UUID
    status: ExtractionStatus
    pages: list[PageExtractionRecord]

    def to_intermediate_json(self) -> dict:
        return self.model_dump(mode="json")
