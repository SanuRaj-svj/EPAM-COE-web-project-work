import getpass

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create or update a policy reviewer or approver account."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--email", default="")
        parser.add_argument(
            "--role",
            choices=["policy_reviewer", "policy_approver"],
            required=True,
        )
        parser.add_argument("--password")
        parser.add_argument(
            "--superuser",
            action="store_true",
            help="Grant Django superuser privileges.",
        )

    def handle(self, *args, **options):
        username = options["username"].strip()
        role_name = options["role"]
        password = options["password"]

        if not username:
            raise CommandError("--username cannot be empty.")

        if password is None:
            password = getpass.getpass(
                f"Password for policy user '{username}': "
            )
        if not password:
            raise CommandError("A non-empty password is required.")

        group = Group.objects.get(name=role_name)
        user, created = User.objects.get_or_create(
            username=username,
            defaults={"email": options["email"]},
        )
        user.email = options["email"] or user.email
        user.is_active = True
        if options["superuser"]:
            user.is_superuser = True
            user.is_staff = True
        user.set_password(password)
        user.save()
        user.groups.add(group)

        action = "Created" if created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"{action} {username} and assigned role {role_name}."
            )
        )
