from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db import connection
from django.utils import timezone

from integration.pipeline import intake_uploaded_case, process_case_pipeline
from integration.service import IntegrationError, api_result_for_exception, get_primary_client
from orchestrator.human_review import apply_decisions, get_review_queue
from .permissions import RFIAPIKeyPermission
from .serializers import GenerateRFIRequestSerializer
from policy_intelligence.models import (
    ExtractionJob,
    PolicyClause,
    PolicyDocument,
)


class GenerateRFIView(APIView):
    permission_classes = [RFIAPIKeyPermission]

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
    permission_classes = [RFIAPIKeyPermission]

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
