"""Signal handlers that keep notifications in sync with account records."""
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.urls import reverse

from apps.notifications.models import Notification
from apps.notifications.services import notify_staff

from .models import ApprovalStatus, Role, User


@receiver(post_save, sender=User, dispatch_uid="accounts.new_student_notification")
def notify_staff_of_new_student(sender, instance, created, raw=False, **kwargs):
    """Tell every active administrator and librarian about a newly added student.

    Runs for self-registration, the Django admin, management commands and any
    future staff-facing "add student" form, so the bell never misses a record.
    """
    if not created or raw or instance.role != Role.STUDENT:
        return

    identifier = instance.student_id or instance.username
    if instance.approval_status == ApprovalStatus.PENDING:
        title = "New student registration"
        message = (
            f"{instance.full_name} ({identifier}) registered and needs approval."
        )
        link = reverse("accounts:student_list") + "?status=pending"
    else:
        title = "New student added"
        message = (
            f"{instance.full_name} ({identifier}) was added to the library system "
            f"as {instance.get_approval_status_display().lower()}."
        )
        link = reverse("accounts:student_detail", args=[instance.pk])

    notify_staff(title, message, kind=Notification.Kind.ACCOUNT, link=link)
