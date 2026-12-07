from django.urls import path

from . import views

app_name = "courses"

urlpatterns = [
    path("", views.course_list, name="course_list"),
    path("new/", views.course_create, name="course_create"),
    path("<int:pk>/edit/", views.course_edit, name="course_edit"),
    path("<int:pk>/toggle/", views.course_toggle, name="course_toggle"),
]
