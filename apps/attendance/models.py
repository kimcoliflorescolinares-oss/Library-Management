import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class LibraryQRCode(models.Model):
    """The entrance QR credential. The displayed code carries a signed,
    time-limited payload generated from this record's token."""

    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    label = models.CharField(max_length=80, default="Main Entrance")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="entrance_qr_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    rotated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "library QR code"
        verbose_name_plural = "library QR codes"

    def rotate(self):
        self.token = uuid.uuid4()
        self.rotated_at = timezone.now()
        self.save(update_fields=["token", "rotated_at"])

    def __str__(self):
        return f"{self.label} ({'active' if self.is_active else 'inactive'})"


class Attendance(models.Model):
    class Method(models.TextChoices):
        MOBILE = "mobile", "Student mobile scan"
        STAFF = "staff", "Librarian scan"
        MANUAL = "manual", "Manual correction"

    class Status(models.TextChoices):
        INSIDE = "inside", "Inside the library"
        COMPLETED = "completed", "Completed visit"
        AUTO_CLOSED = "auto_closed", "Closed automatically"

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="attendance_records",
    )
    date = models.DateField(default=timezone.localdate, db_index=True)
    time_in = models.DateTimeField(default=timezone.now)
    time_out = models.DateTimeField(null=True, blank=True)
    time_in_method = models.CharField(max_length=10, choices=Method.choices,
                                      default=Method.MOBILE)
    time_out_method = models.CharField(max_length=10, choices=Method.choices,
                                       blank=True)
    scanned_by_in = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="attendance_scanned_in",
    )
    scanned_by_out = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="attendance_scanned_out",
    )
    status = models.CharField(max_length=20, choices=Status.choices,
                              default=Status.INSIDE, db_index=True)
    is_corrected = models.BooleanField(default=False)
    correction_note = models.CharField(max_length=255, blank=True)
    duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-time_in"]
        indexes = [
            models.Index(fields=["student", "date"]),
            models.Index(fields=["date", "status"]),
        ]
        constraints = [
            # One active library visit per student, enforced by the database.
            models.UniqueConstraint(
                fields=["student"], condition=models.Q(status="inside"),
                name="unique_active_visit_per_student",
            ),
        ]

    @property
    def is_inside(self):
        return self.status == self.Status.INSIDE

    @property
    def duration_display(self):
        if self.duration_minutes is None:
            return "—"
        hours, minutes = divmod(self.duration_minutes, 60)
        if hours:
            return f"{hours}h {minutes}m"
        return f"{minutes}m"

    def close_visit(self, method, staff=None, when=None, status=None, note=""):
        when = when or timezone.now()
        self.time_out = when
        self.time_out_method = method
        self.scanned_by_out = staff
        self.status = status or self.Status.COMPLETED
        if note:
            self.correction_note = note
        delta = when - self.time_in
        self.duration_minutes = max(int(delta.total_seconds() // 60), 0)
        self.save()

    def __str__(self):
        return f"{self.student.display_name} @ {timezone.localtime(self.time_in):%Y-%m-%d %H:%M}"


class AttendanceLog(models.Model):
    """Audit trail for every scan attempt, successful or rejected."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="attendance_logs",
    )
    scanned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="attendance_scan_attempts",
    )
    method = models.CharField(max_length=20, blank=True)
    action = models.CharField(max_length=20, blank=True)
    success = models.BooleanField(default=False)
    reason = models.CharField(max_length=255, blank=True)
    token_fingerprint = models.CharField(max_length=64, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "attendance log"
        verbose_name_plural = "attendance logs"

    def __str__(self):
        state = "OK" if self.success else "FAILED"
        return f"{state} {self.method} {self.created_at:%Y-%m-%d %H:%M}"
