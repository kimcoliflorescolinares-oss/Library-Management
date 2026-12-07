import base64
import io
import json
from datetime import datetime

import qrcode
from django.conf import settings
from django.contrib import messages
from django.core import signing
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import Role, StudentQRCode, User
from apps.accounts.permissions import admin_required, staff_required, student_required
from apps.audit.services import log_action
from apps.core.utils import month_bounds
from apps.schedules.services import get_library_status

from .models import Attendance, AttendanceLog, LibraryQRCode
from .qr import (entrance_payload, fingerprint, read_entrance_token,
                 read_student_token, student_payload)
from .services import (TIME_IN, TIME_OUT, attendance_requires_open_library,
                       record_attendance, record_log)


def qr_data_uri(payload, box_size=8):
    img = qrcode.make(payload, box_size=box_size, border=2)
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _payload(data):
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            return {}
    return data if isinstance(data, dict) else {}


def _json_error(message, status=400, **extra):
    return JsonResponse({"ok": False, "message": message, **extra}, status=status)


# ---------------------------------------------------------------------------
# Student: personal QR credential and mobile entrance scanning
# ---------------------------------------------------------------------------
@student_required
def my_qr(request):
    credential, _ = StudentQRCode.objects.get_or_create(student=request.user)
    if not credential.is_active:
        credential.rotate()
        messages.info(request, "Your QR credential was renewed.")
    payload = student_payload(credential.token)
    return render(request, "attendance/my_qr.html", {
        "credential": credential,
        "qr_image": qr_data_uri(payload),
        "payload": payload,
        "status": get_library_status(),
        "today": timezone.localdate(),
        "today_records": request.user.attendance_records.filter(
            date=timezone.localdate()),
    })


@student_required
def regenerate_qr(request):
    if request.method == "POST":
        credential, _ = StudentQRCode.objects.get_or_create(student=request.user)
        credential.rotate()
        log_action(request, "qr.student.rotate", "Student renewed personal QR credential",
                   target=credential)
        messages.success(request, "A new personal QR code was issued. The previous one no longer works.")
    return redirect("attendance:my_qr")


@student_required
def mobile_scan(request):
    return render(request, "attendance/mobile_scan.html", {
        "status": get_library_status(),
        "ttl": settings.LIBRARY_QR_TOKEN_TTL,
    })


@student_required
@require_POST
def verify_scan(request):
    """Method A: student scans the library entrance QR with a phone camera."""
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _json_error("Malformed request.")

    raw = (body.get("token") or "").strip()
    if not raw:
        return _json_error("No QR code was detected.")

    try:
        token = read_entrance_token(raw)
    except signing.SignatureExpired:
        record_log(request, student=request.user, method="mobile",
                   reason="Entrance QR expired", token_fingerprint=fingerprint(raw))
        return _json_error(
            "This entrance QR code has expired. Scan the code currently displayed at the entrance.",
            expired=True,
        )
    except (signing.BadSignature, ValueError):
        record_log(request, student=request.user, method="mobile",
                   reason="Invalid entrance QR signature", token_fingerprint=fingerprint(raw))
        return _json_error("This is not a valid CSAP LIBRIX entrance QR code.", invalid=True)

    library_qr = LibraryQRCode.objects.filter(token=token, is_active=True).first()
    if library_qr is None:
        record_log(request, student=request.user, method="mobile",
                   reason="Revoked or unknown entrance token",
                   token_fingerprint=fingerprint(raw))
        return _json_error("This entrance QR code is no longer active.", invalid=True)

    result = record_attendance(
        request.user, method=Attendance.Method.MOBILE, request=request,
        require_open=attendance_requires_open_library(),
    )
    record_log(
        request, student=request.user, method="mobile", action=result.action,
        success=result.success, reason=result.reason or result.message,
        token_fingerprint=fingerprint(raw),
    )
    if not result.success:
        return _json_error(result.message, reason=result.reason)

    visit = result.attendance
    return JsonResponse({
        "ok": True,
        "action": result.action,
        "state": result.state,
        "message": result.message,
        "student": request.user.display_name,
        "time": timezone.localtime(
            visit.time_out if result.action == TIME_OUT else visit.time_in
        ).strftime("%I:%M:%S %p"),
        "duration": visit.duration_display if result.action == TIME_OUT else "",
        "library_status": get_library_status().label,
    })


# ---------------------------------------------------------------------------
# Staff: scanner dashboard (Method B) and rotating entrance QR
# ---------------------------------------------------------------------------
@staff_required
def staff_scanner(request):
    return render(request, "attendance/staff_scanner.html", {
        "status": get_library_status(),
        "inside_count": Attendance.objects.filter(status=Attendance.Status.INSIDE).count(),
    })


