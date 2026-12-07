from django.urls import path

from . import views

app_name = "schedules"

urlpatterns = [
    path("", views.schedule_public, name="schedule_public"),
    path("manage/", views.schedule_manage_list, name="schedule_manage_list"),
    path("manage/<int:pk>/", views.schedule_manage, name="schedule_manage"),
    path("holidays/", views.holiday_list, name="holiday_list"),
    path("holidays/<int:pk>/delete/", views.holiday_delete, name="holiday_delete"),
]
