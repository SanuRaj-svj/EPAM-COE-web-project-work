from django.urls import path
from rfi_api.views import GenerateRFIView, HealthView

urlpatterns = [
    path("api/health/", HealthView.as_view(), name="health"),
    path("api/rfi/generate/", GenerateRFIView.as_view(), name="generate-rfi"),
]
