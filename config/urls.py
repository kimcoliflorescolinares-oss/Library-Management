from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.core import views as core_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", core_views.home, name="home"),
    path("accounts/", include("apps.accounts.urls")),
    path("dashboard/", include("apps.core.urls")),
    path("courses/", include("apps.courses.urls")),
    path("catalog/", include("apps.books.urls")),
    path("circulation/", include("apps.circulation.urls")),
    path("attendance/", include("apps.attendance.urls")),
    path("schedule/", include("apps.schedules.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("assistant/", include("apps.ai_assistant.urls")),
    path("reports/", include("apps.reports.urls")),
    path("audit/", include("apps.audit.urls")),
    path("api/", include("apps.core.api_urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.BASE_DIR / "static")

handler403 = "apps.core.views.error_403"
handler404 = "apps.core.views.error_404"
handler500 = "apps.core.views.error_500"
