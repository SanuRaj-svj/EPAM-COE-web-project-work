from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from .models import (
    ClauseAttribute,
    ClauseEvidence,
    ClauseRelationshipRecord,
    DocumentPage,
    ExtractionJob,
    InsuranceProduct,
    Insurer,
    PolicyClause,
    PolicySection,
    PolicyVersion,
)


class PolicyPersistenceError(Exception):
    pass


def persist_policy_structure(document, structure, *, extraction=None) -> dict:
    """
    Persist one immutable extraction result transactionally.

    A completed extraction job is idempotent. Reprocessing creates a new attempt
    only if no completed job exists.
    """
    existing_job = document.extraction_jobs.order_by("-created_at").first()
    if existing_job and document.persisted_clauses.exists():
        classification_by_id = {}
        if structure.classifications:
            classification_by_id = {
                item.candidate_id: item
                for item in structure.classifications.classifications
            }
        attribute_by_id = {}
        if structure.attributes:
            attribute_by_id = {
                item.candidate_id: item
                for item in structure.attributes.extractions
            }

        with transaction.atomic():
            for clause in document.persisted_clauses.select_related("attributes"):
                classification = classification_by_id.get(clause.candidate_id)
                if classification:
                    clause.primary_category = classification.primary_category
                    clause.classification_confidence = classification.confidence
                    clause.review_status = (
                        "NEEDS_REVIEW"
                        if classification.review_required
                        else "PENDING"
                    )
                    clause.save(
                        update_fields=[
                            "primary_category",
                            "classification_confidence",
                            "review_status",
                        ]
                    )

                attribute = attribute_by_id.get(clause.candidate_id)
                if attribute:
                    ClauseAttribute.objects.update_or_create(
                        clause=clause,
                        defaults={
                            "attributes": attribute.attributes.model_dump(
                                mode="json"
                            )
                        },
                    )

            clause_map = {
                clause.candidate_id: clause
                for clause in document.persisted_clauses.all()
            }
            if structure.relationships:
                document.persisted_relationships.all().delete()
                for relationship in structure.relationships.relationships:
                    source = clause_map.get(relationship.source_clause_id)
                    if source is None:
                        continue
                    ClauseRelationshipRecord.objects.update_or_create(
                        document=document,
                        relationship_key=relationship.relationship_id,
                        defaults={
                            "source_clause": source,
                            "target_clause": clause_map.get(
                                relationship.target_clause_id
                            ),
                            "relationship_type": relationship.relationship_type,
                            "target_reference": relationship.target_reference or "",
                            "evidence_excerpt": relationship.evidence_excerpt,
                            "resolved": relationship.resolved,
                            "confidence": relationship.confidence,
                            "review_required": relationship.review_required,
                        },
                    )

        return {
            "status": "ALREADY_PERSISTED",
            "job_id": existing_job.id,
            "clause_count": document.persisted_clauses.count(),
            "attribute_count": ClauseAttribute.objects.filter(
                clause__document=document
            ).count(),
            "relationship_count": document.persisted_relationships.count(),
        }
    if document.persisted_clauses.exists():
        raise PolicyPersistenceError(
            "A partial or failed extraction already has persisted clauses. "
            "Use a new processing job instead of overwriting extracted clauses."
        )

    with transaction.atomic():
        max_attempt = (
            document.extraction_jobs.order_by("-attempt")
            .values_list("attempt", flat=True)
            .first()
        )
        attempt = (max_attempt or 0) + 1
        job = ExtractionJob.objects.create(
            document=document,
            status=ExtractionJob.Status.PROCESSING,
            attempt=attempt,
            started_at=timezone.now(),
        )

        insurer, _ = Insurer.objects.get_or_create(
            name=document.insurer_name,
        )
        product, _ = InsuranceProduct.objects.get_or_create(
            insurer=insurer,
            name=document.product_name,
        )
        try:
            policy_version, _ = PolicyVersion.objects.get_or_create(
                product=product,
                version=document.policy_version,
                effective_from=document.effective_from,
                source_document=document,
                defaults={
                    "effective_to": document.effective_to,
                    "immutable": True,
                },
            )
        except Exception as exc:
            raise PolicyPersistenceError(
                "The policy version could not be persisted consistently."
            ) from exc

        DocumentPage.objects.filter(document=document).delete()
        persisted_pages: dict[int, DocumentPage] = {}
        normalized = structure.normalized_document
        for page in normalized.pages:
            persisted_pages[page.page_number] = DocumentPage.objects.create(
                document=document,
                page_number=page.page_number,
                source_kind=page.source_kind,
                raw_text=page.raw_text,
                normalized_text=page.normalized_text,
                extraction_status=page.extraction_status,
                ocr_confidence=(
                    getattr(page, "ocr_confidence", None)
                ),
            )

        section_map: dict[str, PolicySection] = {}
        section_candidates = structure.section_detection.sections
        for section in section_candidates:
            parent = (
                section_map.get(section.parent_section_id)
                if section.parent_section_id
                else None
            )
            persisted = PolicySection.objects.create(
                document=document,
                section_key=section.section_id,
                parent=parent,
                node_type=section.node_type,
                heading=section.heading,
                numbering=section.numbering or "",
                level=section.level,
                page_start=section.page_start,
                page_end=section.page_end,
                confidence=section.confidence,
            )
            section_map[section.section_id] = persisted

        classification_by_id = {}
        if structure.classifications:
            classification_by_id = {
                item.candidate_id: item
                for item in structure.classifications.classifications
            }
        attribute_by_id = {}
        if structure.attributes:
            attribute_by_id = {
                item.candidate_id: item
                for item in structure.attributes.extractions
            }

        clause_map: dict[str, PolicyClause] = {}
        for candidate in structure.clause_candidates:
            classification = classification_by_id.get(candidate.candidate_id)
            clause = PolicyClause.objects.create(
                document=document,
                section=section_map.get(candidate.section_id),
                candidate_id=candidate.candidate_id,
                clause_number=candidate.clause_number or "",
                exact_text=candidate.original_text,
                normalized_text=candidate.normalized_text,
                page_start=candidate.page_start,
                page_end=candidate.page_end,
                primary_category=(
                    classification.primary_category
                    if classification
                    else ""
                ),
                classification_confidence=(
                    classification.confidence
                    if classification
                    else None
                ),
                review_status="NEEDS_REVIEW"
                if candidate.review_required
                else "PENDING",
            )
            clause_map[candidate.candidate_id] = clause

            for span in candidate.source_spans:
                ClauseEvidence.objects.create(
                    clause=clause,
                    page_number=span.page_number,
                    source_kind=span.source_kind,
                    start_offset=span.start_offset,
                    end_offset=span.end_offset,
                    excerpt=span.excerpt,
                )

            attribute = attribute_by_id.get(candidate.candidate_id)
            if attribute:
                ClauseAttribute.objects.create(
                    clause=clause,
                    attributes=attribute.attributes.model_dump(mode="json"),
                )

        if structure.relationships:
            for relationship in structure.relationships.relationships:
                source = clause_map.get(relationship.source_clause_id)
                if source is None:
                    continue
                target = clause_map.get(relationship.target_clause_id)
                ClauseRelationshipRecord.objects.create(
                    document=document,
                    relationship_key=relationship.relationship_id,
                    source_clause=source,
                    target_clause=target,
                    relationship_type=relationship.relationship_type,
                    target_reference=relationship.target_reference or "",
                    evidence_excerpt=relationship.evidence_excerpt,
                    resolved=relationship.resolved,
                    confidence=relationship.confidence,
                    review_required=relationship.review_required,
                )

        job.status = (
            ExtractionJob.Status.PARTIAL
            if structure.issues
            else ExtractionJob.Status.COMPLETED
        )
        job.completed_at = timezone.now()
        job.result = {
            "document_id": str(document.id),
            "candidate_count": len(structure.clause_candidates),
            "relationship_count": (
                len(structure.relationships.relationships)
                if structure.relationships
                else 0
            ),
        }
        job.save(
            update_fields=[
                "status",
                "completed_at",
                "result",
            ]
        )

    return {
        "status": "PERSISTED",
        "job_id": job.id,
        "clause_count": len(clause_map),
        "policy_version_id": str(policy_version.id),
    }
