from .clause_segmenter import segment_clauses
from .clause_classifier import classify_clauses
from .attribute_extractor import extract_clause_attributes_all
from .relationship_extractor import extract_clause_relationships
from .validation_service import validate_policy_structure
from .hierarchy_builder import build_section_tree
from .page_schema import PDFExtractionResult
from .section_detector import detect_sections
from .section_schema import HierarchicalPolicyStructureResult
from .structure_schema import StructureIssue
from .text_normalizer import normalize_extraction


def analyze_policy_structure(
    extraction: PDFExtractionResult,
) -> HierarchicalPolicyStructureResult:
    normalized_document = normalize_extraction(extraction)
    section_result = detect_sections(normalized_document)
    clauses = segment_clauses(normalized_document, section_result)
    section_tree = build_section_tree(
        normalized_document,
        section_result,
        clauses,
    )

    issues = list(section_tree.issues)
    for page in normalized_document.pages:
        issues.extend(
            StructureIssue(
                page_number=page.page_number,
                severity="WARNING",
                issue_code=reason,
            )
            for reason in page.review_reasons
        )
    if not clauses:
        issues.append(
            StructureIssue(
                severity="WARNING",
                issue_code="NO_CLAUSE_CANDIDATES",
            )
        )

    result = HierarchicalPolicyStructureResult(
        document_id=extraction.document_id,
        normalized_document=normalized_document,
        section_detection=section_result,
        clause_candidates=clauses,
        issues=issues,
        section_tree=section_tree,
    )
    result.classifications = classify_clauses(result)
    result.attributes = extract_clause_attributes_all(result)
    result.relationships = extract_clause_relationships(result)
    result.validation = validate_policy_structure(result)
    return result
