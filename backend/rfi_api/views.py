from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db import connection
from django.http import HttpResponse
from django.utils import timezone

from auth_api.authentication import StrictCookieJWTAuthentication
from auth_api.permissions import IsReviewerOrAdmin
from auth_api.principal import ReviewerPrincipal
from integration.pipeline import intake_uploaded_case, process_case_pipeline
from integration.reviewer_service import (
    MaskedPreviewError,
    ReviewerDecisionError,
    get_reviewer_case_detail,
    get_reviewer_masked_page_image,
    list_reviewer_cases,
    record_reviewer_decision,
)
from integration.service import IntegrationError, api_result_for_exception, get_primary_client
from orchestrator.human_review import apply_decisions, get_review_queue
from .permissions import RFIAPIKeyPermission
from .serializers import GenerateRFIRequestSerializer
from policy_intelligence.models import (
    ExtractionJob,
    PolicyClause,
    PolicyDocument,
)


class ReviewerOrAPIKeyPermission(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if (
            isinstance(user, ReviewerPrincipal)
            and user.is_authenticated
            and user.is_active
            and user.role in {"REVIEWER", "ADMIN"}
        ):
            return True
        return RFIAPIKeyPermission().has_permission(request, view)


def _attribute_case_and_docs_to_reviewer(case_number: str, intake_result: dict, reviewer_id: str) -> None:
    sb = get_primary_client()
    case_rows = (
        sb.table("claims_cases")
        .update({"uploaded_by_reviewer_id": reviewer_id})
        .eq("case_number", case_number)
        .execute()
        .data
        or []
    )
    case_id = case_rows[0].get("case_id") if case_rows else None
    if not case_id:
        fetched = (
            sb.table("claims_cases")
            .select("case_id")
            .eq("case_number", case_number)
            .execute()
            .data
            or []
        )
        case_id = fetched[0].get("case_id") if fetched else None

    if case_id:
        filenames = list(intake_result.get("uploaded") or []) + list(intake_result.get("replaced") or [])
        for file_name in filenames:
            (
                sb.table("claim_documents")
                .update({"uploaded_by_reviewer_id": reviewer_id})
                .eq("case_id", case_id)
                .eq("file_name", file_name)
                .execute()
            )


class GenerateRFIView(APIView):
    permission_classes = [ReviewerOrAPIKeyPermission]

    def post(self, request):
        serializer = GenerateRFIRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"success": False, "status": "INVALID_REQUEST", "errors": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        values = serializer.validated_data
        case_number = values.get("case_number")
        case_id = values.get("case_id")
        files = request.FILES.getlist("files") or request.FILES.getlist("documents")
        if files and not case_number:
            return Response(
                {"success": False, "status": "CASE_NUMBER_REQUIRED", "message": "case_number is required when uploading documents."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            intake_result = None
            if files:
                intake_result = intake_uploaded_case(
                    case_number,
                    files,
                    replace=str(request.data.get("replace", "false")).lower() in {"1", "true", "yes"},
                )
                if isinstance(request.user, ReviewerPrincipal) and isinstance(intake_result, dict):
                    _attribute_case_and_docs_to_reviewer(
                        case_number,
                        intake_result,
                        request.user.reviewer_id,
                    )
                    intake_result["uploaded_by_reviewer_id"] = request.user.reviewer_id
            result = process_case_pipeline(case_id=case_id, case_number=case_number)
            code = result.pop("_http_status", status.HTTP_200_OK)
            if intake_result is not None:
                result["intake"] = intake_result
            if result.get("status") in {"CREATED", "ALREADY_EXISTS"}:
                record = result.get("rfi_record") or {}
                payload = record.get("rfi_payload")
                if isinstance(payload, dict):
                    return Response(payload, status=code)
            return Response(result, status=code)
        except IntegrationError as exc:
            result = api_result_for_exception(exc)
            code = result.pop("_http_status", status.HTTP_500_INTERNAL_SERVER_ERROR)
            return Response(result, status=code)
        except Exception as exc:
            return Response(
                {"success": False, "status": "PIPELINE_FAILED", "message": str(exc), "error_type": type(exc).__name__},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class HealthView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        database_ok = True
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except Exception:
            database_ok = False
        return Response(
            {
                "success": database_ok,
                "status": "healthy" if database_ok else "degraded",
                "service": "epam-coe-pipeline",
                "database": "connected" if database_ok else "unavailable",
                "timestamp": timezone.now(),
            },
            status=status.HTTP_200_OK if database_ok
            else status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class PipelineMetricsView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def get(self, request):
        jobs = ExtractionJob.objects.all()
        clauses = PolicyClause.objects.all()
        documents = PolicyDocument.objects.all()
        return Response(
            {
                "success": True,
                "metrics": {
                    "documents_processed": documents.filter(
                        status=PolicyDocument.Status.COMPLETED
                    ).count(),
                    "documents_failed": documents.filter(
                        status=PolicyDocument.Status.FAILED
                    ).count(),
                    "documents_partial": documents.filter(
                        status=PolicyDocument.Status.PARTIAL
                    ).count(),
                    "processing_jobs": jobs.count(),
                    "processing_jobs_completed": jobs.filter(
                        status=ExtractionJob.Status.COMPLETED
                    ).count(),
                    "processing_jobs_failed": jobs.filter(
                        status=ExtractionJob.Status.FAILED
                    ).count(),
                    "processing_jobs_partial": jobs.filter(
                        status=ExtractionJob.Status.PARTIAL
                    ).count(),
                    "clauses_extracted": clauses.count(),
                    "clauses_approved": clauses.filter(
                        review_status="APPROVED"
                    ).count(),
                    "clauses_rejected": clauses.filter(
                        review_status="REJECTED"
                    ).count(),
                    "clauses_needing_review": clauses.filter(
                        review_status="NEEDS_REVIEW"
                    ).count(),
                },
                "timestamp": timezone.now(),
            }
        )


class HumanReviewView(APIView):
    permission_classes = [ReviewerOrAPIKeyPermission]

    def get(self, request):
        case_number = str(request.query_params.get("case_number") or "").strip()
        if not case_number:
            return Response(
                {"success": False, "status": "CASE_NUMBER_REQUIRED", "message": "case_number is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            items = get_review_queue(get_primary_client(), case_number)
            return Response({
                "success": True,
                "status": "PENDING_HUMAN_REVIEW" if items else "REVIEW_QUEUE_EMPTY",
                "case_number": case_number,
                "pending_count": len(items),
                "items": items,
            })
        except Exception as exc:
            return Response(
                {"success": False, "status": "HUMAN_REVIEW_LOOKUP_FAILED", "message": str(exc), "error_type": type(exc).__name__},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def post(self, request):
        case_number = str(request.data.get("case_number") or "").strip()
        if isinstance(request.user, ReviewerPrincipal):
            reviewer = f"{request.user.full_name} ({request.user.reviewer_id})"
        else:
            reviewer = str(request.data.get("reviewer") or "").strip()
        decisions = request.data.get("decisions")
        if not case_number or not reviewer or not isinstance(decisions, list) or not decisions:
            return Response(
                {"success": False, "status": "INVALID_REVIEW_REQUEST", "message": "case_number, reviewer and a non-empty decisions array are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            review_result = apply_decisions(get_primary_client(), case_number, decisions, reviewer)
            if review_result.get("released"):
                result = process_case_pipeline(case_number=case_number)
                code = result.pop("_http_status", status.HTTP_200_OK)
                if result.get("status") in {"CREATED", "ALREADY_EXISTS"}:
                    record = result.get("rfi_record") or {}
                    payload = record.get("rfi_payload")
                    if isinstance(payload, dict):
                        return Response(payload, status=code)
                result["human_review"] = review_result
                return Response(result, status=code)
            return Response({"success": True, "status": "PENDING_HUMAN_REVIEW", "human_review": review_result}, status=status.HTTP_202_ACCEPTED)
        except Exception as exc:
            return Response(
                {"success": False, "status": "HUMAN_REVIEW_FAILED", "message": str(exc), "error_type": type(exc).__name__},
                status=status.HTTP_400_BAD_REQUEST,
            )


class ReviewerCasesView(APIView):
    authentication_classes = [StrictCookieJWTAuthentication]
    permission_classes = [IsReviewerOrAdmin]

    def get(self, request):
        try:
            sb = get_primary_client()
            cases = list_reviewer_cases(sb)
            return Response({"success": True, "cases": cases})
        except Exception as exc:
            return Response(
                {
                    "success": False,
                    "status": "REVIEWER_CASES_UNAVAILABLE",
                    "message": "Review service unavailable. Refresh before retrying.",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class ReviewerCaseDetailView(APIView):
    authentication_classes = [StrictCookieJWTAuthentication]
    permission_classes = [IsReviewerOrAdmin]

    def get(self, request, case_id):
        try:
            sb = get_primary_client()
            detail = get_reviewer_case_detail(sb, str(case_id))
            if detail is None:
                return Response(
                    {"success": False, "status": "CASE_NOT_FOUND", "message": "Case not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            return Response({"success": True, **detail})
        except Exception as exc:
            return Response(
                {
                    "success": False,
                    "status": "REVIEWER_DETAIL_UNAVAILABLE",
                    "message": "Review service unavailable. Refresh before retrying.",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class ReviewerCaseDecisionView(APIView):
    authentication_classes = [StrictCookieJWTAuthentication]
    permission_classes = [IsReviewerOrAdmin]

    def post(self, request, case_id):
        try:
            sb = get_primary_client()
            payload = request.data if isinstance(request.data, dict) else {}
            record = record_reviewer_decision(
                sb,
                case_id=str(case_id),
                evaluation_id=payload.get("evaluation_id", ""),
                decision=payload.get("decision", ""),
                reason=payload.get("reason", ""),
                remarks=payload.get("remarks", ""),
                reviewer=request.user,
            )
            return Response(
                {
                    "success": True,
                    "status": "RECOMMENDATION_RECORDED",
                    "reviewer_decision": record,
                },
                status=status.HTTP_201_CREATED,
            )
        except ReviewerDecisionError as exc:
            return Response(
                {
                    "success": False,
                    "status": exc.code,
                    "message": exc.message,
                },
                status=exc.status_code,
            )
        except Exception as exc:
            return Response(
                {
                    "success": False,
                    "status": "REVIEWER_DECISION_FAILED",
                    "message": "Review service unavailable. Refresh before retrying.",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class CaseEvidenceView(APIView):
    authentication_classes = [StrictCookieJWTAuthentication]
    permission_classes = [IsReviewerOrAdmin]

    def get(self, request, case_number):
        try:
            sb = get_primary_client()
            result = (
                sb.table("policy_match_results")
                .select("case_id, case_number, match_payload")
                .eq("case_number", str(case_number).strip())
                .limit(2)
                .execute()
            )
            rows = result.data or []
            if not rows or not rows[0].get("match_payload"):
                return Response(
                    {
                        "success": False,
                        "status": "EVIDENCE_NOT_FOUND",
                        "message": f"No evidence data found for case {case_number}.",
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )
            row = rows[0]
            detail = get_reviewer_case_detail(sb, str(row["case_id"])) if len(rows) == 1 else None
            evidence = row["match_payload"]
            if (not detail or not detail.get("evaluation_id")
                    or detail["case"]["case_number"] != case_number or evidence.get("case_number") != case_number
                    or str(evidence.get("case_id")) != str(row["case_id"])
                    or detail["evaluation_id"] != evidence.get("evaluation_id")):
                return Response({"status": "STALE_EVIDENCE", "message": "Refresh or re-check completeness."}, status=409)
            return Response(evidence)
        except Exception as exc:
            return Response(
                {
                    "success": False,
                    "status": "EVIDENCE_UNAVAILABLE",
                    "message": "Unable to verify current evidence.",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class ReviewerMaskedDocumentPreviewView(APIView):
    authentication_classes = [StrictCookieJWTAuthentication]
    permission_classes = [IsReviewerOrAdmin]

    def get(self, request, case_id, doc_id, page_number):
        try:
            sb = get_primary_client()
            image_bytes = get_reviewer_masked_page_image(
                sb,
                case_id=str(case_id),
                doc_id=str(doc_id),
                page_number=int(page_number),
            )
            response = HttpResponse(image_bytes, content_type="image/png")
            response["Cache-Control"] = "private, no-store"
            response["X-Content-Type-Options"] = "nosniff"
            return response
        except MaskedPreviewError as exc:
            return Response(
                {
                    "success": False,
                    "status": exc.code,
                    "message": exc.message,
                },
                status=exc.status_code,
            )
        except Exception:
            return Response(
                {
                    "success": False,
                    "status": "PREVIEW_STORAGE_UNAVAILABLE",
                    "message": "Unable to retrieve masked document preview.",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
