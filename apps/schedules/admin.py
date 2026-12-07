from django.contrib import admin

from .models import LibraryHoliday, LibrarySchedule


@admin.register(LibrarySchedule)
class LibraryScheduleAdmin(admin.ModelAdmin):
    list_display = ("day_of_week", "is_open", "morning_start", "morning_end",
                    "afternoon_start", "afternoon_end")
    list_editable = ("is_open",)


@admin.register(LibraryHoliday)
class LibraryHolidayAdmin(admin.ModelAdmin):
    list_display = ("date", "name", "kind", "is_closed")
    list_filter = ("kind", "is_closed")
