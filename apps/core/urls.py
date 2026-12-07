from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("admin/", views.admin_dashboard, name="admin_dashboard"),
    path("librarian/", views.librarian_dashboard, name="librarian_dashboard"),
    path("student/", views.student_dashboard, name="student_dashboard"),
    path("settings/", views.system_settings, name="system_settings"),
    path("backups/", views.backups, name="backups"),
    path("backups/<int:pk>/download/", views.backup_download, name="backup_download"),
    path("backups/<int:pk>/restore/", views.backup_restore, name="backup_restore"),
]
