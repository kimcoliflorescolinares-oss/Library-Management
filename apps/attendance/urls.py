from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    # Student
    path("my-qr/", views.my_qr, name="my_qr"),
    path("my-qr/regenerate/", views.regenerate_qr, name="regenerate_qr"),
    path("scan/", views.mobile_scan, name="mobile_scan"),
    path("scan/verify/", views.verify_scan, name="verify_scan"),
    path("my-history/", views.my_history, name="my_history"),
    # Staff
    path("staff-scanner/", views.staff_scanner, name="staff_scanner"),
    path("staff-scan/preview/", views.staff_preview, name="staff_preview"),
    path("staff-scan/confirm/", views.staff_confirm, name="staff_confirm"),
    path("entrance-qr/", views.entrance_qr, name="entrance_qr"),
    path("entrance-qr/data/", views.entrance_qr_data, name="entrance_qr_data"),
    path("entrance-qr/rotate/", views.rotate_entrance_qr, name="rotate_entrance_qr"),
    path("records/", views.attendance_list, name="attendance_list"),
    path("inside/", views.inside_now, name="inside_now"),
    path("scan-logs/", views.scan_logs, name="scan_logs"),
    path("records/<int:pk>/correct/", views.correct_attendance, name="correct_attendance"),
]
