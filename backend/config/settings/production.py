import os

from django.core.exceptions import ImproperlyConfigured

from .base import *


DEBUG = False

if not os.getenv("DJANGO_SECRET_KEY") or SECRET_KEY.startswith(
    ("dev-only-", "replace-with-")
):
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY to a strong production secret.")
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("Set DJANGO_ALLOWED_HOSTS for production.")
if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured(
        "Production requires DATABASE_URL configured for PostgreSQL."
    )

SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_SSL_REDIRECT = os.getenv(
    "SECURE_SSL_REDIRECT",
    "true",
).lower() == "true"
SECURE_HSTS_SECONDS = int(
    os.getenv("SECURE_HSTS_SECONDS", str(60 * 60 * 24 * 365))
)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

SENTRY_DSN = os.getenv("SENTRY_DSN", "").strip()
if SENTRY_DSN:
    try:
        import sentry_sdk
        from sentry_sdk.integrations.django import DjangoIntegration

        sentry_sdk.init(
            dsn=SENTRY_DSN,
            integrations=[DjangoIntegration()],
            traces_sample_rate=float(
                os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1")
            ),
            send_default_pii=False,
        )
    except ImportError:
        raise ImproperlyConfigured(
            "SENTRY_DSN is configured but sentry-sdk is not installed."
        )
