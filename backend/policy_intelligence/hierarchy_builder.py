import re
from collections import defaultdict
from collections.abc import Iterable
from typing import TypeAlias

from .section_schema import SectionNode, SectionTree
from .structure_schema import (
    ClauseCandidateDraft,
    NormalizedPolicyDocument,
    SectionCandidate,
    SectionDetectionResult,
    StructureIssue,
)


_NUMBERING = re.compile(
    r"^(?:section\s+)?(?P<number>\d+(?:\.\d+)*)(?:[.)])?$",
    re.IGNORECASE,
)
_NUMERIC_CLAUSE = re.compile(r"^\d+(?:\.\d+)*(?:[.)])?$")
_ALPHA_MARKER = re.compile(r"^(?:\(?[A-Za-z][.)]|\([A-Za-z0-9ivxlcdm]+\))$")
_ROMAN_PAREN_MARKER = re.compile(r"^\([ivxlcdm]+\)$", re.IGNORECASE)
_TREE_NODE_TYPES = {"CLAUSE", "SUBCLAUSE"}

_SortKey: TypeAlias = tuple[int, int, str]


def _sort_key(node: SectionNode) -> _SortKey:
    span = node.source_spans[0]
    return (
        span.page_number,
        span.normalized_start_offset,
        node.node_id,
    )


def _number_parts(numbering: str | None) -> tuple[str, ...] | None:
    if not numbering:
        return None
    match = _NUMBERING.fullmatch(numbering.strip())
    if not match:
        return None
    return tuple(match.group("number").split("."))


def _candidate_position(
    candidate: SectionCandidate | ClauseCandidateDraft,
) -> _SortKey:
    span = (
        candidate.heading_spans[0]
        if isinstance(candidate, SectionCandidate)
        else candidate.source_spans[0]
    )
    identifier = (
        candidate.section_id
        if isinstance(candidate, SectionCandidate)
        else candidate.candidate_id
    )
    return span.page_number, span.normalized_start_offset, identifier


def _numbered_section_contains_clause(
    section: SectionCandidate,
    clause: ClauseCandidateDraft,
) -> bool:
    if section.node_type == "DEFINITION_SECTION":
        return True
    if "NUMBERED_HEADING_MAY_BE_CLAUSE" not in section.review_reasons:
        return True
    section_parts = _number_parts(section.numbering)
    clause_parts = _number_parts(clause.clause_number)
    if clause_parts is None:
        return True
    return bool(
        section_parts
        and len(section_parts) < len(clause_parts)
        and clause_parts[:len(section_parts)] == section_parts
    )


def _duplicate_heading_clauses(
    sections: Iterable[SectionCandidate],
    clauses: Iterable[ClauseCandidateDraft],
) -> dict[str, str]:
    clause_by_position = {
        (
            clause.source_spans[0].page_number,
            clause.source_spans[0].normalized_start_offset,
        ): clause.candidate_id
        for clause in clauses
        if clause.clause_number
    }
    return {
        section.section_id: clause_by_position[
            (
                section.heading_spans[0].page_number,
                section.heading_spans[0].normalized_start_offset,
            )
        ]
        for section in sections
        if section.node_type != "DEFINITION_SECTION"
        and (section.level == 1 or section.level >= 3)
        if "NUMBERED_HEADING_MAY_BE_CLAUSE" in section.review_reasons
        and (
            section.heading_spans[0].page_number,
            section.heading_spans[0].normalized_start_offset,
        )
        in clause_by_position
    }


def _section_heading_clause_ids(
    sections: Iterable[SectionCandidate],
    clauses: Iterable[ClauseCandidateDraft],
) -> set[str]:
    clause_by_position = {
        (
            clause.source_spans[0].page_number,
            clause.source_spans[0].normalized_start_offset,
        ): clause.candidate_id
        for clause in clauses
        if clause.clause_number
    }
    return {
        clause_by_position[position]
        for section in sections
        if (
            section.level == 2
            or section.node_type == "DEFINITION_SECTION"
        )
        and "NUMBERED_HEADING_MAY_BE_CLAUSE" in section.review_reasons
        for position in [
            (
                section.heading_spans[0].page_number,
                section.heading_spans[0].normalized_start_offset,
            )
        ]
        if position in clause_by_position
    }


def _clause_node(
    clause: ClauseCandidateDraft,
    *,
    additional_review_reasons: Iterable[str] = (),
) -> SectionNode:
    return SectionNode(
        node_id=clause.candidate_id,
        node_type="CLAUSE",
        heading=clause.normalized_text,
        numbering=clause.clause_number,
        level=1,
        page_start=clause.page_start,
        page_end=clause.page_end,
        source_spans=clause.source_spans,
        review_reasons=sorted(
            set(clause.review_reasons)
            | set(additional_review_reasons)
            | {"CLAUSE_CANDIDATE_REQUIRES_REVIEW"}
        ),
    )


