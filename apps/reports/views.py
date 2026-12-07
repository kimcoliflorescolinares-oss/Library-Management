"""Printable and downloadable reports built from live database rows."""
from datetime import timedelta

from datetime import date

from django.db.models import Count, Q
from django.shortcuts import render
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.accounts.permissions import staff_required
from apps.attendance.models import Attendance
from apps.books.models import Book, BookCategory, BookCopy
from apps.circulation.models import BorrowTransaction, BorrowTransactionItem, Reservation
from apps.core.utils import period_bounds
from apps.courses.models import Course

from .utils import csv_response, pdf_response


def _date_range(request, default_days=30):
    today = timezone.localdate()
    start = request.GET.get("date_from") or (today - timedelta(days=default_days)).isoformat()
    end = request.GET.get("date_to") or today.isoformat()
    return start, end


@staff_required
def report_index(request):
    today = timezone.localdate()
    return render(request, "reports/index.html", {
        "counts": {
            "attendance_today": Attendance.objects.filter(date=today).count(),
            "borrowed": BorrowTransaction.objects.filter(
                status=BorrowTransaction.Status.ACTIVE).count(),
            "overdue": BorrowTransaction.objects.filter(
                status=BorrowTransaction.Status.ACTIVE, due_date__lt=today).count(),
            "titles": Book.objects.active().count(),
        },
        "today": today,
    })


@staff_required
def attendance_report(request):
    start, end = _date_range(request)
    course_id = request.GET.get("course") or ""
    status = request.GET.get("status") or ""
    qs = Attendance.objects.select_related(
        "student", "student__course", "scanned_by_in", "scanned_by_out"
    ).filter(date__gte=start, date__lte=end)
    if course_id:
        qs = qs.filter(student__course_id=course_id)
    if status in dict(Attendance.Status.choices):
        qs = qs.filter(status=status)
    qs = qs.order_by("-time_in")

    headers = ["Date", "Student ID", "Student", "Course", "Time in", "Time out",
               "Duration", "In method", "Out method", "Handled by"]
    rows = [
        [
            record.date.isoformat(), record.student.student_id or "",
            record.student.display_name,
            record.student.course.name if record.student.course else "",
            timezone.localtime(record.time_in).strftime("%I:%M %p"),
            timezone.localtime(record.time_out).strftime("%I:%M %p") if record.time_out else "",
            record.duration_display,
            record.get_time_in_method_display(),
            record.get_time_out_method_display() if record.time_out_method else "",
            record.scanned_by_out.display_name if record.scanned_by_out else
            (record.scanned_by_in.display_name if record.scanned_by_in else "Student mobile"),
        ]
        for record in qs[:5000]
    ]
    export = request.GET.get("export")
    subtitle = f"{start} to {end} · {qs.count()} visit(s)"
    if export == "csv":
        return csv_response("attendance-report", headers, rows)
    if export == "pdf":
        return pdf_response("attendance-report", "Library Attendance Report",
                            headers, rows, subtitle, orientation="landscape")
    summary = {
        "total": qs.count(),
        "inside": qs.filter(status=Attendance.Status.INSIDE).count(),
        "mobile": qs.filter(time_in_method=Attendance.Method.MOBILE).count(),
        "staff": qs.filter(Q(time_in_method=Attendance.Method.STAFF)
                           | Q(time_out_method=Attendance.Method.STAFF)).count(),
        "by_course": qs.values("student__course__name").annotate(
            total=Count("id")).order_by("-total"),
    }
    return render(request, "reports/attendance_report.html", {
        "rows": rows[:500], "headers": headers, "summary": summary,
        "courses": Course.objects.all(), "course_id": course_id, "status": status,
        "statuses": Attendance.Status.choices, "date_from": start, "date_to": end,
        "print_mode": request.GET.get("print") == "1",
    })


