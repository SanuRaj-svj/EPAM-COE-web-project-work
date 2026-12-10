import hmac
import os

from rest_framework.permissions import BasePermission


class RFIAPIKeyPermission(BasePermission):
    def has_permission(self, request, view):
        expected = os.getenv("RFI_API_KEY", "")
        provided = request.headers.get("X-API-Key", "")
        return bool(expected and provided and hmac.compare_digest(expected, provided))


class PolicyReviewerPermission(BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.is_superuser:
            return True
        return request.user.groups.filter(
            name__in=["policy_reviewer", "policy_approver"]
        ).exists()


class PolicyApproverPermission(BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.is_superuser:
            return True
        return request.user.groups.filter(name="policy_approver").exists()