def _student_from_payload(raw):
    try:
        token = read_student_token(raw)
    except (signing.BadSignature, ValueError):
        return None, "This is not a valid CSAP LIBRIX student QR code."
    credential = StudentQRCode.objects.select_related("student").filter(
        token=token, is_active=True).first()
    if credential is None:
        return None, "This student QR code is revoked or unknown."
    return credential.student, ""


@staff_required
@require_POST
def staff_preview(request):
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _json_error("Malformed request.")
    raw = (body.get("token") or "").strip()
    if not raw:
        return _json_error("No QR code was detected.")
    student, error = _student_from_payload(raw)
    if student is None:
        record_log(request, scanned_by=request.user, method="staff",
                   reason=error, token_fingerprint=fingerprint(raw))
        return _json_error(error)
    if student.role != Role.STUDENT:
        return _json_error("This QR code does not belong to a student.")
    if not student.is_active or student.approval_status != "approved":
        record_log(request, student=student, scanned_by=request.user, method="staff",
                   reason="Inactive student", token_fingerprint=fingerprint(raw))
        return _json_error("This student account is inactive or not approved.")

    open_visit = Attendance.objects.filter(
        student=student, status=Attendance.Status.INSIDE).first()
    last_visit = Attendance.objects.filter(student=student).first()
    return JsonResponse({
        "ok": True,
        "token": raw,
        "student": {
            "id": student.pk,
            "name": student.display_name,
            "student_id": student.student_id,
            "course": student.course.name if student.course else "—",
            "year_level": student.get_year_level_display() if student.year_level else "—",
            "photo_initial": student.first_name[:1].upper() + student.last_name[:1].upper(),
        },
        "action": TIME_OUT if open_visit else TIME_IN,
        "action_label": "TIME-OUT" if open_visit else "TIME-IN",
        "inside_since": timezone.localtime(open_visit.time_in).strftime("%I:%M %p")
        if open_visit else "",
        "last_visit": timezone.localtime(last_visit.time_in).strftime("%b %d, %Y %I:%M %p")
        if last_visit else "No previous visits",
    })


@staff_required
@require_POST
def staff_confirm(request):
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _json_error("Malformed request.")
    raw = (body.get("token") or "").strip()
    student, error = _student_from_payload(raw)
    if student is None:
        record_log(request, scanned_by=request.user, method="staff", reason=error,
                   token_fingerprint=fingerprint(raw))
        return _json_error(error)
    result = record_attendance(
        student, method=Attendance.Method.STAFF, staff=request.user, request=request,
        require_open=attendance_requires_open_library(),
    )
    record_log(request, student=student, scanned_by=request.user, method="staff",
               action=result.action, success=result.success,
               reason=result.reason or result.message, token_fingerprint=fingerprint(raw))
    if not result.success:
        return _json_error(result.message, reason=result.reason)
    return JsonResponse({
        "ok": True,
        "action": result.action,
        "message": result.message,
        "student": student.display_name,
        "time": timezone.localtime(
            result.attendance.time_out if result.action == TIME_OUT
            else result.attendance.time_in
        ).strftime("%I:%M:%S %p"),
    })


@staff_required
def entrance_qr(request):
    library_qr = LibraryQRCode.objects.filter(is_active=True).first()
    if library_qr is None:
        library_qr = LibraryQRCode.objects.create(
            label="Main Entrance", created_by=request.user)
    payload = entrance_payload(library_qr.token)
    return render(request, "attendance/entrance_qr.html", {
        "library_qr": library_qr,
        "qr_image": qr_data_uri(payload, box_size=10),
        "ttl": settings.LIBRARY_QR_TOKEN_TTL,
        "status": get_library_status(),
    })


@staff_required
def entrance_qr_data(request):
    library_qr = LibraryQRCode.objects.filter(is_active=True).first()
    if library_qr is None:
        return _json_error("No active entrance QR code. Create one first.", status=404)
    payload = entrance_payload(library_qr.token)
    return JsonResponse({
        "ok": True,
        "image": qr_data_uri(payload, box_size=10),
        "ttl": settings.LIBRARY_QR_TOKEN_TTL,
        "label": library_qr.label,
    })


