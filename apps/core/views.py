import json
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.models import ApprovalStatus, Role, User
from apps.accounts.permissions import admin_required, staff_required, student_required
from apps.attendance.models import Attendance
from apps.audit.models import AuditLog
from apps.audit.services import log_action
from apps.core.utils import day_start, month_bounds
from apps.books.models import Book, BookCategory, BookCopy
from apps.circulation.models import BorrowTransaction, BorrowTransactionItem, Reservation
from apps.notifications.models import Announcement, Notification
from apps.schedules.models import LibraryHoliday, LibrarySchedule
from apps.schedules.services import get_library_status

from .backup import backup_path, create_backup, restore_backup
from .forms import SystemSettingsForm
from .models import BackupRecord, SystemSetting

DEFAULT_SETTINGS = [
    ("library_name", "CSAP LIBRIX", "Library name"),
    ("borrow_limit", "3", "Borrowing limit per student"),
    ("loan_days", "7", "Loan period (days)"),
    ("reservation_hold_days", "2", "Reservation hold (days)"),
    ("attendance_requires_open", "true",
     "Require the library to be open for QR attendance (true/false)"),
    ("ai_enabled", "true", "Enable the AI Library Assistant (true/false)"),
    ("announcement_banner", "", "Message shown on the sign-in page"),
]


def ensure_default_settings():
    for key, value, label in DEFAULT_SETTINGS:
        SystemSetting.objects.get_or_create(
            key=key, defaults={"value": value, "label": label},
        )


# ---------------------------------------------------------------------------
# Public homepage
# ---------------------------------------------------------------------------
def home(request):
    status = get_library_status()
    featured = Book.objects.active().with_availability().order_by("-created_at")[:6]
    return render(request, "home.html", {
        "status": status,
        "featured_books": featured,
        "announcements": Announcement.objects.filter(is_active=True)[:3],
        "schedules": LibrarySchedule.objects.all(),
        "stats": {
            "books": Book.objects.active().count(),
            "copies": BookCopy.objects.count(),
            "students": User.objects.filter(role=Role.STUDENT,
                                            approval_status=ApprovalStatus.APPROVED).count(),
        },
    })


@login_required
def dashboard(request):
    user = request.user
    if user.is_administrator:
        return redirect("core:admin_dashboard")
    if user.is_librarian:
        return redirect("core:librarian_dashboard")
    return redirect("core:student_dashboard")


def _driverless_bar_data():
    """Placeholder to keep chart helpers importable."""
    return []


# ---------------------------------------------------------------------------
# Administrator dashboard
# ---------------------------------------------------------------------------
@admin_required
def admin_dashboard(request):
    today = timezone.localdate()
    start = today - timedelta(days=13)
    attendance_rows = (
        Attendance.objects.filter(date__gte=start)
        .values("date").annotate(total=Count("id")).order_by("date")
    )
    attendance_map = {row["date"]: row["total"] for row in attendance_rows}
    attendance_labels = [(start + timedelta(days=i)) for i in range(14)]
    attendance_series = [attendance_map.get(day, 0) for day in attendance_labels]

    course_rows = list(
        User.objects.filter(role=Role.STUDENT, course__isnull=False)
        .values("course__name").annotate(total=Count("id")).order_by("-total")[:9]
    )

    borrow_start = today - timedelta(days=29)
    borrow_times = BorrowTransaction.objects.filter(
        status__in=[BorrowTransaction.Status.ACTIVE,
                    BorrowTransaction.Status.RETURNED],
        requested_at__gte=day_start(borrow_start),
    ).values_list("requested_at", flat=True)
    borrow_map = {}
    for requested_at in borrow_times:
        local_day = timezone.localtime(requested_at).date()
        borrow_map[local_day] = borrow_map.get(local_day, 0) + 1
    borrow_labels = [(today - timedelta(days=i)) for i in range(29, -1, -1)]
    borrow_series = [borrow_map.get(day, 0) for day in borrow_labels]

    context = {
        "status": get_library_status(),
        "stats": {
            "students": User.objects.filter(role=Role.STUDENT).count(),
            "students_active": User.objects.filter(
                role=Role.STUDENT, approval_status=ApprovalStatus.APPROVED,
                is_active=True).count(),
            "librarians": User.objects.filter(role=Role.LIBRARIAN).count(),
            "books": Book.objects.active().count(),
            "copies": BookCopy.objects.count(),
            "available_copies": BookCopy.objects.filter(
                status=BookCopy.Status.AVAILABLE).count(),
            "borrowed": BorrowTransactionItem.objects.filter(
                returned_at__isnull=True,
                transaction__status=BorrowTransaction.Status.ACTIVE).count(),
            "visitors_today": Attendance.objects.filter(date=today).count(),
            "inside": Attendance.objects.filter(status=Attendance.Status.INSIDE).count(),
            "pending_registrations": User.objects.filter(
                role=Role.STUDENT, approval_status=ApprovalStatus.PENDING).count(),
            "pending_requests": BorrowTransaction.objects.filter(
                status=BorrowTransaction.Status.REQUESTED).count(),
            "overdue": BorrowTransaction.objects.filter(
                status=BorrowTransaction.Status.ACTIVE, due_date__lt=today).count(),
        },
        "attendance_labels": json.dumps([d.strftime("%b %d") for d in attendance_labels]),
        "attendance_series": json.dumps(attendance_series),
        "borrow_labels": json.dumps([d.strftime("%b %d") for d in borrow_labels]),
        "borrow_series": json.dumps(borrow_series),
        "course_labels": json.dumps([row["course__name"] for row in course_rows]),
        "course_series": json.dumps([row["total"] for row in course_rows]),
        "recent_attendance": Attendance.objects.select_related(
            "student", "student__course")[:8],
        "recent_transactions": BorrowTransaction.objects.select_related(
            "student", "book")[:8],
        "recent_activity": AuditLog.objects.select_related("actor")[:8],
        "pending_students": User.objects.filter(
            role=Role.STUDENT, approval_status=ApprovalStatus.PENDING
        ).select_related("course")[:5],
        "announcements": Announcement.objects.filter(is_active=True)[:3],
    }
    return render(request, "dashboard/admin_dashboard.html", context)


