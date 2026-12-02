from django.urls import path
from rfi_api.views import GenerateRFIView, HealthView

urlpatterns = [
    path("api/rfi/generate/", GenerateRFIView.as_view(), name="generate-rfi"),
]
