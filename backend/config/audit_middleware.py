import logging
import time


logger = logging.getLogger("policy_audit")


class AuditRequestMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.monotonic()
        response = self.get_response(request)
        logger.info(
            "method=%s path=%s status=%s duration_ms=%d",
            request.method,
            request.path,
            getattr(response, "status_code", 0),
            int((time.monotonic() - started) * 1000),
        )
        return response
