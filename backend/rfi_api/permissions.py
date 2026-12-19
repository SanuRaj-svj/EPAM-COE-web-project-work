import hmac
import os
import uuid

from rest_framework.permissions import BasePermission

from auth_api.principal import ReviewerPrincipal


POLICY_APPROVER_REVIEWER_IDS_ENV = "POLICY_APPROVER_REVIEWER_IDS"


def _active_policy_reviewer(request):
    user = getattr(request, "user", None)
    if not isinstance(user, ReviewerPrincipal):
        return None
    if not user.is_authenticated or not user.is_active:
        return None
    return user


def _normalize_uuid(value):
    if value is None:
        return None
    try:
        return str(uuid.UUID(str(value).strip()))
    except (ValueError, AttributeError, TypeError):
        return None


def get_policy_approver_reviewer_ids():
    raw = os.getenv(POLICY_APPROVER_REVIEWER_IDS_ENV, "")
    allowed = set()
    for item in str(raw).split(","):
        normalized = _normalize_uuid(item)
        if normalized:
            allowed.add(normalized)
    return allowed


class RFIAPIKeyPermission(BasePermission):
    def has_permission(self, request, view):
        expected = os.getenv("RFI_API_KEY", "")
        provided = request.headers.get("X-API-Key", "")
        return bool(expected and provided and hmac.compare_digest(expected, provided))


class PolicyReviewerPermission(BasePermission):
    message = "An active reviewer or administrator account is required."

    def has_permission(self, request, view):
        user = _active_policy_reviewer(request)
        if user is None:
            return False
        return user.role in {"REVIEWER", "ADMIN"}


class PolicyApproverPermission(BasePermission):
    message = "An allowlisted active administrator account is required."

    def has_permission(self, request, view):
        user = _active_policy_reviewer(request)
        if user is None or not user.is_admin:
            return False
        reviewer_id = _normalize_uuid(getattr(user, "reviewer_id", None))
        if reviewer_id is None:
            return False
        return reviewer_id in get_policy_approver_reviewer_ids()
