# Intake and human-review helpers

This package contains the intake and human-review functions used by the Django API pipeline. `intake.py` creates or updates a case and uploads source medical documents to Supabase. `human_review.py` exposes the review queue, applies decisions and releases a case to PII masking when review is complete. Pipeline execution is managed by `backend/integration/pipeline.py` and is not started from a notebook or subprocess runner.
