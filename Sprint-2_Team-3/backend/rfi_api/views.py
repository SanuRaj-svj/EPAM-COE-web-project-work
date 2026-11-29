from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny, BasePermission
import hmac
import os

from .serializers import GenerateRFIRequestSerializer
from integration.service import generate_or_get_rfi, IntegrationError, api_result_for_exception


class HealthView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"success": True, "service": "sprint2-rfi-backend", "status": "healthy"})


class RFIAPIKeyPermission(BasePermission):
    def has_permission(self, request, view):
        expected = os.getenv("RFI_API_KEY", "")
        provided = request.headers.get("X-API-Key", "")
        return bool(expected and provided and hmac.compare_digest(expected, provided))


class GenerateRFIView(APIView):
    permission_classes = [RFIAPIKeyPermission]

    def post(self, request):
        serializer = GenerateRFIRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({
                "success": False,
                "status": "INVALID_REQUEST",
                "errors": serializer.errors,
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            result = generate_or_get_rfi(**serializer.validated_data)
        except IntegrationError as exc:
            payload = api_result_for_exception(exc)
            code = payload.pop("_http_status")
            return Response(payload, status=code)
        except Exception as exc:
            # Do not expose credentials or raw provider internals to API clients.
            return Response({
                "success": False,
                "status": "INTERNAL_ERROR",
                "message": "The RFI request could not be completed. Check backend logs.",
                "error_type": type(exc).__name__,
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        code = result.pop("_http_status", 200)

        # Return only the RFI payload for successful generation
        # and previously generated RFIs.
        if result.get("status") in ("CREATED", "ALREADY_EXISTS"):
        
            record = result.get("rfi_record") or {}
            rfi_payload = record.get("rfi_payload")
        
            if not isinstance(rfi_payload, dict):
                return Response(
                    {
                        "success": False,
                        "message": "RFI payload not available."
                    },
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
        
            return Response(rfi_payload, status=code)

        # Keep processing and error responses separate.
        return Response(result, status=code)