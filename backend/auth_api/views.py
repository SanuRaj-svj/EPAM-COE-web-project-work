from datetime import timedelta
import uuid

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from integration.service import get_primary_client
from .authentication import (
    StrictCookieJWTAuthentication,
    enforce_csrf,
)
from .permissions import IsAdminReviewer, IsAuthenticatedReviewer
from .repository import (
    compute_invitation_status,
    create_invitation,
    create_reviewer,
    find_pending_invitations_for_email,
    get_invitation_by_id,
    get_invitation_by_token_hash,
    get_refresh_token_by_hash,
    get_reviewer_by_email,
    reviewer_email_exists,
    get_reviewer_by_id,
    list_invitations,
    list_reviewers,
    mark_invitation_accepted_if_pending,
    normalize_email,
    now_iso,
    now_utc,
    parse_iso_datetime,
    revoke_all_reviewer_refresh_tokens,
    revoke_refresh_token,
    revoke_refresh_token_family,
    sanitize_invitation_row,
    sanitize_reviewer_row,
    store_refresh_token,
    update_invitation,
    update_reviewer,
)
from .serializers import (
    CreateInvitationSerializer,
    LoginSerializer,
    RegisterReviewerSerializer,
    UpdateReviewerStatusSerializer,
)
from .tokens import (
    TokenError,
    clear_auth_cookies,
    create_access_token,
    create_refresh_token,
    decode_jwt_token,
    generate_invite_token,
    hash_token,
    set_auth_cookies,
)


def _error_response(code: str, message: str, http_status: int, details=None):
    payload = {"success": False, "status": code, "message": message}
    if details is not None:
        payload["errors"] = details
    return Response(payload, status=http_status)


def _issue_session_response(sb, reviewer_row: dict, *, family_id: str | None = None) -> Response:
    access_token = create_access_token(reviewer_row)
    refresh_token, token_id, resolved_family_id, expires_at = create_refresh_token(
        reviewer_row,
        family_id=family_id,
    )
    store_refresh_token(
        sb,
        {
            "token_id": token_id,
            "reviewer_id": str(reviewer_row["reviewer_id"]),
            "token_hash": hash_token(refresh_token),
            "family_id": resolved_family_id,
            "expires_at": expires_at.isoformat(),
        },
    )
    response = Response(
        {"success": True, "reviewer": sanitize_reviewer_row(reviewer_row)},
        status=status.HTTP_200_OK,
    )
    set_auth_cookies(response, access_token, refresh_token)
    return response


def _validate_invitation_token(sb, raw_token: str):
    if not raw_token or not str(raw_token).strip():
        return None, _error_response(
            "INVITE_TOKEN_REQUIRED",
            "An administrator invitation token is required.",
            status.HTTP_400_BAD_REQUEST,
        )

    invitation = get_invitation_by_token_hash(sb, hash_token(raw_token.strip()))
    if not invitation:
        return None, _error_response(
            "INVITATION_NOT_FOUND",
            "Invalid invitation token.",
            status.HTTP_404_NOT_FOUND,
        )

    computed_status = compute_invitation_status(invitation)
    if computed_status == "ACCEPTED":
        return None, _error_response(
            "INVITATION_ALREADY_USED",
            "This invitation has already been used.",
            status.HTTP_409_CONFLICT,
        )
    if computed_status == "REVOKED":
        return None, _error_response(
            "INVITATION_REVOKED",
            "This invitation has been revoked by an administrator.",
            status.HTTP_403_FORBIDDEN,
        )
    if computed_status == "EXPIRED":
        if invitation.get("status") == "PENDING":
            update_invitation(sb, invitation["invitation_id"], {"status": "EXPIRED"})
        return None, _error_response(
            "INVITATION_EXPIRED",
            "This invitation has expired. Ask an administrator for a new invitation.",
            status.HTTP_410_GONE,
        )

    return invitation, None


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfCookieView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"success": True, "csrfToken": get_token(request)})


