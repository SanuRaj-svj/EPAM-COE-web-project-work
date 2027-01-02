from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db import transaction
from django.utils import timezone
from django.db.models import Q
from auth_api.authentication import ReviewerCookieJWTAuthentication
from rfi_api.permissions import (
    PolicyApproverPermission,
    PolicyReviewerPermission,
    RFIAPIKeyPermission,
)
from .audit_service import get_policy_audit_actor

from .document_ingestion import (
    DocumentIngestionError,
    register_uploaded_document,
)
from django.core.paginator import Paginator
from django.core.exceptions import ValidationError

from .models import (
    ClauseReviewAudit,
    ClauseReviewRecord,
    ExtractionJob,
    InsuranceProduct,
    Insurer,
    PolicyClause,
    PolicyDocument,
    PolicyVersion,
    ReviewHistory,
)
from .extraction_service import (
    ExtractionStateError,
    extract_registered_document,
)
from .persistence_service import persist_policy_structure
from .section_schema import HierarchicalPolicyStructureResult
from .serializers import (
    ClauseReviewActionSerializer,
    EvidenceSerializer,
    PolicyClauseSerializer,
    PolicyDocumentMetadataSerializer,
    PolicyDocumentOverviewSerializer,
    PolicyProductSerializer,
    PolicyReviewHistorySerializer,
    PolicyVersionSerializer,
    PolicyDocumentUploadSerializer,
)


def _ingestion_error_response(exc):
    payload = {
        "success": False,
        "status": exc.code,
        "message": str(exc),
    }
    document_id = getattr(exc, "document_id", None)
    if document_id:
        payload["document_id"] = document_id
    return Response(payload, status=exc.status_code)


class PolicyDocumentCollectionView(APIView):
    permission_classes = [RFIAPIKeyPermission]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = PolicyDocumentUploadSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    "success": False,
                    "status": "INVALID_REQUEST",
                    "errors": serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        values = serializer.validated_data
        try:
            document = register_uploaded_document(
                uploaded_file=values["file"],
                insurer_name=values["insurer_name"],
                product_name=values["product_name"],
                policy_version=values.get("policy_version", ""),
                effective_from=values.get("effective_from"),
                effective_to=values.get("effective_to"),
            )
        except DocumentIngestionError as exc:
            return _ingestion_error_response(exc)

        response_data = {
            "success": True,
            "document": PolicyDocumentMetadataSerializer(document).data,
        }
        response_data["metadata_url"] = (
            f"/api/policy/v1/documents/{document.id}/"
        )
        return Response(response_data, status=status.HTTP_201_CREATED)


class PolicyDocumentMetadataView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def get(self, request, document_id):
        try:
            document = PolicyDocument.objects.get(id=document_id)
        except PolicyDocument.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "status": "DOCUMENT_NOT_FOUND",
                    "message": "No policy document matches the supplied ID.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(
            {
                "success": True,
                "document": PolicyDocumentMetadataSerializer(document).data,
            }
        )


