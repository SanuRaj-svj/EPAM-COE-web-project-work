# Production Deployment

## Required configuration

- `DJANGO_SETTINGS_MODULE=config.settings.production`
- A strong `DJANGO_SECRET_KEY`
- `DJANGO_ALLOWED_HOSTS`
- PostgreSQL `DATABASE_URL`
- `RFI_API_KEY`
- `SUPABASE_URL` and `SUPABASE_SERVICE_KEY`
- Private policy document bucket
- `GEMINI_API_KEY` if LLM extraction is enabled

Never expose service-role or Gemini credentials to browser or client code.

## Docker deployment

```powershell
docker compose build
docker compose up -d
docker compose ps
docker compose logs --tail=100 web
```

The web service applies migrations before Gunicorn starts. The worker service
polls queued extraction jobs every 30 seconds.

## Staging validation

1. Run `python backend/manage.py check --deploy`.
2. Verify `/api/health/`.
3. Run policy and API test suites.
4. Upload a non-sensitive PDF and verify the extraction status.
5. Approve a non-sensitive clause and verify downstream search.
6. Exercise failed-job and retry behavior.

## Rollback

1. Scale web and worker to zero.
2. Deploy the previous container image and environment.
3. Restore the database from the matching backup when migration rollback is
   required.
4. Re-enable web and worker only after health checks pass.
