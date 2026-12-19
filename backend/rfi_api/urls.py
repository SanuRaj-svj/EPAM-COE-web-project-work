from django.urls import path
from .views import (
    CaseEvidenceView,
    GenerateRFIView,
    HealthView,
    HumanReviewView,
    PipelineMetricsView,
    ReviewerCaseDecisionView,
    ReviewerCaseDetailView,
    ReviewerCasesView,
    ReviewerMaskedDocumentPreviewView,
)

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("rfi/generate/", GenerateRFIView.as_view(), name="generate-rfi"),
    path("pipeline/review/", HumanReviewView.as_view(), name="pipeline-review"),
    path("metrics/", PipelineMetricsView.as_view(), name="pipeline-metrics"),
    path("reviewer/cases/", ReviewerCasesView.as_view(), name="reviewer-cases"),
    path("reviewer/cases/<uuid:case_id>/", ReviewerCaseDetailView.as_view(), name="reviewer-case-detail"),
    path("reviewer/cases/<uuid:case_id>/decision/", ReviewerCaseDecisionView.as_view(), name="reviewer-case-decision"),
    path(
        "reviewer/cases/<uuid:case_id>/documents/<uuid:doc_id>/pages/<int:page_number>/masked-image/",
        ReviewerMaskedDocumentPreviewView.as_view(),
        name="reviewer-masked-document-preview",
    ),
    path("cases/<str:case_number>/evidence/", CaseEvidenceView.as_view(), name="case-evidence"),
]
