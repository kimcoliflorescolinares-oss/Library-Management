from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.CSAPLoginView.as_view(), name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("register/", views.register, name="register"),
    path("profile/", views.profile, name="profile"),
    path("students/", views.student_list, name="student_list"),
    path("students/<int:pk>/", views.student_detail, name="student_detail"),
    path("students/<int:pk>/edit/", views.student_edit, name="student_edit"),
    path("students/<int:pk>/approve/", views.student_approve, name="student_approve"),
    path("students/<int:pk>/reject/", views.student_reject, name="student_reject"),
    path("students/<int:pk>/toggle/", views.student_toggle, name="student_toggle"),
    path("staff/", views.staff_list, name="staff_list"),
    path("staff/new/", views.staff_create, name="staff_create"),
    path("staff/<int:pk>/toggle/", views.staff_toggle, name="staff_toggle"),
]
