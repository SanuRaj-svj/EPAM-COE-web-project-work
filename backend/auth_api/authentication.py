from django.conf import settings
from rest_framework.authentication import BaseAuthentication, CSRFCheck
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied

from integration.service import get_primary_client
from .principal import ReviewerPrincipal
from .repository import get_reviewer_by_id
from .tokens import TokenError, decode_jwt_token


def enforce_csrf(request) -> None:
    """Enforce Django's double-submit CSRF check for cookie-backed requests."""
    check = CSRFCheck(lambda _request: None)
    # Use the underlying HttpRequest so CSRFCheck reads cookies & META headers cleanly.
    raw_request = getattr(request, "_request", request)
    check.process_request(raw_request)
    reason = check.process_view(raw_request, None, (), {})
    if reason:
        raise PermissionDenied(f"CSRF Failed: {reason}")


class ReviewerCookieJWTAuthentication(BaseAuthentication):
    """Authenticates reviewers via HttpOnly JWT access cookies + CSRF protection."""

    def authenticate(self, request):
        access_token = request.COOKIES.get(settings.AUTH_ACCESS_COOKIE_NAME)
        if not access_token:
            return None

        if request.method not in ("GET", "HEAD", "OPTIONS", "TRACE"):
            enforce_csrf(request)

        try:
            payload = decode_jwt_token(access_token, expected_type="access")
        except TokenError as exc:
            raise AuthenticationFailed(str(exc)) from exc

        reviewer_id = payload.get("sub")
        try:
            row = get_reviewer_by_id(get_primary_client(), reviewer_id)
        except Exception as exc:
            raise AuthenticationFailed("Unable to verify reviewer account.") from exc

        if not row:
            raise AuthenticationFailed("Reviewer account was not found.")

        principal = ReviewerPrincipal.from_row(row)
        if not principal.is_active:
            raise AuthenticationFailed("Reviewer account is suspended.")

        return (principal, payload)


class StrictCookieJWTAuthentication(ReviewerCookieJWTAuthentication):
    """Cookie-JWT authenticator returning HTTP 401 (not 403) when credentials are missing or expired."""

    def authenticate_header(self, request) -> str:
        return 'Bearer realm="claimreview"'
