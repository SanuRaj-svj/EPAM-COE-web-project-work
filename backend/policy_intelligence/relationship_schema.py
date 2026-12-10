from typing import Literal

from pydantic import Field

from .structure_schema import SourceTextSpan, StructureModel


RelationshipType = Literal[
    "EXCEPTION_TO",
    "CONDITION_OF",
    "DEFINES",
    "REFERS_TO",
    "SUPERSEDES",
    "CONFLICTS_WITH",
    "RELATED_TO",
]


class ClauseRelationship(StructureModel):
    relationship_id: str
    document_id: str
    source_clause_id: str
    target_clause_id: str | None = None
    target_reference: str | None = None
    relationship_type: RelationshipType
    evidence_excerpt: str = Field(min_length=1)
    source_spans: list[SourceTextSpan] = Field(min_length=1)
    resolved: bool
    confidence: float = Field(ge=0.0, le=1.0)
    review_required: bool = False
    review_reasons: list[str] = Field(default_factory=list)


class RelationshipExtractionResult(StructureModel):
    document_id: str
    relationships: list[ClauseRelationship] = Field(default_factory=list)
    unresolved_references: list[str] = Field(default_factory=list)
    status: Literal["COMPLETED", "PARTIAL"]
    issues: list[str] = Field(default_factory=list)
