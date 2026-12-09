from django.urls import include, path

urlpatterns = [
    path("api/", include("rfi_api.urls")),
]
