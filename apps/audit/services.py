"""Central audit trail helper used by every administrative action."""

from .models import AuditLog


def client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_action(request, action, description="", target=None, actor=None):
    target_model = ""
    target_id = ""
    if target is not None:
        target_model = target.__class__.__name__
        target_id = str(getattr(target, "pk", "") or "")
    return AuditLog.objects.create(
        actor=actor if actor is not None else (
            request.user if request and request.user.is_authenticated else None
        ),
        action=action,
        description=description,
        target_model=target_model,
        target_id=target_id,
        ip_address=client_ip(request),
    )
