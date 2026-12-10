from django.urls import include, path

urlpatterns = [
    path("api/", include("rfi_api.urls")),
    path("api/policy/v1/", include("policy_intelligence.urls")),
]
