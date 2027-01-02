"""Explicit single-case re-evaluation after reviewed policy changes."""
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from integration.reviewer_service import evaluate_and_persist_reviewer_results
from integration.service import get_primary_client


class Command(BaseCommand):
    help = "Republish Sprint 3 for one case without rerunning OCR, package matching or RFI."

    def add_arguments(self, parser):
        parser.add_argument("--case-id", required=True, type=UUID)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if not options["apply"]:
            raise CommandError("No changes made. Verify the target environment and specify --apply.")
        case = str(options["case_id"])
        if not evaluate_and_persist_reviewer_results(get_primary_client(), case):
            raise CommandError("Not published. Check case identity, jobs, document and policy readiness.")
        self.stdout.write(f"Published evaluation for {case}. Check review status before making a decision.")
