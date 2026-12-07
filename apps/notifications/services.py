"""Notification helpers."""
from apps.accounts.models import Role, User

from .models import Notification


def notify(user, title, message, kind=Notification.Kind.SYSTEM, link=""):
    if user is None:
        return None
    return Notification.objects.create(
        recipient=user, title=title, message=message, kind=kind, link=link,
    )


def notify_many(users, title, message, kind=Notification.Kind.SYSTEM, link=""):
    return [
        Notification(recipient=user, title=title, message=message, kind=kind, link=link)
        for user in users
    ]


def notify_staff(title, message, kind=Notification.Kind.SYSTEM, link=""):
    staff = User.objects.filter(role__in=[Role.ADMIN, Role.LIBRARIAN], is_active=True)
    Notification.objects.bulk_create(notify_many(list(staff), title, message, kind, link))
