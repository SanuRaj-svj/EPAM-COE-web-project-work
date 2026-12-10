from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from .classification_schema import ClauseClassificationResult
from .attribute_schema import AttributeExtractionResult
from .relationship_schema import RelationshipExtractionResult
from .validation_schema import ValidationResult
from .structure_schema import (
    PolicyStructureResult,
    SourceTextSpan,
    StructureModel,
    StructureIssue,
)


SectionNodeType = Literal[
    "DOCUMENT_TITLE",
    "SECTION",
    "SUBSECTION",
    "DEFINITION_SECTION",
    "ANNEXURE",
    "SCHEDULE",
    "CLAUSE",
    "SUBCLAUSE",
]


class SectionNode(StructureModel):
    node_id: str
    node_type: SectionNodeType
    parent_id: str | None = None
    heading: str = Field(min_length=1)
    numbering: str | None = None
    level: int = Field(ge=1)
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    source_spans: list[SourceTextSpan] = Field(min_length=1)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    review_reasons: list[str] = Field(default_factory=list)
    children: list[SectionNode] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_hierarchy(self):
        if self.page_end < self.page_start:
            raise ValueError("page_end must not precede page_start.")
        if any(child.parent_id != self.node_id for child in self.children):
            raise ValueError("Each child parent_id must match its containing node.")
        return self


class SectionTree(StructureModel):
    document_id: UUID
    roots: list[SectionNode] = Field(default_factory=list)
    issues: list[StructureIssue] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_tree(self):
        node_ids: set[str] = set()

        def visit(node: SectionNode) -> None:
            if node.node_id in node_ids:
                raise ValueError("Section tree node IDs must be unique.")
            node_ids.add(node.node_id)
            for child in node.children:
                if child.parent_id != node.node_id:
                    raise ValueError(
                        "Each child parent_id must match its containing node."
                    )
                visit(child)

        for root in self.roots:
            if root.parent_id is not None:
                raise ValueError("Section tree roots must not have a parent.")
            visit(root)
        return self


class HierarchicalPolicyStructureResult(PolicyStructureResult):
    section_tree: SectionTree
    classifications: ClauseClassificationResult | None = None
    attributes: AttributeExtractionResult | None = None
    relationships: RelationshipExtractionResult | None = None
    validation: ValidationResult | None = None

    @property
    def classification_result(self) -> ClauseClassificationResult | None:
        return self.classifications
