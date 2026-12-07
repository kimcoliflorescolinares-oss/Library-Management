"""Create the CSAP LIBRIX administrator account.

Usage:
    python manage.py create_admin --username admin --email admin@csap.edu.ph \
        --password 'StrongPass123' --first-name Library --last-name Administrator
"""
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import ApprovalStatus, Role, User


class Command(BaseCommand):
    help = "Create or update a CSAP LIBRIX administrator account."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--email", required=True)
        parser.add_argument("--password", required=True)
        parser.add_argument("--first-name", default="Library")
        parser.add_argument("--last-name", default="Administrator")

    def handle(self, *args, **options):
        if User.objects.filter(username__iexact=options["username"]).exists():
            raise CommandError("That username already exists.")
        if User.objects.filter(email__iexact=options["email"]).exists():
            raise CommandError("That email is already registered.")
        user = User.objects.create_superuser(
            username=options["username"],
            email=options["email"],
            password=options["password"],
            first_name=options["first_name"],
            last_name=options["last_name"],
        )
        user.role = Role.ADMIN
        user.approval_status = ApprovalStatus.APPROVED
        user.save()
        self.stdout.write(self.style.SUCCESS(
            f"Administrator '{user.username}' created. Sign in at /accounts/login/."
        ))