class ClauseReviewView(APIView):
    authentication_classes = [ReviewerCookieJWTAuthentication]
    permission_classes = [PolicyApproverPermission]

    def post(self, request, document_id):
        serializer = ClauseReviewActionSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    "success": False,
                    "status": "INVALID_REQUEST",
                    "errors": serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            document = PolicyDocument.objects.get(id=document_id)
        except PolicyDocument.DoesNotExist:
            return Response(
                {
                    "success": False,
                    "status": "DOCUMENT_NOT_FOUND",
                    "message": "No policy document matches the supplied ID.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        values = serializer.validated_data
        structure = (
            document.extraction_result or {}
        ).get("structure", {}).get("result", {})
        candidate_ids = {
            candidate.get("candidate_id")
            for candidate in structure.get("clause_candidates", [])
        }
        candidate_ids.update(
            PolicyClause.objects.filter(document=document).values_list(
                "candidate_id",
                flat=True,
            )
        )
        if values["candidate_id"] not in candidate_ids:
            return Response(
                {
                    "success": False,
                    "status": "CLAUSE_NOT_FOUND",
                    "message": "No clause candidate matches the supplied candidate ID.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            audit_actor = get_policy_audit_actor(request.user)
        except ValueError:
            return Response(
                {
                    "success": False,
                    "status": "AUTH_REQUIRED",
                    "message": "A supported authenticated policy approver is required.",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        with transaction.atomic():
            persisted_clause = PolicyClause.objects.select_for_update().filter(
                document=document, candidate_id=values["candidate_id"],
            ).first()
            if persisted_clause is None:
                return Response({
                    "success": False, "status": "CLAUSE_NOT_PUBLISHED",
                    "message": "Persist the extracted clause before reviewing it.",
                }, status=status.HTTP_409_CONFLICT)
            review, _ = ClauseReviewRecord.objects.select_for_update().get_or_create(
                document=document,
                candidate_id=values["candidate_id"],
                defaults={
                    "status": ClauseReviewRecord.ReviewStatus.PENDING,
                    "reason": "",
                },
            )
            previous_status = persisted_clause.review_status
            review.status = values["status"]
            review.reason = values.get("reason", "")
            review.save(update_fields=["status", "reason", "updated_at"])
            persisted_clause.review_status = values["status"]
            persisted_clause.save(update_fields=["review_status"])
            ClauseReviewAudit.objects.create(
                document=document,
                candidate_id=values["candidate_id"],
                reviewer=audit_actor,
                previous_status=previous_status,
                new_status=values["status"],
                reason=values.get("reason", ""),
            )
            ReviewHistory.objects.create(
                document=document,
                clause=persisted_clause,
                candidate_id=values["candidate_id"],
                reviewer=audit_actor,
                previous_status=previous_status,
                new_status=values["status"],
                reason=values.get("reason", ""),
            )

        return Response(
            {
                "success": True,
                "document_id": str(document.id),
                "candidate_id": values["candidate_id"],
                "previous_status": previous_status,
                "status": values["status"],
            },
            status=status.HTTP_200_OK,
        )


def _invalid_request_response(message):
    return Response(
        {
            "success": False,
            "status": "INVALID_REQUEST",
            "message": message,
        },
        status=status.HTTP_400_BAD_REQUEST,
    )


_POLICY_CLAUSE_REVIEW_STATUSES = (
    "PENDING",
    "NEEDS_REVIEW",
    "APPROVED",
    "REJECTED",
)


def _parse_clause_review_statuses(raw_value):
    raw = str(raw_value or "").strip()
    if not raw:
        return ["PENDING", "NEEDS_REVIEW"], None
    statuses = []
    for part in raw.split(","):
        normalized = part.strip().upper()
        if not normalized:
            continue
        if normalized not in _POLICY_CLAUSE_REVIEW_STATUSES:
            return None, (
                "review_status must contain only PENDING, NEEDS_REVIEW, "
                "APPROVED, or REJECTED."
            )
        if normalized not in statuses:
            statuses.append(normalized)
    if not statuses:
        return None, "review_status must include at least one supported status."
    return statuses, None


def _paginated_response(queryset, request, serializer_class):
    try:
        page_number = max(1, int(request.query_params.get("page", "1")))
        page_size = min(
            100,
            max(1, int(request.query_params.get("page_size", "20"))),
        )
    except (TypeError, ValueError):
        return None

    paginator = Paginator(queryset, page_size)
    if page_number > paginator.num_pages and paginator.num_pages:
        page_number = paginator.num_pages
    page = paginator.get_page(page_number)
    return {
        "count": paginator.count,
        "page": page.number,
        "page_size": page.paginator.per_page,
        "pages": paginator.num_pages,
        "results": serializer_class(page.object_list, many=True).data,
    }


class PolicyListCreateView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def get(self, request):
        queryset = InsuranceProduct.objects.select_related("insurer").all()
        insurer = request.query_params.get("insurer")
        product = request.query_params.get("product")
        if insurer:
            queryset = queryset.filter(insurer__name__icontains=insurer)
        if product:
            queryset = queryset.filter(name__icontains=product)
        payload = _paginated_response(
            queryset,
            request,
            PolicyProductSerializer,
        )
        if payload is None:
            return Response(
                {"success": False, "status": "INVALID_REQUEST",
                 "message": "page and page_size must be integers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"success": True, **payload})

    def post(self, request):
        insurer_name = str(request.data.get("insurer", "")).strip()
        product_name = str(request.data.get("product", "")).strip()
        if not insurer_name or not product_name:
            return Response(
                {"success": False, "status": "INVALID_REQUEST",
                 "message": "insurer and product are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        insurer, _ = Insurer.objects.get_or_create(name=insurer_name)
        product, created = InsuranceProduct.objects.get_or_create(
            insurer=insurer,
            name=product_name,
        )
        return Response(
            {"success": True, "created": created,
             "policy": PolicyProductSerializer(product).data},
            status=status.HTTP_201_CREATED if created
            else status.HTTP_200_OK,
        )


class PolicyDocumentCreateView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def post(self, request, policy_id):
        try:
            product = InsuranceProduct.objects.select_related("insurer").get(id=policy_id)
        except InsuranceProduct.DoesNotExist:
            return Response(
                {"success": False, "status": "POLICY_NOT_FOUND"},
                status=status.HTTP_404_NOT_FOUND,
            )

        document_id = request.data.get("document_id")
        try:
            document = PolicyDocument.objects.get(id=document_id)
        except (PolicyDocument.DoesNotExist, ValidationError, ValueError, TypeError):
            return Response(
                {"success": False, "status": "DOCUMENT_NOT_FOUND"},
                status=status.HTTP_404_NOT_FOUND,
            )
        PolicyVersion.objects.get_or_create(
            product=product,
            version=document.policy_version,
            effective_from=document.effective_from,
            source_document=document,
            defaults={
                "effective_to": document.effective_to,
                "immutable": True,
            },
        )
        return Response(
            {
                "success": True,
                "policy": PolicyProductSerializer(product).data,
                "document": PolicyDocumentMetadataSerializer(document).data,
            },
            status=status.HTTP_201_CREATED,
        )


class PolicyVersionListView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def get(self, request, policy_id):
        if not InsuranceProduct.objects.filter(id=policy_id).exists():
            return Response(
                {"success": False, "status": "POLICY_NOT_FOUND"},
                status=status.HTTP_404_NOT_FOUND,
            )
        queryset = PolicyVersion.objects.filter(
            product_id=policy_id
        ).select_related("source_document").order_by("-created_at")
        payload = _paginated_response(
            queryset,
            request,
            PolicyVersionSerializer,
        )
        if payload is None:
            return Response(
                {"success": False, "status": "INVALID_REQUEST",
                 "message": "page and page_size must be integers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"success": True, **payload})


class PolicyClauseListView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def get(self, request, policy_id):
        try:
            product = InsuranceProduct.objects.select_related("insurer").get(id=policy_id)
        except InsuranceProduct.DoesNotExist:
            return Response(
                {"success": False, "status": "POLICY_NOT_FOUND"},
                status=status.HTTP_404_NOT_FOUND,
            )

        approved_only = request.query_params.get(
            "include_unapproved", "false"
        ).lower() not in {"true", "1", "yes"}
        queryset = PolicyClause.objects.filter(
            document__policy_version_record__product=product
        ).select_related("attributes").prefetch_related("evidence")

        if approved_only:
            queryset = queryset.filter(review_status="APPROVED")

        category = request.query_params.get("category")
        version = request.query_params.get("version")
        if category:
            queryset = queryset.filter(primary_category__iexact=category)
        if version:
            queryset = queryset.filter(
                document__policy_version_record__version__icontains=version
            )

        payload = _paginated_response(
            queryset.order_by("page_start", "clause_number", "id"),
            request,
            PolicyClauseSerializer,
        )
        if payload is None:
            return Response(
                {"success": False, "status": "INVALID_REQUEST",
                 "message": "page and page_size must be integers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"success": True, **payload})


class PolicyClauseDetailView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def get(self, request, clause_id):
        include_unapproved = request.query_params.get(
            "include_unapproved", "false"
        ).lower() in {"true", "1", "yes"}
        queryset = PolicyClause.objects.select_related(
            "attributes"
        ).prefetch_related("evidence")
        try:
            clause = queryset.get(candidate_id=clause_id)
        except PolicyClause.DoesNotExist:
            return Response(
                {"success": False, "status": "CLAUSE_NOT_FOUND"},
                status=status.HTTP_404_NOT_FOUND,
            )
        if clause.review_status != "APPROVED" and not include_unapproved:
            return Response(
                {"success": False, "status": "CLAUSE_NOT_APPROVED"},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response({
            "success": True,
            "clause": PolicyClauseSerializer(clause).data,
        })


class PolicyClauseEvidenceView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def get(self, request, clause_id):
        try:
            clause = PolicyClause.objects.get(candidate_id=clause_id)
        except PolicyClause.DoesNotExist:
            return Response(
                {"success": False, "status": "CLAUSE_NOT_FOUND"},
                status=status.HTTP_404_NOT_FOUND,
            )
        if clause.review_status != "APPROVED":
            include_unapproved = request.query_params.get(
                "include_unapproved", "false"
            ).lower() in {"true", "1", "yes"}
            if not include_unapproved:
                return Response(
                    {"success": False, "status": "CLAUSE_NOT_APPROVED"},
                    status=status.HTTP_403_FORBIDDEN,
                )
        evidence = clause.evidence.all()
        payload = EvidenceSerializer(evidence, many=True).data
        return Response({"success": True, "evidence": payload})


class PolicyClauseSearchView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def get(self, request):
        query = request.query_params.get("q", "").strip()
        if not query:
            return Response(
                {"success": False, "status": "INVALID_REQUEST",
                 "message": "q is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        queryset = PolicyClause.objects.filter(
            review_status="APPROVED"
        ).filter(
            Q(normalized_text__icontains=query)
            | Q(exact_text__icontains=query)
            | Q(primary_category__icontains=query)
        ).select_related("attributes").prefetch_related("evidence")
        category = request.query_params.get("category")
        insurer = request.query_params.get("insurer")
        product = request.query_params.get("product")
        version = request.query_params.get("version")
        if category:
            queryset = queryset.filter(primary_category__iexact=category)
        if insurer:
            queryset = queryset.filter(
                document__insurer_name__icontains=insurer
            )
        if product:
            queryset = queryset.filter(
                document__product_name__icontains=product
            )
        if version:
            queryset = queryset.filter(
                document__policy_version__icontains=version
            )
        payload = _paginated_response(
            queryset.order_by("page_start", "clause_number", "id"),
            request,
            PolicyClauseSerializer,
        )
        if payload is None:
            return Response(
                {"success": False, "status": "INVALID_REQUEST",
                 "message": "page and page_size must be integers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"success": True, **payload})


class ExtractionJobDetailView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def get(self, request, job_id):
        try:
            job = ExtractionJob.objects.select_related("document").get(id=job_id)
        except (ExtractionJob.DoesNotExist, ValueError, TypeError):
            return Response(
                {"success": False, "status": "JOB_NOT_FOUND"},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response({
            "success": True,
            "job": {
                "job_id": job.id,
                "document_id": str(job.document_id),
                "status": job.status,
                "attempt": job.attempt,
                "started_at": job.started_at,
                "completed_at": job.completed_at,
                "error_code": job.error_code,
                "result": job.result,
            },
        })


class PolicyDocumentExtractionView(APIView):
    authentication_classes = [ReviewerCookieJWTAuthentication]
    permission_classes = [PolicyReviewerPermission]

    def post(self, request, document_id):
        try:
            document = PolicyDocument.objects.get(id=document_id)
        except (PolicyDocument.DoesNotExist, ValidationError, ValueError, TypeError):
            return Response(
                {
                    "success": False,
                    "status": "DOCUMENT_NOT_FOUND",
                    "message": "No policy document matches the supplied ID.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        if document.status not in {
            PolicyDocument.Status.REGISTERED,
            PolicyDocument.Status.FAILED,
        }:
            return Response(
                {
                    "success": False,
                    "status": "INVALID_DOCUMENT_STATE",
                    "message": (
                        "Only REGISTERED or FAILED documents can be submitted "
                        "for extraction."
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )

        previous_attempt = (
            document.extraction_jobs.order_by("-attempt")
            .values_list("attempt", flat=True)
            .first()
        )
        job = ExtractionJob.objects.create(
            document=document,
            status=ExtractionJob.Status.QUEUED,
            attempt=(previous_attempt or 0) + 1,
        )
        job.status = ExtractionJob.Status.PROCESSING
        job.started_at = timezone.now()
        job.save(update_fields=["status", "started_at"])

        try:
            extract_registered_document(document.id)
            document.refresh_from_db()
            structure_data = (
                document.extraction_result or {}
            ).get("structure", {}).get("result")
            if not structure_data:
                raise ExtractionStateError(
                    "Extracted structure is unavailable."
                )
            structure = HierarchicalPolicyStructureResult.model_validate(
                structure_data
            )
            persisted = persist_policy_structure(document, structure)
            job.refresh_from_db()
            if job.status != ExtractionJob.Status.COMPLETED:
                job.status = (
                    ExtractionJob.Status.PARTIAL
                    if document.status == PolicyDocument.Status.PARTIAL
                    else ExtractionJob.Status.COMPLETED
                )
                job.completed_at = timezone.now()
                job.result = persisted
                job.save(
                    update_fields=["status", "completed_at", "result"]
                )
        except Exception as exc:
            job.status = ExtractionJob.Status.FAILED
            job.completed_at = timezone.now()
            job.error_code = type(exc).__name__
            job.save(
                update_fields=["status", "completed_at", "error_code"]
            )
            document.status = PolicyDocument.Status.FAILED
            document.extraction_error = type(exc).__name__
            document.save(
                update_fields=[
                    "status",
                    "extraction_error",
                    "updated_at",
                ]
            )
            return Response(
                {
                    "success": False,
                    "status": "EXTRACTION_FAILED",
                    "job_id": job.id,
                    "document_id": str(document.id),
                    "message": "Policy extraction failed.",
                    "error_code": type(exc).__name__,
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        return Response(
            {
                "success": True,
                "job": {
                    "job_id": job.id,
                    "document_id": str(document.id),
                    "status": job.status,
                    "attempt": job.attempt,
                    "result": job.result,
                },
                "document": PolicyDocumentMetadataSerializer(document).data,
            },
            status=status.HTTP_200_OK,
        )


class PolicyReviewerDocumentListView(APIView):
    authentication_classes = [ReviewerCookieJWTAuthentication]
    permission_classes = [PolicyReviewerPermission]

    def get(self, request):
        queryset = PolicyDocument.objects.all().order_by("created_at", "id")
        payload = _paginated_response(
            queryset,
            request,
            PolicyDocumentOverviewSerializer,
        )
        if payload is None:
            return _invalid_request_response(
                "page and page_size must be integers."
            )
        return Response({"success": True, **payload})


class PolicyReviewerDocumentDetailView(APIView):
    authentication_classes = [ReviewerCookieJWTAuthentication]
    permission_classes = [PolicyReviewerPermission]

    def get(self, request, document_id):
        try:
            document = PolicyDocument.objects.get(id=document_id)
        except (PolicyDocument.DoesNotExist, ValidationError, ValueError, TypeError):
            return Response(
                {
                    "success": False,
                    "status": "DOCUMENT_NOT_FOUND",
                    "message": "No policy document matches the supplied ID.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            {
                "success": True,
                "document": PolicyDocumentOverviewSerializer(document).data,
            }
        )


class PolicyPendingReviewListView(APIView):
    authentication_classes = [ReviewerCookieJWTAuthentication]
    permission_classes = [PolicyReviewerPermission]

    def get(self, request, document_id):
        try:
            document = PolicyDocument.objects.get(id=document_id)
        except (PolicyDocument.DoesNotExist, ValidationError, ValueError, TypeError):
            return Response(
                {
                    "success": False,
                    "status": "DOCUMENT_NOT_FOUND",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        statuses, status_error = _parse_clause_review_statuses(
            request.query_params.get("review_status")
        )
        if status_error:
            return _invalid_request_response(status_error)

        search = str(request.query_params.get("search", "")).strip()
        if len(search) > 200:
            return _invalid_request_response(
                "search must be at most 200 characters."
            )
        clause_number = str(
            request.query_params.get("clause_number", "")
        ).strip()
        if len(clause_number) > 100:
            return _invalid_request_response(
                "clause_number must be at most 100 characters."
            )
        primary_category = str(
            request.query_params.get("primary_category", "")
        ).strip()
        if len(primary_category) > 64:
            return _invalid_request_response(
                "primary_category must be at most 64 characters."
            )

        queryset = PolicyClause.objects.filter(
            document=document,
            review_status__in=statuses,
        ).select_related("attributes").prefetch_related("evidence")
        if search:
            queryset = queryset.filter(
                Q(candidate_id__icontains=search)
                | Q(clause_number__icontains=search)
                | Q(exact_text__icontains=search)
                | Q(normalized_text__icontains=search)
            )
        if clause_number:
            queryset = queryset.filter(clause_number__icontains=clause_number)
        if primary_category:
            queryset = queryset.filter(primary_category__iexact=primary_category)

        payload = _paginated_response(
            queryset.order_by("page_start", "clause_number", "id"),
            request,
            PolicyClauseSerializer,
        )
        if payload is None:
            return _invalid_request_response(
                "page and page_size must be integers."
            )
        return Response({"success": True, **payload})


class PolicyClauseReviewHistoryView(APIView):
    authentication_classes = [ReviewerCookieJWTAuthentication]
    permission_classes = [PolicyReviewerPermission]

    def get(self, request, document_id, candidate_id):
        try:
            document = PolicyDocument.objects.get(id=document_id)
        except (PolicyDocument.DoesNotExist, ValidationError, ValueError, TypeError):
            return Response(
                {
                    "success": False,
                    "status": "DOCUMENT_NOT_FOUND",
                    "message": "No policy document matches the supplied ID.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        if not PolicyClause.objects.filter(
            document=document,
            candidate_id=candidate_id,
        ).exists():
            return Response(
                {
                    "success": False,
                    "status": "CLAUSE_NOT_FOUND",
                    "message": (
                        "No clause candidate matches the supplied ID for this "
                        "policy document."
                    ),
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        history_qs = ClauseReviewAudit.objects.filter(
            document=document,
            candidate_id=candidate_id,
        ).order_by("-created_at", "-id")
        history = PolicyReviewHistorySerializer(history_qs, many=True).data
        return Response(
            {
                "success": True,
                "document_id": str(document.id),
                "clause_id": candidate_id,
                "count": len(history),
                "history": history,
            }
        )


class Team2PolicyClauseView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def get(self, request):
        insurer = request.query_params.get("insurer", "").strip()
        product = request.query_params.get("product", "").strip()
        version = request.query_params.get("version", "").strip()
        applicable_date = request.query_params.get("applicable_date", "").strip()
        category = request.query_params.get("category", "").strip()

        if not insurer or not product:
            return Response(
                {
                    "success": False,
                    "status": "INVALID_REQUEST",
                    "message": "insurer and product are required.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        queryset = PolicyClause.objects.filter(
            review_status="APPROVED",
            document__insurer_name__iexact=insurer,
            document__product_name__iexact=product,
        )
        if version:
            queryset = queryset.filter(
                document__policy_version__iexact=version
            )
        if applicable_date:
            try:
                applicable = serializers.DateField().to_internal_value(
                    applicable_date
                )
            except serializers.ValidationError:
                return Response(
                    {
                        "success": False,
                        "status": "INVALID_REQUEST",
                        "message": "applicable_date must use YYYY-MM-DD.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset.filter(
                Q(document__effective_from__isnull=True)
                | Q(document__effective_from__lte=applicable)
            ).filter(
                Q(document__effective_to__isnull=True)
                | Q(document__effective_to__gte=applicable)
            )
        if category:
            queryset = queryset.filter(primary_category__iexact=category)

        payload = _paginated_response(
            queryset.select_related("attributes")
            .prefetch_related("evidence")
            .order_by("page_start", "clause_number", "id"),
            request,
            PolicyClauseSerializer,
        )
        if payload is None:
            return Response(
                {
                    "success": False,
                    "status": "INVALID_REQUEST",
                    "message": "page and page_size must be integers.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {
                "success": True,
                "consumer": "team2",
                "insurer": insurer,
                "product": product,
                "version": version or None,
                "applicable_date": applicable_date or None,
                **payload,
            }
        )
