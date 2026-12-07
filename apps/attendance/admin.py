from django.contrib import admin

from .models import Attendance, AttendanceLog, LibraryQRCode


@admin.register(LibraryQRCode)
class LibraryQRCodeAdmin(admin.ModelAdmin):
    list_display = ("label", "token", "is_active", "created_at", "rotated_at")


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("student", "date", "time_in", "time_out", "status",
                    "time_in_method", "time_out_method")
    list_filter = ("status", "time_in_method", "date")
    search_fields = ("student__last_name", "student__student_id")


@admin.register(AttendanceLog)
class AttendanceLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "student", "method", "action", "success", "reason")
    list_filter = ("success", "method")
