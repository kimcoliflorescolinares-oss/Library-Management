import uuid

from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.utils import timezone


class Role(models.TextChoices):
    ADMIN = "admin", "Administrator"
    LIBRARIAN = "librarian", "Librarian"
    STUDENT = "student", "Student"


class ApprovalStatus(models.TextChoices):
    PENDING = "pending", "Pending approval"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class YearLevel(models.TextChoices):
    FIRST = "1", "1st Year"
    SECOND = "2", "2nd Year"
    THIRD = "3", "3rd Year"
    FOURTH = "4", "4th Year"


class CSAPUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", Role.ADMIN)
        extra_fields.setdefault("approval_status", ApprovalStatus.APPROVED)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """Custom user model for all CSAP LIBRIX accounts."""

    email = models.EmailField("email address", unique=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT)
    middle_name = models.CharField(max_length=60, blank=True)
    contact_number = models.CharField(max_length=20, blank=True)
    student_id = models.CharField(
        max_length=30, unique=True, null=True, blank=True,
        help_text="Institutional student number (students only).",
    )
    year_level = models.CharField(max_length=2, choices=YearLevel.choices, blank=True)
    course = models.ForeignKey(
        "courses.Course", null=True, blank=True, on_delete=models.PROTECT,
        related_name="students",
    )
    approval_status = models.CharField(
        max_length=20, choices=ApprovalStatus.choices, default=ApprovalStatus.APPROVED,
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="approved_accounts",
    )
    rejection_reason = models.CharField(max_length=255, blank=True)
    last_login_ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = CSAPUserManager()

    REQUIRED_FIELDS = ["email"]

    class Meta:
        ordering = ["last_name", "first_name"]
        indexes = [
            models.Index(fields=["role", "approval_status"]),
            models.Index(fields=["student_id"]),
        ]

    def save(self, *args, **kwargs):
        if self.role == Role.STUDENT and self.approval_status == ApprovalStatus.APPROVED:
            if self.approved_at is None:
                self.approved_at = timezone.now()
        super().save(*args, **kwargs)

    @property
    def is_student(self):
        return self.role == Role.STUDENT

    @property
    def is_librarian(self):
        return self.role == Role.LIBRARIAN

    @property
    def is_administrator(self):
        return self.role == Role.ADMIN or self.is_superuser

    @property
    def is_staff_member(self):
        return self.is_administrator or self.is_librarian

    @property
    def full_name(self):
        parts = [self.first_name, self.middle_name, self.last_name]
        return " ".join(p for p in parts if p).strip() or self.username

    @property
    def display_name(self):
        return f"{self.first_name} {self.last_name}".strip() or self.username

    @property
    def can_login(self):
        if not self.is_active:
            return False
        if self.is_student:
            return self.approval_status == ApprovalStatus.APPROVED
        return True

    def __str__(self):
        return f"{self.full_name} ({self.get_role_display()})"


class StudentQRCode(models.Model):
    """Revocable signed credential used for the student's personal QR code."""

    student = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="qr_code",
        limit_choices_to={"role": Role.STUDENT},
    )
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    is_active = models.BooleanField(default=True)
    issued_at = models.DateTimeField(default=timezone.now)
    rotated_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "student QR credential"
        verbose_name_plural = "student QR credentials"

    def rotate(self):
        self.token = uuid.uuid4()
        self.rotated_at = timezone.now()
        self.is_active = True
        self.revoked_at = None
        self.save(update_fields=["token", "rotated_at", "is_active", "revoked_at"])

    def revoke(self):
        self.is_active = False
        self.revoked_at = timezone.now()
        self.save(update_fields=["is_active", "revoked_at"])

    def __str__(self):
        return f"QR credential for {self.student.display_name}"


class LoginAttempt(models.Model):
    username = models.CharField(max_length=150, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    successful = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