class VerifyInvitationView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        raw_token = request.query_params.get("token", "")
        sb = get_primary_client()
        invitation, error_resp = _validate_invitation_token(sb, raw_token)
        if error_resp is not None:
            return error_resp

        return Response(
            {
                "success": True,
                "valid": True,
                "invitation": sanitize_invitation_row(invitation),
            }
        )


class RegisterView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        enforce_csrf(request)

        serializer = RegisterReviewerSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_response(
                "INVALID_REGISTRATION_DATA",
                "Please fix the highlighted registration errors.",
                status.HTTP_400_BAD_REQUEST,
                details=serializer.errors,
            )

        data = serializer.validated_data
        sb = get_primary_client()
        invitation, error_resp = _validate_invitation_token(sb, data["invite_token"])
        if error_resp is not None:
            return error_resp

        invited_email = normalize_email(invitation.get("official_email"))
        submitted_email = normalize_email(data["official_email"])
        if submitted_email != invited_email:
            return _error_response(
                "INVITATION_EMAIL_MISMATCH",
                "Registration email must match the invited official email address.",
                status.HTTP_403_FORBIDDEN,
            )

        if reviewer_email_exists(sb, submitted_email):
            return _error_response(
                "EMAIL_ALREADY_REGISTERED",
                "A reviewer account with this official email already exists.",
                status.HTTP_409_CONFLICT,
            )

        reviewer_id = str(uuid.uuid4())
        created = create_reviewer(
            sb,
            {
                "reviewer_id": reviewer_id,
                "official_email": submitted_email,
                "password_hash": make_password(data["password"]),
                "full_name": data["full_name"],
                "contact_number": data["contact_number"],
                "organization_name": data["organization_name"],
                "department": data["department"],
                "employee_id": data.get("employee_id"),
                "role": invitation.get("role") or "REVIEWER",
                "account_status": "ACTIVE",
                "invited_by": invitation.get("invited_by"),
            },
        )

        accepted = mark_invitation_accepted_if_pending(
            sb,
            invitation["invitation_id"],
            created["reviewer_id"],
        )
        if not accepted:
            sb.table("reviewers").delete().eq("reviewer_id", created["reviewer_id"]).execute()
            return _error_response(
                "INVITATION_ALREADY_USED",
                "This invitation has already been used.",
                status.HTTP_409_CONFLICT,
            )

        return Response(
            {
                "success": True,
                "message": "Reviewer registration complete. You can now sign in.",
                "reviewer": sanitize_reviewer_row(created),
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        enforce_csrf(request)

        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_response(
                "INVALID_CREDENTIALS_FORMAT",
                "Enter a valid official email and password.",
                status.HTTP_400_BAD_REQUEST,
                details=serializer.errors,
            )

        email = serializer.validated_data["official_email"]
        password = serializer.validated_data["password"]
        sb = get_primary_client()
        reviewer = get_reviewer_by_email(sb, email)

        if not reviewer or not check_password(password, reviewer.get("password_hash") or ""):
            return _error_response(
                "INVALID_CREDENTIALS",
                "Invalid official email or password.",
                status.HTTP_401_UNAUTHORIZED,
            )

        if reviewer.get("account_status") != "ACTIVE":
            return _error_response(
                "ACCOUNT_SUSPENDED",
                "Your reviewer account is currently suspended. Contact an administrator.",
                status.HTTP_403_FORBIDDEN,
            )

        updated = update_reviewer(sb, reviewer["reviewer_id"], {"last_login_at": now_iso()})
        return _issue_session_response(sb, updated or reviewer)


class RefreshTokenView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        enforce_csrf(request)

        raw_refresh = request.COOKIES.get(settings.AUTH_REFRESH_COOKIE_NAME)
        if not raw_refresh:
            resp = _error_response(
                "REFRESH_TOKEN_MISSING",
                "Session expired. Please sign in again.",
                status.HTTP_401_UNAUTHORIZED,
            )
            clear_auth_cookies(resp)
            return resp

        try:
            payload = decode_jwt_token(raw_refresh, expected_type="refresh")
        except TokenError as exc:
            resp = _error_response(
                "REFRESH_TOKEN_INVALID",
                str(exc),
                status.HTTP_401_UNAUTHORIZED,
            )
            clear_auth_cookies(resp)
            return resp

        sb = get_primary_client()
        record = get_refresh_token_by_hash(sb, hash_token(raw_refresh))
        if not record:
            resp = _error_response(
                "REFRESH_TOKEN_UNKNOWN",
                "Refresh token is not recognized.",
                status.HTTP_401_UNAUTHORIZED,
            )
            clear_auth_cookies(resp)
            return resp

        if record.get("revoked_at"):
            # Reuse of an already-rotated token invalidates the entire token family.
            revoke_refresh_token_family(sb, record["family_id"])
            resp = _error_response(
                "REFRESH_TOKEN_REUSED",
                "Session invalidated due to token reuse. Please sign in again.",
                status.HTTP_401_UNAUTHORIZED,
            )
            clear_auth_cookies(resp)
            return resp

        expires_at = parse_iso_datetime(record.get("expires_at"))
        if expires_at is not None and expires_at <= now_utc():
            revoke_refresh_token(sb, record["token_id"])
            resp = _error_response(
                "REFRESH_TOKEN_EXPIRED",
                "Refresh token has expired. Please sign in again.",
                status.HTTP_401_UNAUTHORIZED,
            )
            clear_auth_cookies(resp)
            return resp

        reviewer = get_reviewer_by_id(sb, payload["sub"])
        if not reviewer or reviewer.get("account_status") != "ACTIVE":
            revoke_refresh_token_family(sb, record["family_id"])
            resp = _error_response(
                "ACCOUNT_INACTIVE",
                "Reviewer account is inactive or suspended.",
                status.HTTP_403_FORBIDDEN,
            )
            clear_auth_cookies(resp)
            return resp

        new_access = create_access_token(reviewer)
        new_refresh, new_token_id, family_id, new_expires = create_refresh_token(
            reviewer,
            family_id=str(record["family_id"]),
        )
        store_refresh_token(
            sb,
            {
                "token_id": new_token_id,
                "reviewer_id": str(reviewer["reviewer_id"]),
                "token_hash": hash_token(new_refresh),
                "family_id": family_id,
                "expires_at": new_expires.isoformat(),
            },
        )
        revoke_refresh_token(sb, record["token_id"], replaced_by_token_id=new_token_id)

        response = Response(
            {"success": True, "reviewer": sanitize_reviewer_row(reviewer)},
            status=status.HTTP_200_OK,
        )
        set_auth_cookies(response, new_access, new_refresh)
        return response


class LogoutView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        enforce_csrf(request)

        raw_refresh = request.COOKIES.get(settings.AUTH_REFRESH_COOKIE_NAME)
        if raw_refresh:
            try:
                sb = get_primary_client()
                record = get_refresh_token_by_hash(sb, hash_token(raw_refresh))
                if record and not record.get("revoked_at"):
                    revoke_refresh_token(sb, record["token_id"])
            except Exception:
                pass

        response = Response({"success": True, "message": "Signed out."})
        clear_auth_cookies(response)
        return response


class CurrentReviewerView(APIView):
    authentication_classes = [StrictCookieJWTAuthentication]
    permission_classes = [IsAuthenticatedReviewer]

    def get(self, request):
        return Response({"success": True, "reviewer": request.user.to_dict()})


class AdminInvitationListCreateView(APIView):
    authentication_classes = [StrictCookieJWTAuthentication]
    permission_classes = [IsAdminReviewer]

    def get(self, request):
        sb = get_primary_client()
        return Response({"success": True, "invitations": list_invitations(sb)})

    def post(self, request):
        serializer = CreateInvitationSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_response(
                "INVALID_INVITATION_REQUEST",
                "Please fix the invitation form errors.",
                status.HTTP_400_BAD_REQUEST,
                details=serializer.errors,
            )

        data = serializer.validated_data
        email = data["official_email"]
        sb = get_primary_client()

        if reviewer_email_exists(sb, email):
            return _error_response(
                "REVIEWER_ALREADY_EXISTS",
                "A reviewer account already exists for this official email.",
                status.HTTP_409_CONFLICT,
            )

        # Revoke any earlier pending invitations for the same email so only the newest token works.
        for existing in find_pending_invitations_for_email(sb, email):
            update_invitation(
                sb,
                existing["invitation_id"],
                {"status": "REVOKED", "revoked_at": now_iso()},
            )

        raw_token = generate_invite_token()
        expires_at = now_utc() + timedelta(hours=data["expires_in_hours"])
        created = create_invitation(
            sb,
            {
                "official_email": email,
                "token_hash": hash_token(raw_token),
                "organization_name": data.get("organization_name") or None,
                "department": data.get("department") or None,
                "role": data["role"],
                "status": "PENDING",
                "invited_by": request.user.reviewer_id,
                "expires_at": expires_at.isoformat(),
            },
        )

        return Response(
            {
                "success": True,
                "invitation": sanitize_invitation_row(created),
                "invite_token": raw_token,
                "registration_path": f"/register?invite={raw_token}",
            },
            status=status.HTTP_201_CREATED,
        )


class AdminInvitationRevokeView(APIView):
    authentication_classes = [StrictCookieJWTAuthentication]
    permission_classes = [IsAdminReviewer]

    def post(self, request, invitation_id):
        sb = get_primary_client()
        invitation = get_invitation_by_id(sb, str(invitation_id))
        if not invitation:
            return _error_response(
                "INVITATION_NOT_FOUND",
                "Invitation not found.",
                status.HTTP_404_NOT_FOUND,
            )

        if invitation.get("status") == "ACCEPTED":
            return _error_response(
                "INVITATION_ALREADY_ACCEPTED",
                "Accepted invitations cannot be revoked.",
                status.HTTP_409_CONFLICT,
            )

        updated = update_invitation(
            sb,
            str(invitation_id),
            {"status": "REVOKED", "revoked_at": now_iso()},
        )
        return Response(
            {
                "success": True,
                "invitation": sanitize_invitation_row(updated or invitation),
            }
        )


class AdminReviewerListView(APIView):
    authentication_classes = [StrictCookieJWTAuthentication]
    permission_classes = [IsAdminReviewer]

    def get(self, request):
        sb = get_primary_client()
        return Response({"success": True, "reviewers": list_reviewers(sb)})


class AdminReviewerStatusView(APIView):
    authentication_classes = [StrictCookieJWTAuthentication]
    permission_classes = [IsAdminReviewer]

    def patch(self, request, reviewer_id):
        serializer = UpdateReviewerStatusSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_response(
                "INVALID_STATUS",
                "Status must be ACTIVE or SUSPENDED.",
                status.HTTP_400_BAD_REQUEST,
                details=serializer.errors,
            )

        target_id = str(reviewer_id)
        new_status = serializer.validated_data["account_status"]
        if target_id == request.user.reviewer_id and new_status == "SUSPENDED":
            return _error_response(
                "CANNOT_SUSPEND_SELF",
                "You cannot suspend your own administrator account.",
                status.HTTP_400_BAD_REQUEST,
            )

        sb = get_primary_client()
        existing = get_reviewer_by_id(sb, target_id)
        if not existing:
            return _error_response(
                "REVIEWER_NOT_FOUND",
                "Reviewer account not found.",
                status.HTTP_404_NOT_FOUND,
            )

        updated = update_reviewer(sb, target_id, {"account_status": new_status})
        if new_status == "SUSPENDED":
            revoke_all_reviewer_refresh_tokens(sb, target_id)

        return Response(
            {
                "success": True,
                "reviewer": sanitize_reviewer_row(updated or existing),
            }
        )
