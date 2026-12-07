"""Role-based access control decorators and mixins."""
from functools import wraps

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from .models import Role


def _check(user, roles):
    if not user.is_authenticated:
        return False
    if user.is_superuser or user.role == Role.ADMIN:
        return True
    return user.role in roles


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            user = request.user
            if not user.is_authenticated:
                return redirect("accounts:login")
            if not _check(user, roles):
                if user.role == Role.STUDENT:
                    raise PermissionDenied("Students cannot access this page.")
                messages.error(request, "You do not have permission to access that page.")
                raise PermissionDenied("Insufficient permissions.")
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


admin_required = role_required(Role.ADMIN)
staff_required = role_required(Role.ADMIN, Role.LIBRARIAN)
student_required = role_required(Role.STUDENT)


def any_role_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:login")
        return view(request, *args, **kwargs)

    return wrapper