@staff_required
def inventory_report(request):
    category_id = request.GET.get("category") or ""
    qs = Book.objects.select_related("category").with_availability()
    if category_id:
        qs = qs.filter(category_id=category_id)
    if request.GET.get("archived") != "1":
        qs = qs.filter(is_archived=False)
    headers = ["ISBN", "Title", "Author", "Category", "Total copies", "Available",
               "Borrowed", "Damaged", "Lost", "Shelf"]
    rows = []
    for book in qs:
        statuses = book.copies.values("status").annotate(total=Count("id"))
        counts = {entry["status"]: entry["total"] for entry in statuses}
        rows.append([
            book.isbn, book.title, book.author, book.category.name,
            sum(counts.values()), counts.get("available", 0),
            counts.get("borrowed", 0), counts.get("damaged", 0),
            counts.get("lost", 0), book.shelf_location,
        ])
    export = request.GET.get("export")
    if export == "csv":
        return csv_response("book-inventory", headers, rows)
    if export == "pdf":
        return pdf_response("book-inventory", "Book Inventory Report", headers, rows,
                            f"{len(rows)} title(s)", orientation="landscape")
    return render(request, "reports/inventory_report.html", {
        "books": qs, "rows": rows, "headers": headers,
        "categories": BookCategory.objects.all(), "category_id": category_id,
        "totals": {
            "titles": len(rows),
            "copies": BookCopy.objects.count(),
            "available": BookCopy.objects.filter(status=BookCopy.Status.AVAILABLE).count(),
            "lost": BookCopy.objects.filter(status=BookCopy.Status.LOST).count(),
            "damaged": BookCopy.objects.filter(status=BookCopy.Status.DAMAGED).count(),
        },
        "print_mode": request.GET.get("print") == "1",
    })


@staff_required
def circulation_report(request):
    start, end = _date_range(request)
    start_date = date.fromisoformat(start)
    end_date = date.fromisoformat(end)
    status = request.GET.get("status") or ""
    qs = BorrowTransaction.objects.select_related("student", "book", "reviewed_by")
    if request.GET.get("date_field") == "due":
        qs = qs.filter(due_date__gte=start, due_date__lte=end)
    else:
        start_dt, end_dt = period_bounds(start_date, end_date)
        qs = qs.filter(requested_at__gte=start_dt, requested_at__lt=end_dt)
    if status in dict(BorrowTransaction.Status.choices):
        qs = qs.filter(status=status)
    qs = qs.order_by("-requested_at")

    headers = ["Reference", "Student ID", "Student", "Book", "Status",
               "Requested", "Borrowed", "Due", "Returned", "Overdue days"]
    rows = [
        [
            tx.reference, tx.student.student_id or "", tx.student.display_name,
            tx.book_title, tx.get_status_display(),
            timezone.localtime(tx.requested_at).strftime("%Y-%m-%d"),
            tx.borrow_date.isoformat() if tx.borrow_date else "",
            tx.due_date.isoformat() if tx.due_date else "",
            timezone.localtime(tx.returned_at).strftime("%Y-%m-%d") if tx.returned_at else "",
            tx.days_overdue,
        ]
        for tx in qs[:5000]
    ]
    export = request.GET.get("export")
    if export == "csv":
        return csv_response("circulation-report", headers, rows)
    if export == "pdf":
        return pdf_response("circulation-report", "Circulation Report", headers, rows,
                            f"{start} to {end}", orientation="landscape")
    return render(request, "reports/circulation_report.html", {
        "transactions": qs[:500], "headers": headers,
        "status": status, "statuses": BorrowTransaction.Status.choices,
        "date_from": start, "date_to": end,
        "summary": {
            "total": qs.count(),
            "active": qs.filter(status=BorrowTransaction.Status.ACTIVE).count(),
            "returned": qs.filter(status=BorrowTransaction.Status.RETURNED).count(),
            "overdue": qs.filter(status=BorrowTransaction.Status.ACTIVE,
                                 due_date__lt=timezone.localdate()).count(),
        },
        "print_mode": request.GET.get("print") == "1",
    })


@staff_required
def reservations_report(request):
    qs = Reservation.objects.select_related("student", "book")
    status = request.GET.get("status") or ""
    if status in dict(Reservation.Status.choices):
        qs = qs.filter(status=status)
    headers = ["Book", "Student", "Student ID", "Status", "Reserved", "Expires"]
    rows = [
        [
            r.book.title, r.student.display_name, r.student.student_id or "",
            r.get_status_display(),
            timezone.localtime(r.reserved_at).strftime("%Y-%m-%d"),
            timezone.localtime(r.expires_at).strftime("%Y-%m-%d") if r.expires_at else "",
        ]
        for r in qs
    ]
    export = request.GET.get("export")
    if export == "csv":
        return csv_response("reservations-report", headers, rows)
    if export == "pdf":
        return pdf_response("reservations-report", "Reservation Report", headers, rows,
                            f"{len(rows)} reservation(s)")
    return render(request, "reports/reservations_report.html", {
        "reservations": qs, "headers": headers, "status": status,
        "statuses": Reservation.Status.choices,
        "print_mode": request.GET.get("print") == "1",
    })
