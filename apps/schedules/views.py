from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.permissions import admin_required
from apps.audit.services import log_action

from .forms import HolidayForm, ScheduleForm
from .models import LibraryHoliday, LibrarySchedule
from .services import get_library_status


def schedule_public(request):
    schedules = LibrarySchedule.objects.all()
    holidays = LibraryHoliday.objects.filter(date__gte=timezone.localdate())
    from apps.notifications.models import Announcement
    return render(request, "schedules/schedule_public.html", {
        "schedules": schedules,
        "holidays": holidays,
        "status": get_library_status(),
        "announcements": Announcement.objects.filter(is_active=True)[:5],
    })


@admin_required
def schedule_manage(request, pk):
    schedule = get_object_or_404(LibrarySchedule, pk=pk)
    if request.method == "POST":
        form = ScheduleForm(request.POST, instance=schedule)
        if form.is_valid():
            form.save()
            log_action(request, "schedule.update",
                       f"Updated {schedule.get_day_of_week_display()} schedule",
                       target=schedule)
            messages.success(request, f"{schedule.get_day_of_week_display()} schedule updated.")
            return redirect("schedules:schedule_manage_list")
    else:
        form = ScheduleForm(instance=schedule)
    return render(request, "schedules/schedule_form.html", {
        "form": form, "schedule": schedule,
    })


@admin_required
def schedule_manage_list(request):
    return render(request, "schedules/schedule_manage.html", {
        "schedules": LibrarySchedule.objects.all(),
        "status": get_library_status(),
    })


@admin_required
def holiday_list(request):
    holidays = LibraryHoliday.objects.all()
    form = HolidayForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        holiday = form.save()
        log_action(request, "holiday.create", f"Added {holiday.name} on {holiday.date}",
                   target=holiday)
        messages.success(request, "Holiday / closure saved.")
        return redirect("schedules:holiday_list")
    return render(request, "schedules/holiday_list.html", {
        "holidays": holidays, "form": form,
    })


@admin_required
def holiday_delete(request, pk):
    holiday = get_object_or_404(LibraryHoliday, pk=pk)
    if request.method == "POST":
        log_action(request, "holiday.delete", f"Deleted {holiday.name}", target=holiday)
        holiday.delete()
        messages.success(request, "Holiday removed.")
    return redirect("schedules:holiday_list")
