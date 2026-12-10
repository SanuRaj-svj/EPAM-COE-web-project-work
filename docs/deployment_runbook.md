# Deployment Runbook

## Startup

1. Apply the environment and secret configuration.
2. Build and start PostgreSQL.
3. Start web and worker containers.
4. Confirm migrations and health.
5. Verify metrics authentication.

## Failure recovery

If web startup fails, inspect Gunicorn and Django logs first. If migrations
fail, stop web rollout and inspect the migration mismatch. Do not silently
rerun destructive migrations.

If a worker fails, rerun:

```powershell
docker compose exec worker python backend/manage.py process_policy_jobs --limit 10 --retry-failed
```

If a job reaches three attempts, it remains failed and requires operator
review. Check document storage, OCR/LLM credentials and source PDF integrity.

## Backup and restore

Create PostgreSQL backups before migrations and policy-version imports.
Use the platform's encrypted storage for backups. Restore to staging first,
run migrations/tests, and verify one sample policy and review record.
