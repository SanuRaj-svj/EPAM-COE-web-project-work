from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
import os

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parents[3]
PROJECT_ROOT = BASE_DIR
load_dotenv(PROJECT_ROOT / ".env")

SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "dev-only-change-this-before-deployment",
)
DEBUG = os.getenv("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv(
        "DJANGO_ALLOWED_HOSTS",
        "127.0.0.1,localhost,testserver",
    ).split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "corsheaders",
    "rest_framework",
    "auth_api",
    "rfi_api",
    "uploader",
    "policy_intelligence.apps.PolicyIntelligenceConfig",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "config.audit_middleware.AuditRequestMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = []
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


def _database_from_environment():
    database_url = os.getenv("DATABASE_URL", "").strip()
    connection_max_age = int(os.getenv("DATABASE_CONN_MAX_AGE", "0"))

    if not database_url:
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "backend_runtime.sqlite3",
        }

    try:
        parsed_url = urlsplit(database_url)
        database_port = parsed_url.port
    except ValueError:
        raise ImproperlyConfigured(
            "DATABASE_URL is malformed or contains an invalid port."
        ) from None
    if parsed_url.scheme not in {"postgres", "postgresql"}:
        raise ImproperlyConfigured(
            "DATABASE_URL must use the postgres or postgresql scheme."
        )

    database_name = unquote(parsed_url.path.lstrip("/"))
    if not parsed_url.hostname or not database_name:
        raise ImproperlyConfigured(
            "DATABASE_URL must include a PostgreSQL host and database name."
        )

    query = parse_qs(parsed_url.query)
    options = {}
    for key in ("sslmode", "application_name", "connect_timeout"):
        if query.get(key):
            options[key] = query[key][-1]

    configuration = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": database_name,
        "USER": unquote(parsed_url.username or ""),
        "PASSWORD": unquote(parsed_url.password or ""),
        "HOST": parsed_url.hostname,
        "PORT": database_port or "",
        "CONN_MAX_AGE": connection_max_age,
    }
    if options:
        configuration["OPTIONS"] = options
    return configuration


DATABASES = {"default": _database_from_environment()}
POLICY_DOCUMENT_MAX_UPLOAD_BYTES = int(
    os.getenv("POLICY_DOCUMENT_MAX_UPLOAD_BYTES", str(50 * 1024 * 1024))
)
POLICY_DOCUMENTS_BUCKET = (
    os.getenv("POLICY_DOCUMENTS_BUCKET") or "policy-documents"
).strip()
POLICY_OCR_PROVIDER = os.getenv("POLICY_OCR_PROVIDER", "paddle").strip().lower()
POLICY_OCR_DEVICE = os.getenv("POLICY_OCR_DEVICE", os.getenv("OCR_DEVICE", "cpu")).strip()
POLICY_OCR_LANG = os.getenv("POLICY_OCR_LANG", os.getenv("OCR_LANG", "en")).strip()
POLICY_OCR_MIN_TEXT_CHARACTERS = int(
    os.getenv("POLICY_OCR_MIN_TEXT_CHARACTERS", "40")
)
POLICY_OCR_RENDER_SCALE = float(os.getenv("POLICY_OCR_RENDER_SCALE", "3.0"))
POLICY_OCR_RETRY_SCALE = float(os.getenv("POLICY_OCR_RETRY_SCALE", "1.5"))
POLICY_OCR_MIN_CONFIDENCE = float(
    os.getenv("POLICY_OCR_MIN_CONFIDENCE", "0.35")
)
POLICY_LLM_MAX_ATTEMPTS = max(
    1,
    int(os.getenv("POLICY_LLM_MAX_ATTEMPTS", "3")),
)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://127.0.0.1:5173,http://localhost:5173",
    ).split(",")
    if origin.strip()
]
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CSRF_TRUSTED_ORIGINS",
        "http://127.0.0.1:5173,http://localhost:5173",
    ).split(",")
    if origin.strip()
]

AUTH_COOKIE_SECURE = os.getenv("AUTH_COOKIE_SECURE", "false" if DEBUG else "true").lower() == "true"
AUTH_COOKIE_SAMESITE = os.getenv("AUTH_COOKIE_SAMESITE", "Lax")
CSRF_COOKIE_SAMESITE = AUTH_COOKIE_SAMESITE
CSRF_COOKIE_SECURE = AUTH_COOKIE_SECURE
CSRF_COOKIE_HTTPONLY = False

AUTH_ACCESS_COOKIE_NAME = "claimreview_access"
AUTH_REFRESH_COOKIE_NAME = "claimreview_refresh"
AUTH_ACCESS_TOKEN_MINUTES = int(os.getenv("AUTH_ACCESS_TOKEN_MINUTES", "15"))
AUTH_REFRESH_TOKEN_DAYS = int(os.getenv("AUTH_REFRESH_TOKEN_DAYS", "7"))
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY") or SECRET_KEY
JWT_ALGORITHM = "HS256"
DEFAULT_INVITE_EXPIRY_HOURS = int(os.getenv("DEFAULT_INVITE_EXPIRY_HOURS", "72"))

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "auth_api.authentication.ReviewerCookieJWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.FormParser",
        "rest_framework.parsers.MultiPartParser",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": os.getenv("API_ANON_THROTTLE_RATE", "100/hour"),
        "user": os.getenv("API_USER_THROTTLE_RATE", "1000/hour"),
    },
}

LOG_LEVEL = os.getenv("DJANGO_LOG_LEVEL", "INFO").upper()
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
    },
}