def _section_node(
    section: SectionCandidate,
    *,
    node_id: str,
    parent_id: str | None,
) -> SectionNode:
    return SectionNode(
        node_id=node_id,
        node_type=section.node_type,
        parent_id=parent_id,
        heading=section.heading,
        numbering=section.numbering,
        level=section.level,
        page_start=section.page_start,
        page_end=section.page_end,
        source_spans=section.heading_spans,
        confidence=section.confidence,
        review_reasons=section.review_reasons,
    )


def _section_parent_for_clause(
    clause: ClauseCandidateDraft,
    sections: list[SectionCandidate],
    candidate_node_ids: dict[str, str],
) -> str | None:
    if clause.section_id:
        resolved = candidate_node_ids.get(clause.section_id)
        if resolved and resolved != clause.candidate_id:
            return resolved

    clause_position = _candidate_position(clause)
    eligible = [
        section
        for section in sections
        if section.node_type != "DOCUMENT_TITLE"
        and candidate_node_ids.get(section.section_id) == section.section_id
        and candidate_node_ids.get(section.section_id) != clause.candidate_id
        and section.page_start <= clause.page_start <= section.page_end
        and _candidate_position(section) <= clause_position
        and _numbered_section_contains_clause(section, clause)
    ]
    if not eligible:
        return None
    parent = max(
        eligible,
        key=lambda section: (
            section.level,
            _candidate_position(section),
        ),
    )
    return candidate_node_ids.get(parent.section_id)


def _enclosing_scope_id(
    node: SectionNode | None,
    nodes: dict[str, SectionNode],
) -> str | None:
    while node is not None and node.node_type in _TREE_NODE_TYPES:
        node = nodes.get(node.parent_id) if node.parent_id else None
    return node.node_id if node else None


def _numeric_parent(
    clause: ClauseCandidateDraft,
    numeric_nodes: dict[tuple[str, ...], list[SectionNode]],
) -> SectionNode | None:
    parts = _number_parts(clause.clause_number)
    if parts is None:
        return None
    prefixes = [
        parts[:length]
        for length in range(len(parts) - 1, 0, -1)
    ]
    for prefix in prefixes:
        candidates = numeric_nodes.get(prefix, [])
        earlier = [
            node
            for node in candidates
            if _sort_key(node) < _candidate_position(clause)
        ]
        if earlier:
            return max(earlier, key=_sort_key)
    return None


def _marker_depth(numbering: str | None, numeric_depth: int) -> int | None:
    if not numbering:
        return None
    if _NUMERIC_CLAUSE.fullmatch(numbering):
        parts = _number_parts(numbering)
        return len(parts) if parts else None
    if not _ALPHA_MARKER.fullmatch(numbering):
        return None
    if _ROMAN_PAREN_MARKER.fullmatch(numbering):
        return numeric_depth + 2
    return numeric_depth + 1


def _attach(
    parent: SectionNode | None,
    child: SectionNode,
) -> None:
    if parent is not None:
        child.parent_id = parent.node_id
        parent.children.append(child)


def _assign_levels(node: SectionNode, level: int) -> None:
    node.level = level
    for child in node.children:
        _assign_levels(child, level + 1)


