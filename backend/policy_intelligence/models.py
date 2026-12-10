import uuid

from django.db import models


class PolicyDocument(models.Model):
    class Status(models.TextChoices):
        UPLOADED = "UPLOADED", "Uploaded"
        REGISTERED = "REGISTERED", "Registered"
        PROCESSING = "PROCESSING", "Processing"
        COMPLETED = "COMPLETED", "Completed"
        PARTIAL = "PARTIAL", "Partially completed"
        FAILED = "FAILED", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    insurer_name = models.CharField(max_length=200)
    product_name = models.CharField(max_length=200)
    policy_version = models.CharField(max_length=100, blank=True)
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    original_filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100, default="application/pdf")
    file_size_bytes = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64, unique=True)
    storage_key = models.CharField(max_length=255, unique=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.UPLOADED,
    )
    page_count = models.PositiveIntegerField(null=True, blank=True)
    extraction_result = models.JSONField(null=True, blank=True)
    extraction_error = models.CharField(max_length=100, blank=True)
    extracted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "policy_documents"
        ordering = ["-created_at", "id"]

    def __str__(self):
        return f"{self.insurer_name} / {self.product_name} ({self.id})"


class ClauseReviewRecord(models.Model):
    class ReviewStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        NEEDS_REVIEW = "NEEDS_REVIEW", "Needs review"

    document = models.ForeignKey(
        PolicyDocument,
        on_delete=models.CASCADE,
        related_name="clause_reviews",
    )
    candidate_id = models.CharField(max_length=100)
    status = models.CharField(
        max_length=16,
        choices=ReviewStatus.choices,
        default=ReviewStatus.PENDING,
    )
    reason = models.CharField(max_length=500, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "policy_clause_reviews"
        constraints = [
            models.UniqueConstraint(
                fields=["document", "candidate_id"],
                name="uniq_policy_clause_review_document_candidate",
            )
        ]


class ClauseReviewAudit(models.Model):
    document = models.ForeignKey(
        PolicyDocument,
        on_delete=models.CASCADE,
        related_name="clause_review_audits",
    )
    candidate_id = models.CharField(max_length=100)
    reviewer = models.CharField(max_length=200)
    previous_status = models.CharField(max_length=16)
    new_status = models.CharField(max_length=16)
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "policy_clause_review_audits"
        ordering = ["-created_at", "-id"]


class Insurer(models.Model):
    name = models.CharField(max_length=200, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "policy_insurers"
        ordering = ["name"]


class InsuranceProduct(models.Model):
    insurer = models.ForeignKey(
        Insurer,
        on_delete=models.PROTECT,
        related_name="products",
    )
    name = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "policy_insurance_products"
        constraints = [
            models.UniqueConstraint(
                fields=["insurer", "name"],
                name="uniq_policy_insurer_product",
            )
        ]
        ordering = ["name"]


class PolicyVersion(models.Model):
    product = models.ForeignKey(
        InsuranceProduct,
        on_delete=models.PROTECT,
        related_name="versions",
    )
    version = models.CharField(max_length=100, blank=True)
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    source_document = models.OneToOneField(
        "PolicyDocument",
        on_delete=models.PROTECT,
        related_name="policy_version_record",
    )
    immutable = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "policy_versions"
        constraints = [
            models.UniqueConstraint(
                fields=["product", "version", "effective_from"],
                name="uniq_policy_product_version_effective",
            )
        ]


class DocumentPage(models.Model):
    document = models.ForeignKey(
        PolicyDocument,
        on_delete=models.CASCADE,
        related_name="persisted_pages",
    )
    page_number = models.PositiveIntegerField()
    source_kind = models.CharField(max_length=16)
    raw_text = models.TextField(blank=True)
    normalized_text = models.TextField(blank=True)
    extraction_status = models.CharField(max_length=16)
    ocr_confidence = models.FloatField(null=True, blank=True)

    class Meta:
        db_table = "policy_document_pages"
        constraints = [
            models.UniqueConstraint(
                fields=["document", "page_number"],
                name="uniq_policy_document_page",
            )
        ]
        ordering = ["page_number"]


class PolicySection(models.Model):
    document = models.ForeignKey(
        PolicyDocument,
        on_delete=models.CASCADE,
        related_name="persisted_sections",
    )
    section_key = models.CharField(max_length=100)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="children",
    )
    node_type = models.CharField(max_length=32)
    heading = models.CharField(max_length=500)
    numbering = models.CharField(max_length=100, blank=True)
    level = models.PositiveIntegerField()
    page_start = models.PositiveIntegerField()
    page_end = models.PositiveIntegerField()
    confidence = models.FloatField(null=True, blank=True)

    class Meta:
        db_table = "policy_sections"
        constraints = [
            models.UniqueConstraint(
                fields=["document", "section_key"],
                name="uniq_policy_document_section",
            )
        ]


class PolicyClause(models.Model):
    document = models.ForeignKey(
        PolicyDocument,
        on_delete=models.CASCADE,
        related_name="persisted_clauses",
    )
    section = models.ForeignKey(
        PolicySection,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="clauses",
    )
    candidate_id = models.CharField(max_length=100)
    clause_number = models.CharField(max_length=100, blank=True)
    exact_text = models.TextField()
    normalized_text = models.TextField()
    page_start = models.PositiveIntegerField()
    page_end = models.PositiveIntegerField()
    primary_category = models.CharField(max_length=32, blank=True)
    classification_confidence = models.FloatField(null=True, blank=True)
    review_status = models.CharField(
        max_length=16,
        default="PENDING",
    )

    class Meta:
        db_table = "policy_clauses"
        constraints = [
            models.UniqueConstraint(
                fields=["document", "candidate_id"],
                name="uniq_policy_document_clause",
            )
        ]
        indexes = [
            models.Index(fields=["document", "primary_category"]),
            models.Index(fields=["document", "review_status"]),
        ]


class ClauseEvidence(models.Model):
    clause = models.ForeignKey(
        PolicyClause,
        on_delete=models.CASCADE,
        related_name="evidence",
    )
    page_number = models.PositiveIntegerField()
    source_kind = models.CharField(max_length=16)
    start_offset = models.PositiveIntegerField()
    end_offset = models.PositiveIntegerField()
    excerpt = models.TextField()

    class Meta:
        db_table = "policy_clause_evidence"
        indexes = [
            models.Index(fields=["clause", "page_number"]),
        ]


class ClauseAttribute(models.Model):
    clause = models.OneToOneField(
        PolicyClause,
        on_delete=models.CASCADE,
        related_name="attributes",
    )
    attributes = models.JSONField(default=dict)

    class Meta:
        db_table = "policy_clause_attributes"


class ClauseRelationshipRecord(models.Model):
    document = models.ForeignKey(
        PolicyDocument,
        on_delete=models.CASCADE,
        related_name="persisted_relationships",
    )
    relationship_key = models.CharField(max_length=100)
    source_clause = models.ForeignKey(
        PolicyClause,
        on_delete=models.CASCADE,
        related_name="outgoing_relationships",
    )
    target_clause = models.ForeignKey(
        PolicyClause,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="incoming_relationships",
    )
    relationship_type = models.CharField(max_length=32)
    target_reference = models.CharField(max_length=500, blank=True)
    evidence_excerpt = models.TextField()
    resolved = models.BooleanField(default=False)
    confidence = models.FloatField()
    review_required = models.BooleanField(default=True)

    class Meta:
        db_table = "policy_clause_relationships"
        constraints = [
            models.UniqueConstraint(
                fields=["document", "relationship_key"],
                name="uniq_policy_document_relationship",
            )
        ]


class ExtractionJob(models.Model):
    class Status(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        PROCESSING = "PROCESSING", "Processing"
        COMPLETED = "COMPLETED", "Completed"
        PARTIAL = "PARTIAL", "Partially completed"
        FAILED = "FAILED", "Failed"

    document = models.ForeignKey(
        PolicyDocument,
        on_delete=models.CASCADE,
        related_name="extraction_jobs",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.QUEUED,
    )
    attempt = models.PositiveIntegerField(default=1)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    error_code = models.CharField(max_length=100, blank=True)
    result = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "policy_extraction_jobs"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["document", "attempt"],
                name="uniq_policy_document_extraction_attempt",
            )
        ]


class ReviewHistory(models.Model):
    document = models.ForeignKey(
        PolicyDocument,
        on_delete=models.CASCADE,
        related_name="review_history",
    )
    clause = models.ForeignKey(
        PolicyClause,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="review_history",
    )
    candidate_id = models.CharField(max_length=100)
    reviewer = models.CharField(max_length=200)
    previous_status = models.CharField(max_length=16)
    new_status = models.CharField(max_length=16)
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "policy_review_history"
        ordering = ["-created_at", "-id"]
