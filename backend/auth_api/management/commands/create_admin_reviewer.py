import getpass
import uuid

from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from auth_api.repository import create_reviewer, get_reviewer_by_email, normalize_email
from integration.service import get_primary_client


class Command(BaseCommand):
    help = "Bootstrap the first active administrator reviewer account in Supabase."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True, help="Official email address for the administrator.")
        parser.add_argument("--full-name", required=True, help="Administrator full name.")
        parser.add_argument("--contact-number", required=True, help="Administrator contact number.")
        parser.add_argument("--organization", required=True, help="Organization name.")
        parser.add_argument("--department", required=True, help="Department name.")
        parser.add_argument("--employee-id", default="", help="Optional employee ID.")
        parser.add_argument(
            "--password",
            default=None,
            help="Password (omit to enter interactively without echoing).",
        )

    def handle(self, *args, **options):
        email = normalize_email(options["email"])
        try:
            validate_email(email)
        except DjangoValidationError as exc:
            raise CommandError("Invalid email address.") from exc

        full_name = str(options["full_name"]).strip()
        contact_number = str(options["contact_number"]).strip()
        organization_name = str(options["organization"]).strip()
        department = str(options["department"]).strip()
        employee_id = str(options.get("employee_id") or "").strip() or None

        if not all([full_name, contact_number, organization_name, department]):
            raise CommandError(
                "full-name, contact-number, organization, and department cannot be empty."
            )

        password = options.get("password")
        if password is None:
            password = getpass.getpass("Admin password: ")
            confirm = getpass.getpass("Confirm admin password: ")
            if password != confirm:
                raise CommandError("Passwords do not match.")

        try:
            validate_password(password)
        except DjangoValidationError as exc:
            raise CommandError("Password validation failed: " + "; ".join(exc.messages)) from exc

        sb = get_primary_client()
        if get_reviewer_by_email(sb, email):
            raise CommandError(f"A reviewer account already exists for {email}.")

        created = create_reviewer(
            sb,
            {
                "reviewer_id": str(uuid.uuid4()),
                "official_email": email,
                "password_hash": make_password(password),
                "full_name": full_name,
                "contact_number": contact_number,
                "organization_name": organization_name,
                "department": department,
                "employee_id": employee_id,
                "role": "ADMIN",
                "account_status": "ACTIVE",
            },
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Administrator account created for {created['official_email']} "
                f"(reviewer_id={created['reviewer_id']})."
            )
        )
