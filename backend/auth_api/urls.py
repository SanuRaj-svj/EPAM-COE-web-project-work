from django.urls import path

from .views import (
    AdminInvitationListCreateView,
    AdminInvitationRevokeView,
    AdminReviewerListView,
    AdminReviewerStatusView,
    CsrfCookieView,
    CurrentReviewerView,
    LoginView,
    LogoutView,
    RefreshTokenView,
    RegisterView,
    VerifyInvitationView,
)

urlpatterns = [
    path("csrf/", CsrfCookieView.as_view(), name="auth-csrf"),
    path("invitations/verify/", VerifyInvitationView.as_view(), name="auth-verify-invitation"),
    path("register/", RegisterView.as_view(), name="auth-register"),
    path("login/", LoginView.as_view(), name="auth-login"),
    path("refresh/", RefreshTokenView.as_view(), name="auth-refresh"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", CurrentReviewerView.as_view(), name="auth-me"),
    path("admin/invitations/", AdminInvitationListCreateView.as_view(), name="auth-admin-invitations"),
    path(
        "admin/invitations/<uuid:invitation_id>/revoke/",
        AdminInvitationRevokeView.as_view(),
        name="auth-admin-invitation-revoke",
    ),
    path("admin/reviewers/", AdminReviewerListView.as_view(), name="auth-admin-reviewers"),
    path(
        "admin/reviewers/<uuid:reviewer_id>/status/",
        AdminReviewerStatusView.as_view(),
        name="auth-admin-reviewer-status",
    ),
]
