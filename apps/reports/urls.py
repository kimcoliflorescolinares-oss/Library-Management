from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("", views.report_index, name="index"),
    path("attendance/", views.attendance_report, name="attendance"),
    path("inventory/", views.inventory_report, name="inventory"),
    path("circulation/", views.circulation_report, name="circulation"),
    path("reservations/", views.reservations_report, name="reservations"),
]
