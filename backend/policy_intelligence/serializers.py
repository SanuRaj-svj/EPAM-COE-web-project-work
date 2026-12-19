from django.db.models import Count
from rest_framework import serializers

from .models import (
    ClauseEvidence,
    ClauseReviewAudit,
    ClauseReviewRecord,
    InsuranceProduct,
    PolicyClause,
    PolicyDocument,
    PolicyVersion,
)


class PolicyDocumentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    insurer_name = serializers.CharField(max_length=200, trim_whitespace=True)
    product_name = serializers.CharField(max_length=200, trim_whitespace=True)
    policy_version = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        trim_whitespace=True,
    )
    effective_from = serializers.DateField(required=False, allow_null=True)
    effective_to = serializers.DateField(required=False, allow_null=True)

    def validate(self, attrs):
        effective_from = attrs.get("effective_from")
        effective_to = attrs.get("effective_to")
        if effective_from and effective_to and effective_to < effective_from:
            raise serializers.ValidationError(
                {"effective_to": "effective_to must not be earlier than effective_from."}
            )
        return attrs


class PolicyDocumentMetadataSerializer(serializers.ModelSerializer):
    document_id = serializers.UUIDField(source="id", read_only=True)

    class Meta:
        model = PolicyDocument
        fields = [
            "document_id",
            "insurer_name",
            "product_name",
            "policy_version",
            "effective_from",
            "effective_to",
            "original_filename",
            "content_type",
            "file_size_bytes",
            "sha256",
            "status",
            "page_count",
            "extracted_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PolicyDocumentOverviewSerializer(serializers.ModelSerializer):
    document_id = serializers.UUIDField(source="id", read_only=True)
    clause_counts = serializers.SerializerMethodField()

    class Meta:
        model = PolicyDocument
        fields = [
            "document_id",
            "insurer_name",
            "product_name",
            "policy_version",
            "effective_from",
            "effective_to",
            "original_filename",
            "status",
            "page_count",
            "created_at",
            "clause_counts",
        ]
        read_only_fields = fields

    def get_clause_counts(self, obj):
        counts = {
            "PENDING": 0,
            "NEEDS_REVIEW": 0,
            "APPROVED": 0,
            "REJECTED": 0,
        }
        rows = (
            obj.persisted_clauses.values("review_status")
            .annotate(total=Count("id"))
            .order_by()
        )
        for row in rows:
            status_value = str(row.get("review_status") or "").strip().upper()
            if status_value:
                counts[status_value] = row.get("total") or 0
        return counts


class PolicyReviewHistorySerializer(serializers.ModelSerializer):
    clause_id = serializers.CharField(source="candidate_id", read_only=True)
    timestamp = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = ClauseReviewAudit
        fields = [
            "clause_id",
            "previous_status",
            "new_status",
            "reviewer",
            "reason",
            "timestamp",
        ]
        read_only_fields = fields


class ClauseReviewActionSerializer(serializers.Serializer):
    candidate_id = serializers.CharField(max_length=100)
    status = serializers.ChoiceField(
        choices=["PENDING", "APPROVED", "REJECTED", "NEEDS_REVIEW"]
    )
    reason = serializers.CharField(
        max_length=500,
        required=False,
        allow_blank=True,
        trim_whitespace=True,
    )

    def validate(self, attrs):
        status_value = attrs.get("status")
        reason = (attrs.get("reason") or "").strip()
        if status_value in {"APPROVED", "REJECTED"} and not reason:
            raise serializers.ValidationError(
                {
                    "reason": (
                        "A non-empty reason is required when approving or "
                        "rejecting a clause."
                    )
                }
            )
        attrs["reason"] = reason
        return attrs


class EvidenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClauseEvidence
        fields = [
            "page_number",
            "source_kind",
            "start_offset",
            "end_offset",
            "excerpt",
        ]


class PolicyClauseSerializer(serializers.ModelSerializer):
    clause_id = serializers.CharField(source="candidate_id", read_only=True)
    evidence = EvidenceSerializer(many=True, read_only=True)
    attributes = serializers.SerializerMethodField()

    class Meta:
        model = PolicyClause
        fields = [
            "clause_id",
            "clause_number",
            "primary_category",
            "classification_confidence",
            "review_status",
            "exact_text",
            "normalized_text",
            "page_start",
            "page_end",
            "attributes",
            "evidence",
        ]

    def get_attributes(self, obj):
        attribute = getattr(obj, "attributes", None)
        return attribute.attributes if attribute else {}


class PolicyVersionSerializer(serializers.ModelSerializer):
    version_id = serializers.IntegerField(source="id", read_only=True)
    document_id = serializers.UUIDField(source="source_document_id", read_only=True)

    class Meta:
        model = PolicyVersion
        fields = [
            "version_id",
            "document_id",
            "version",
            "effective_from",
            "effective_to",
            "immutable",
            "created_at",
        ]


class PolicyProductSerializer(serializers.Serializer):
    policy_id = serializers.IntegerField(source="id")
    insurer = serializers.CharField(source="insurer.name")
    product = serializers.CharField(source="name")

