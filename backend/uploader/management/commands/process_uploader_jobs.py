import time

from django.core.management.base import BaseCommand

from uploader.job_queue import cleanup_old_completed_jobs, process_pending_jobs


class Command(BaseCommand):
    help = "Process durable uploader OCR, page-reprocess, PII, extraction, and RFI jobs, and purge old completed jobs."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=20)
        parser.add_argument("--case-id", type=str, default=None)
        parser.add_argument("--retry-failed", action="store_true")
        parser.add_argument("--retention-days", type=int, default=7)
        parser.add_argument("--watch", action="store_true", help="Continuously poll for queued jobs.")
        parser.add_argument("--interval", type=float, default=5.0, help="Polling interval in seconds when --watch is set.")

    def handle(self, *args, **options):
        limit = max(1, options["limit"])
        case_id = options["case_id"]
        retry_failed = bool(options["retry_failed"])
        retention_days = max(1, int(options["retention_days"]))
        watch = bool(options["watch"])
        interval = max(1.0, float(options["interval"]))

        while True:
            results = process_pending_jobs(
                limit=limit,
                case_id=case_id,
                retry_failed=retry_failed,
            )
            purged = cleanup_old_completed_jobs(retention_days=retention_days)
            if results or purged:
                self.stdout.write(f"Processed {len(results)} job(s); purged {purged} expired job(s).")
            if not watch:
                break
            time.sleep(interval)
