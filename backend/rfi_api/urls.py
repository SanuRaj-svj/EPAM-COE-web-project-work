from django.urls import path
from .views import (
    GenerateRFIView,
    HealthView,
    HumanReviewView,
    PipelineMetricsView,
)

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("rfi/generate/", GenerateRFIView.as_view(), name="generate-rfi"),
    path("pipeline/review/", HumanReviewView.as_view(), name="pipeline-review"),
    path("metrics/", PipelineMetricsView.as_view(), name="pipeline-metrics"),
]
