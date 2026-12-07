"""Attach the server-authoritative library status to every request."""
from apps.schedules.services import get_library_status


class LibraryStatusMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.library_status = None
        if getattr(request, "user", None) is not None and request.user.is_authenticated:
            try:
                request.library_status = get_library_status()
            except Exception:  # database may not be migrated yet
                request.library_status = None
        return self.get_response(request)