def build_section_tree(
    document: NormalizedPolicyDocument,
    section_detection: SectionDetectionResult,
    clauses: list[ClauseCandidateDraft],
) -> SectionTree:
    if document.document_id != section_detection.document_id:
        raise ValueError("Section and normalized document IDs do not match.")

    sections = sorted(section_detection.sections, key=_candidate_position)
    clauses = sorted(clauses, key=_candidate_position)
    duplicate_sections = _duplicate_heading_clauses(sections, clauses)
    section_heading_clause_ids = _section_heading_clause_ids(sections, clauses)
    review_reasons_by_clause: dict[str, set[str]] = defaultdict(set)
    for section in sections:
        clause_id = duplicate_sections.get(section.section_id)
        if clause_id:
            review_reasons_by_clause[clause_id].update(
                section.review_reasons
            )
    clauses = [
        clause
        for clause in clauses
        if clause.candidate_id not in section_heading_clause_ids
    ]
    candidate_node_ids = {
        section.section_id: duplicate_sections.get(
            section.section_id,
            section.section_id,
        )
        for section in sections
    }

    nodes: dict[str, SectionNode] = {}
    for section in sections:
        if section.section_id in duplicate_sections:
            continue
        parent_id = candidate_node_ids.get(section.parent_section_id)
        nodes[section.section_id] = _section_node(
            section,
            node_id=section.section_id,
            parent_id=parent_id,
        )
    for clause in clauses:
        nodes[clause.candidate_id] = _clause_node(
            clause,
            additional_review_reasons=review_reasons_by_clause[
                clause.candidate_id
            ],
        )

    roots: list[SectionNode] = []
    for section in sections:
        node_id = candidate_node_ids[section.section_id]
        if node_id != section.section_id:
            continue
        node = nodes[node_id]
        parent_id = candidate_node_ids.get(section.parent_section_id)
        parent = nodes.get(parent_id) if parent_id != node_id else None
        if parent:
            _attach(parent, node)
        else:
            node.parent_id = None
            roots.append(node)

    numeric_nodes: dict[tuple[str, ...], list[SectionNode]] = defaultdict(list)
    for section in sections:
        node = nodes.get(candidate_node_ids[section.section_id])
        parts = _number_parts(section.numbering)
        if node is not None and parts:
            numeric_nodes[parts].append(node)

    last_nodes_by_depth: dict[int, SectionNode] = {}
    current_numeric_node: SectionNode | None = None
    current_numeric_depth = 0
    issues = list(section_detection.issues)
    current_scope_id: str | None = None

    for clause in clauses:
        node = nodes[clause.candidate_id]
        if node.parent_id is not None:
            continue

        section_parent_id = _section_parent_for_clause(
            clause,
            sections,
            candidate_node_ids,
        )
        section_parent = (
            nodes.get(section_parent_id) if section_parent_id else None
        )
        scope_id = _enclosing_scope_id(section_parent, nodes)
        if scope_id != current_scope_id:
            current_numeric_node = None
            current_numeric_depth = 0
            last_nodes_by_depth.clear()
            current_scope_id = scope_id

        numeric_parent = _numeric_parent(clause, numeric_nodes)
        if (
            numeric_parent is not None
            and _enclosing_scope_id(numeric_parent, nodes) == scope_id
        ):
            parent = numeric_parent
        elif _ALPHA_MARKER.fullmatch(clause.clause_number or ""):
            marker_depth = _marker_depth(
                clause.clause_number,
                current_numeric_depth,
            )
            parent = (
                last_nodes_by_depth.get(marker_depth - 1)
                if marker_depth and marker_depth > 1
                else None
            ) or current_numeric_node or section_parent
        else:
            parent = section_parent

        if parent is None:
            node.review_reasons = sorted(
                set(node.review_reasons)
                | {"CLAUSE_PARENT_REQUIRES_REVIEW"}
            )
            issues.append(
                StructureIssue(
                    page_number=clause.page_start,
                    severity="WARNING",
                    issue_code="CLAUSE_PARENT_UNRESOLVED",
                )
            )
        node.node_type = (
            "SUBCLAUSE"
            if parent is not None and parent.node_type in _TREE_NODE_TYPES
            else "CLAUSE"
        )
        _attach(parent, node)
        if parent is None:
            roots.append(node)

        marker_depth = _marker_depth(
            clause.clause_number,
            current_numeric_depth,
        )
        if clause.clause_number and _NUMERIC_CLAUSE.fullmatch(clause.clause_number):
            current_numeric_node = node
            current_numeric_depth = marker_depth or 1
            last_nodes_by_depth = {
                depth: ancestor
                for depth, ancestor in last_nodes_by_depth.items()
                if depth < current_numeric_depth
            }
            last_nodes_by_depth[current_numeric_depth] = node
        elif marker_depth is not None:
            last_nodes_by_depth[marker_depth] = node
            for depth in [
                depth
                for depth in last_nodes_by_depth
                if depth > marker_depth
            ]:
                del last_nodes_by_depth[depth]
        else:
            current_numeric_node = None
            current_numeric_depth = 0
            last_nodes_by_depth.clear()

    document_titles = [
        node
        for node in roots
        if node.node_type == "DOCUMENT_TITLE"
    ]
    if document_titles:
        title = document_titles[0]
        for root in list(roots):
            if root is title:
                continue
            _attach(title, root)
            roots.remove(root)
        if title.children:
            title.page_end = max(
                title.page_end,
                *(child.page_end for child in title.children),
            )
        roots = [title] + [
            root for root in roots if root.node_type == "DOCUMENT_TITLE" and root is not title
        ]

    def sort_children(node: SectionNode) -> None:
        node.children.sort(key=_sort_key)
        for child in node.children:
            sort_children(child)

    roots.sort(key=_sort_key)
    for root in roots:
        sort_children(root)
        _assign_levels(root, 1)

    return SectionTree(
        document_id=document.document_id,
        roots=roots,
        issues=issues,
    )