# ---------------------------------------------------------------------------
# Librarian dashboard
# ---------------------------------------------------------------------------
@staff_required
def librarian_dashboard(request):
    today = timezone.localdate()
    transactions_today = BorrowTransaction.objects.filter(borrow_date=today)
    returns = BorrowTransaction.objects.filter(returned_at__gte=day_start(today))
    context = {
        "status": get_library_status(),
        "stats": {
            "visitors_today": Attendance.objects.filter(date=today).count(),
            "inside": Attendance.objects.filter(status=Attendance.Status.INSIDE).count(),
            "pending_requests": BorrowTransaction.objects.filter(
                status=BorrowTransaction.Status.REQUESTED).count(),
            "active_loans": BorrowTransaction.objects.filter(
                status=BorrowTransaction.Status.ACTIVE).count(),
            "overdue": BorrowTransaction.objects.filter(
                status=BorrowTransaction.Status.ACTIVE, due_date__lt=today).count(),
            "borrowed_today": transactions_today.count(),
            "returned_today": returns.count(),
            "reservations_pending": Reservation.objects.filter(
                status=Reservation.Status.PENDING).count(),
            "students_total": User.objects.filter(
                role=Role.STUDENT, approval_status=ApprovalStatus.APPROVED).count(),
        },
        "today_attendance": Attendance.objects.filter(date=today).select_related(
            "student", "student__course")[:15],
        "recent_activity": AuditLog.objects.select_related("actor")[:6],
        "recent_transactions": BorrowTransaction.objects.select_related(
            "student", "book")[:6],
        "pending_requests": BorrowTransaction.objects.filter(
            status=BorrowTransaction.Status.REQUESTED).select_related(
            "student", "book")[:6],
        "inside_visits": Attendance.objects.filter(
            status=Attendance.Status.INSIDE).select_related("student")[:8],
        "returns_today": returns.select_related("student", "book")[:5],
    }
    return render(request, "dashboard/librarian_dashboard.html", context)


# ---------------------------------------------------------------------------
# Student dashboard
# ---------------------------------------------------------------------------
@student_required
def student_dashboard(request):
    today = timezone.localdate()
    user = request.user
    active = BorrowTransaction.objects.filter(
        student=user, status=BorrowTransaction.Status.ACTIVE
    ).select_related("book")
    context = {
        "status": get_library_status(),
        "active_loans": active,
        "reservations": Reservation.objects.filter(
            student=user,
            status__in=[Reservation.Status.PENDING, Reservation.Status.READY],
        ).select_related("book"),
        "recent_attendance": user.attendance_records.all()[:5],
        "notifications": Notification.objects.filter(recipient=user)[:5],
        "new_books": Book.objects.active().with_availability().order_by("-created_at")[:6],
        "open_visit": user.attendance_records.filter(
            status=Attendance.Status.INSIDE).first(),
        "attendance_month_count": user.attendance_records.filter(
            time_in__gte=month_bounds(today.year, today.month)[0],
            time_in__lt=month_bounds(today.year, today.month)[1],
        ).count(),
        "overdue_count": active.filter(due_date__lt=today).count(),
    }
    return render(request, "dashboard/student_dashboard.html", context)


