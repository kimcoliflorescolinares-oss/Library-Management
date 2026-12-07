"""Shared template context: library status, unread notifications, branding."""
from django.conf import settings

from apps.notifications.models import Notification
from apps.schedules.services import get_library_status


def librix_context(request):
    context = {
        "SYSTEM_NAME": "CSAP LIBRIX",
        "SYSTEM_SUBTITLE": "Library Management System",
        "INSTITUTION": "Colegio de San Antonio de Padua",
        "AI_ENABLED": settings.AI_ENABLED,
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        context["unread_notifications"] = Notification.objects.filter(
            recipient=user, is_read=False
        ).count()
        context["recent_notifications"] = Notification.objects.filter(
            recipient=user
        )[:5]
        try:
            context["library_status"] = get_library_status()
        except Exception:  # pragma: no cover - database not ready yet
            context["library_status"] = None
    return context
