from rest_framework.permissions import BasePermission

from .principal import ReviewerPrincipal


class IsAuthenticatedReviewer(BasePermission):
    message = "Authentication is required."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return isinstance(user, ReviewerPrincipal) and user.is_authenticated and user.is_active


class IsAdminReviewer(BasePermission):
    message = "Administrator privileges are required."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return (
            isinstance(user, ReviewerPrincipal)
            and user.is_authenticated
            and user.is_active
            and user.is_admin
        )


class IsMedicalCoordinatorOrAdmin(BasePermission):
    message = "Medical Coordinator or Administrator privileges are required."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return (
            isinstance(user, ReviewerPrincipal)
            and user.is_authenticated
            and user.is_active
            and user.role in {"UPLOADER", "ADMIN"}
        )


class IsReviewerOrAdmin(BasePermission):
    message = "Reviewer or Administrator privileges are required."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return (
            isinstance(user, ReviewerPrincipal)
            and user.is_authenticated
            and user.is_active
            and user.role in {"REVIEWER", "ADMIN"}
        )
