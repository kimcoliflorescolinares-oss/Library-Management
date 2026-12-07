from django import template

register = template.Library()


@register.filter
def status_badge(value):
    return {
        "open": "success",
        "lunch": "warning",
        "closed": "secondary",
        "inside": "success",
        "completed": "secondary",
        "auto_closed": "dark",
        "pending": "warning",
        "approved": "info",
        "rejected": "danger",
        "requested": "warning",
        "active": "primary",
        "returned": "success",
        "cancelled": "secondary",
        "ready": "info",
        "fulfilled": "success",
        "expired": "dark",
        "available": "success",
        "borrowed": "primary",
        "reserved": "info",
        "damaged": "warning",
        "lost": "danger",
    }.get(str(value), "secondary")


@register.filter
def initials(user):
    try:
        return (user.first_name[:1] + user.last_name[:1]).upper() or "U"
    except Exception:
        return "U"