@admin_required
def rotate_entrance_qr(request):
    if request.method == "POST":
        library_qr = LibraryQRCode.objects.filter(is_active=True).first()
        if library_qr:
            library_qr.rotate()
        else:
            library_qr = LibraryQRCode.objects.create(
                label="Main Entrance", created_by=request.user)
        log_action(request, "qr.entrance.rotate",
                   f"Rotated entrance QR '{library_qr.label}'", target=library_qr)
        messages.success(request, "A new entrance QR token was generated.")
    return redirect("attendance:entrance_qr")


# ---------------------------------------------------------------------------
# History, live occupancy and corrections
# ---------------------------------------------------------------------------
@student_required
def my_history(request):
    qs = request.user.attendance_records.select_related(
        "scanned_by_in", "scanned_by_out")
    month = request.GET.get("month")
    if month:
        try:
            parsed = datetime.strptime(month, "%Y-%m")
            start, end = month_bounds(parsed.year, parsed.month)
            qs = qs.filter(time_in__gte=start, time_in__lt=end)
        except ValueError:
            pass
    return render(request, "attendance/my_history.html", {"records": qs, "month": month})


@staff_required
def attendance_list(request):
    qs = Attendance.objects.select_related(
        "student", "student__course", "scanned_by_in", "scanned_by_out")
    status = request.GET.get("status") or ""
    course_id = request.GET.get("course") or ""
    method = request.GET.get("method") or ""
    date_from = request.GET.get("date_from") or ""
    date_to = request.GET.get("date_to") or ""
    query = (request.GET.get("q") or "").strip()

    if status in dict(Attendance.Status.choices):
        qs = qs.filter(status=status)
    if course_id:
        qs = qs.filter(student__course_id=course_id)
    if method in dict(Attendance.Method.choices):
        qs = qs.filter(Q(time_in_method=method) | Q(time_out_method=method))
    if date_from:
        qs = qs.filter(date__gte=date_from)
    if date_to:
        qs = qs.filter(date__lte=date_to)
    if query:
        qs = qs.filter(
            Q(student__first_name__icontains=query) | Q(student__last_name__icontains=query)
            | Q(student__student_id__icontains=query)
        )
    from apps.courses.models import Course
    return render(request, "attendance/attendance_list.html", {
        "records": qs[:500],
        "total": qs.count(),
        "status": status,
        "course_id": course_id,
        "method": method,
        "date_from": date_from,
        "date_to": date_to,
        "query": query,
        "courses": Course.objects.all(),
        "statuses": Attendance.Status.choices,
        "methods": Attendance.Method.choices,
    })


@staff_required
def inside_now(request):
    visits = Attendance.objects.filter(
        status=Attendance.Status.INSIDE
    ).select_related("student", "student__course")
    return render(request, "attendance/inside_now.html", {
        "visits": visits, "count": visits.count(),
        "status": get_library_status(),
    })


@staff_required
def scan_logs(request):
    logs = AttendanceLog.objects.select_related("student", "scanned_by")[:300]
    return render(request, "attendance/scan_logs.html", {"logs": logs})


@admin_required
def correct_attendance(request, pk):
    record = get_object_or_404(Attendance, pk=pk)
    if request.method == "POST":
        note = (request.POST.get("note") or "").strip()
        action = request.POST.get("action")
        try:
            if action == "close":
                record.close_visit(Attendance.Method.MANUAL, staff=request.user,
                                   status=Attendance.Status.COMPLETED,
                                   note=note or "Closed by administrator")
            elif action == "reopen":
                record.time_out = None
                record.time_out_method = ""
                record.duration_minutes = None
                record.status = Attendance.Status.INSIDE
                record.save()
            elif action == "adjust":
                time_in = request.POST.get("time_in")
                time_out = request.POST.get("time_out")
                if time_in:
                    record.time_in = timezone.make_aware(
                        datetime.fromisoformat(time_in),
                        timezone.get_current_timezone())
                if time_out:
                    record.time_out = timezone.make_aware(
                        datetime.fromisoformat(time_out),
                        timezone.get_current_timezone())
                if record.time_in and record.time_out:
                    record.duration_minutes = int(
                        (record.time_out - record.time_in).total_seconds() // 60)
                    record.status = Attendance.Status.COMPLETED
                record.save()
            record.is_corrected = True
            if note:
                record.correction_note = note[:255]
                record.save(update_fields=["is_corrected", "correction_note"])
            log_action(request, "attendance.correct",
                       f"{action} on attendance #{record.pk}: {note}", target=record)
            messages.success(request, "Attendance record updated and logged.")
        except (ValueError, TypeError):
            messages.error(request, "Invalid date/time value.")
        return redirect("attendance:attendance_list")
    return render(request, "attendance/correct_form.html", {"record": record})
