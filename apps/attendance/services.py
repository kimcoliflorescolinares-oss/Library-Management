"""Attendance transaction logic for both QR methods.

All rules are enforced here, on the server:
  * library schedule must allow service (configurable),
  * student account must be active and approved,
  * one active visit per student,
  * alternating TIME-IN / TIME-OUT,
  * duplicate and simultaneous scans cannot create parallel records.
"""
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import ApprovalStatus, User
from apps.core.models import SystemSetting
from apps.schedules.services import get_library_status

from .models import Attendance, AttendanceLog

TIME_IN = "time_in"
TIME_OUT = "time_out"


@dataclass
class AttendanceResult:
    success: bool
    action: str = ""
    message: str = ""
    reason: str = ""
    student: User | None = None
    attendance: Attendance | None = None

    @property
    def state(self):
        return self.action.replace("_", "-").upper() if self.action else ""


def record_log(request, *, student=None, scanned_by=None, method="", action="",
               success=False, reason="", token_fingerprint=""):
    return AttendanceLog.objects.create(
        student=student,
        scanned_by=scanned_by,
        method=method,
        action=action,
        success=success,
        reason=reason[:255],
        token_fingerprint=token_fingerprint,
        ip_address=_client_ip(request),
    )


def _client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def record_attendance(student, *, method, staff=None, request=None,
                      require_open=True, allow_when_closed=False):
    """Create the next attendance transaction for a student."""
    if student is None:
        return AttendanceResult(False, reason="Unknown student.", message="Invalid student.")

    if student.role != "student":
        return AttendanceResult(False, reason="Not a student account.",
                                message="Only student accounts can record attendance.")

    if not student.is_active or student.approval_status != ApprovalStatus.APPROVED:
        return AttendanceResult(
            False, student=student,
            reason="Student account is not active or not approved.",
            message="This student account is not active. Please contact the administrator.",
        )

    if require_open and not allow_when_closed:
        status = get_library_status()
        if not status.is_open:
            return AttendanceResult(
                False, student=student,
                reason=f"Library not open ({status.label}).",
                message=f"Attendance is unavailable: the library is currently {status.label}.",
            )

    try:
        with transaction.atomic():
            # Lock the student row so two simultaneous scans cannot interleave.
            User.objects.select_for_update().filter(pk=student.pk).first()
            open_visit = (
                Attendance.objects.select_for_update()
                .filter(student=student, status=Attendance.Status.INSIDE)
                .first()
            )
            if open_visit is None:
                attendance = Attendance.objects.create(
                    student=student,
                    date=timezone.localdate(),
                    time_in=timezone.now(),
                    time_in_method=method,
                    scanned_by_in=staff,
                    status=Attendance.Status.INSIDE,
                )
                action = TIME_IN
                message = (
                    f"Time-in recorded for {student.display_name} at "
                    f"{timezone.localtime(attendance.time_in):%I:%M %p}."
                )
            else:
                open_visit.close_visit(method, staff=staff)
                attendance = open_visit
                action = TIME_OUT
                message = (
                    f"Time-out recorded for {student.display_name} at "
                    f"{timezone.localtime(attendance.time_out):%I:%M %p}. "
                    f"Visit duration: {attendance.duration_display}."
                )
    except IntegrityError:
        # A parallel scan already opened a visit for this student.
        attendance = Attendance.objects.filter(
            student=student, status=Attendance.Status.INSIDE
        ).first()
        return AttendanceResult(
            False, action=TIME_IN, student=student, attendance=attendance,
            reason="Concurrent duplicate scan rejected.",
            message="A visit was already opened by a simultaneous scan. Please scan again to time out.",
        )

    return AttendanceResult(True, action=action, message=message, student=student,
                            attendance=attendance)


def close_stale_visits(reference_time=None, staff=None, note="Auto-closed at end of service"):
    """Authorised procedure for visits left open after closing."""
    now = reference_time or timezone.now()
    stale = Attendance.objects.filter(status=Attendance.Status.INSIDE, time_in__lt=now)
    closed = 0
    for visit in stale:
        visit.close_visit(
            Attendance.Method.MANUAL, staff=staff, when=now,
            status=Attendance.Status.AUTO_CLOSED, note=note,
        )
        closed += 1
    return closed


def attendance_requires_open_library():
    return SystemSetting.get_bool("attendance_requires_open", default=True)
