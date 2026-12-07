from django.contrib import admin

from .models import LoginAttempt, StudentQRCode, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("username", "full_name", "role", "student_id", "course",
                    "approval_status", "is_active")
    list_filter = ("role", "approval_status", "is_active", "course")
    search_fields = ("username", "email", "student_id", "first_name", "last_name")


@admin.register(StudentQRCode)
class StudentQRCodeAdmin(admin.ModelAdmin):
    list_display = ("student", "token", "is_active", "issued_at", "rotated_at")
    search_fields = ("student__student_id", "student__last_name")


@admin.register(LoginAttempt)
class LoginAttemptAdmin(admin.ModelAdmin):
    list_display = ("username", "ip_address", "successful", "created_at")
    list_filter = ("successful",)