# ---------------------------------------------------------------------------
# System settings, backup and restore (administrator only)
# ---------------------------------------------------------------------------
@admin_required
def system_settings(request):
    ensure_default_settings()
    if request.method == "POST":
        for key in list(request.POST.keys()):
            if key in {"csrfmiddlewaretoken"}:
                continue
            SystemSetting.objects.filter(key=key).update(value=request.POST.get(key, ""))
        log_action(request, "settings.update", "Updated system settings")
        messages.success(request, "System settings saved.")
        return redirect("core:system_settings")
    form = SystemSettingsForm()
    return render(request, "dashboard/system_settings.html", {
        "form": form,
        "ai_key_configured": bool(settings.OPENAI_API_KEY),
        "ai_model": settings.OPENAI_MODEL,
        "settings_objects": SystemSetting.objects.all(),
    })


@admin_required
def backups(request):
    if request.method == "POST":
        notes = (request.POST.get("notes") or "").strip()
        record = create_backup(user=request.user, notes=notes)
        log_action(request, "backup.create", f"Created {record.filename}", target=record)
        messages.success(request, f"Backup {record.filename} created.")
        return redirect("core:backups")
    return render(request, "dashboard/backups.html", {
        "backups": BackupRecord.objects.select_related("created_by"),
        "backup_dir": "backups/",
    })


@admin_required
def backup_download(request, pk):
    record = get_object_or_404(BackupRecord, pk=pk)
    path = backup_path(record.filename)
    if path is None:
        messages.error(request, "Backup file is missing on disk.")
        return redirect("core:backups")
    log_action(request, "backup.download", record.filename, target=record)
    return FileResponse(open(path, "rb"), as_attachment=True,
                        filename=record.filename,
                        content_type="application/json")


@admin_required
def backup_restore(request, pk):
    record = get_object_or_404(BackupRecord, pk=pk)
    if request.method == "POST":
        confirm = (request.POST.get("confirm") or "").strip()
        if confirm != record.filename:
            messages.error(request, "Type the exact backup filename to confirm the restore.")
            return redirect("core:backups")
        try:
            restore_backup(record)
            log_action(request, "backup.restore", f"Restored {record.filename}", target=record)
            messages.success(request, f"Database restored from {record.filename}.")
        except Exception as exc:
            messages.error(request, f"Restore failed: {exc}")
    return redirect("core:backups")


# ---------------------------------------------------------------------------
# JSON endpoints
# ---------------------------------------------------------------------------
def api_status(request):
    return JsonResponse(get_library_status().to_dict())


def api_catalog(request):
    query = (request.GET.get("q") or "").strip()
    qs = Book.objects.active().with_availability()
    if query:
        qs = qs.filter(Q(title__icontains=query) | Q(author__icontains=query)
                       | Q(category__name__icontains=query))
    data = [
        {
            "id": book.pk, "title": book.title, "author": book.author,
            "isbn": book.isbn, "category": book.category.name,
            "available": book.available_copies, "total": book.total_copies,
        }
        for book in qs[:25]
    ]
    return JsonResponse({"ok": True, "count": len(data), "results": data})


@login_required
def api_summary(request):
    user = request.user
    if user.is_student:
        payload = {
            "active_loans": BorrowTransaction.objects.filter(
                student=user, status=BorrowTransaction.Status.ACTIVE).count(),
            "inside": user.attendance_records.filter(
                status=Attendance.Status.INSIDE).count(),
            "reservations": Reservation.objects.filter(
                student=user, status__in=[Reservation.Status.PENDING,
                                          Reservation.Status.READY]).count(),
        }
    else:
        payload = {
            "inside": Attendance.objects.filter(status=Attendance.Status.INSIDE).count(),
            "pending_requests": BorrowTransaction.objects.filter(
                status=BorrowTransaction.Status.REQUESTED).count(),
            "overdue": BorrowTransaction.objects.filter(
                status=BorrowTransaction.Status.ACTIVE,
                due_date__lt=timezone.localdate()).count(),
        }
    return JsonResponse({"ok": True, "library": get_library_status().to_dict(),
                         "summary": payload})


# ---------------------------------------------------------------------------
# Error handlers
# ---------------------------------------------------------------------------
def error_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def error_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def error_500(request):
    return render(request, "errors/500.html", status=500)
