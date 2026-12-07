"""Authentication, registration and role-permission tests."""
from django.test import TestCase
from django.urls import reverse

from apps.courses.models import Course
from apps.notifications.models import Notification

from .models import ApprovalStatus, Role, StudentQRCode, User


class AccountTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.course = Course.objects.create(
            name="Bachelor of Science in Information Systems", code="BSIS")
        cls.admin = User.objects.create_user(
            username="admin", email="admin@csap.edu.ph", password="AdminPass123!",
            role=Role.ADMIN, first_name="Ada", last_name="Admin",
        )
        cls.librarian = User.objects.create_user(
            username="librarian", email="lib@csap.edu.ph", password="LibPass123!",
            role=Role.LIBRARIAN, first_name="Lena", last_name="Lib",
        )
        cls.student = User.objects.create_user(
            username="2024-001", email="student@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2024-001", course=cls.course,
            first_name="Sam", last_name="Student", year_level="1",
            approval_status=ApprovalStatus.APPROVED,
        )
        cls.pending = User.objects.create_user(
            username="2024-002", email="pending@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2024-002", course=cls.course,
            first_name="Pat", last_name="Pending", year_level="1",
            approval_status=ApprovalStatus.PENDING,
        )


class RegistrationTests(AccountTestBase):
    def test_registration_requires_course_and_creates_pending_student(self):
        response = self.client.post(reverse("accounts:register"), {
            "student_id": "2025-100", "first_name": "New", "middle_name": "",
            "last_name": "Student", "email": "new.student@csap.edu.ph",
            "contact_number": "09171234567", "year_level": "1",
            "course": self.course.pk,
            "password1": "Str0ngPassw0rd!", "password2": "Str0ngPassw0rd!",
        })
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(student_id="2025-100")
        self.assertEqual(user.approval_status, ApprovalStatus.PENDING)
        self.assertEqual(user.role, Role.STUDENT)
        self.assertTrue(StudentQRCode.objects.filter(student=user).exists())

    def test_registration_rejects_duplicate_student_id(self):
        response = self.client.post(reverse("accounts:register"), {
            "student_id": "2024-001", "first_name": "Copy", "middle_name": "",
            "last_name": "Cat", "email": "other@csap.edu.ph",
            "contact_number": "09171234567", "year_level": "1",
            "course": self.course.pk, "password1": "Str0ngPassw0rd!",
            "password2": "Str0ngPassw0rd!",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already registered")

    def test_registration_requires_course(self):
        response = self.client.post(reverse("accounts:register"), {
            "student_id": "2025-101", "first_name": "No", "middle_name": "",
            "last_name": "Course", "email": "nocourse@csap.edu.ph",
            "contact_number": "09171234567", "year_level": "1",
            "course": "", "password1": "Str0ngPassw0rd!",
            "password2": "Str0ngPassw0rd!",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(student_id="2025-101").exists())


class AuthenticationTests(AccountTestBase):
    def test_approved_student_can_log_in(self):
        response = self.client.post(reverse("accounts:login"), {
            "username": self.student.username, "password": "StudPass123!",
        })
        self.assertEqual(response.status_code, 302)
        # Sign-in lands on the dashboard dispatcher, which routes by role.
        self.assertIn(reverse("core:dashboard"), response["Location"])
        follow = self.client.get(response["Location"])
        self.assertRedirects(follow, reverse("core:student_dashboard"))

    def test_pending_student_cannot_log_in(self):
        response = self.client.post(reverse("accounts:login"), {
            "username": self.pending.username, "password": "StudPass123!",
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_with_student_id(self):
        response = self.client.post(reverse("accounts:login"), {
            "username": "2024-001", "password": "StudPass123!",
        })
        self.assertEqual(response.status_code, 302)

    def test_deactivated_student_cannot_log_in(self):
        self.student.is_active = False
        self.student.save()
        self.client.post(reverse("accounts:login"), {
            "username": self.student.username, "password": "StudPass123!",
        })
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_clears_session(self):
        self.client.force_login(self.student)
        response = self.client.post(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)


class PermissionTests(AccountTestBase):
    def test_student_cannot_open_staff_pages(self):
        self.client.force_login(self.student)
        for url in (reverse("accounts:student_list"),
                    reverse("attendance:staff_scanner"),
                    reverse("reports:index"),
                    reverse("core:system_settings")):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 403)

    def test_librarian_cannot_open_administrator_settings(self):
        self.client.force_login(self.librarian)
        self.assertEqual(self.client.get(reverse("core:system_settings")).status_code, 403)
        self.assertEqual(self.client.get(reverse("courses:course_create")).status_code, 403)

    def test_librarian_can_open_circulation_and_scanner(self):
        self.client.force_login(self.librarian)
        self.assertEqual(self.client.get(reverse("attendance:staff_scanner")).status_code, 200)
        self.assertEqual(self.client.get(reverse("circulation:active_loans")).status_code, 200)

    def test_admin_can_approve_pending_student(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("accounts:student_approve", args=[self.pending.pk]))
        self.assertEqual(response.status_code, 302)
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.approval_status, ApprovalStatus.APPROVED)
        self.assertTrue(StudentQRCode.objects.filter(student=self.pending).exists())

    def test_admin_can_deactivate_student(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("accounts:student_toggle", args=[self.student.pk]))
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)


class NewStudentNotificationTests(AccountTestBase):
    """Every new student must reach the staff notification bell."""

    def test_student_created_by_staff_notifies_admin_and_librarian(self):
        student = User.objects.create_user(
            username="2025-200", email="new200@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2025-200", course=self.course,
            first_name="Nina", last_name="Newly",
        )
        notes = Notification.objects.filter(
            kind=Notification.Kind.ACCOUNT, title="New student added",
        )
        self.assertTrue(notes.filter(recipient=self.admin, message__contains="2025-200").exists())
        self.assertTrue(notes.filter(recipient=self.librarian, message__contains="2025-200").exists())
        self.assertFalse(notes.filter(recipient=student, message__contains="2025-200").exists())
        admin_note = notes.get(recipient=self.admin, message__contains="2025-200")
        self.assertIn("Nina Newly", admin_note.message)
        self.assertIn("2025-200", admin_note.message)
        self.assertTrue(admin_note.link.endswith(f"/accounts/students/{student.pk}/"))

    def test_registration_notifies_staff_once(self):
        self.client.post(reverse("accounts:register"), {
            "student_id": "2025-201", "first_name": "Reg", "middle_name": "",
            "last_name": "Student", "email": "reg201@csap.edu.ph",
            "contact_number": "09171234567", "course": self.course.pk, "year_level": "1",
            "password1": "Str0ngPass!2026", "password2": "Str0ngPass!2026",
        })
        pending = User.objects.get(student_id="2025-201")
        for staff in (self.admin, self.librarian):
            self.assertEqual(
                Notification.objects.filter(
                    recipient=staff, title="New student registration",
                    link__contains="status=pending", message__contains="2025-201",
                ).count(), 1,
            )
        self.assertTrue(
            Notification.objects.filter(recipient=pending, title="Registration received").exists()
        )

    def test_admin_badge_counts_the_new_student_notification(self):
        User.objects.create_user(
            username="2025-202", email="new202@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2025-202", course=self.course,
            first_name="Bell", last_name="Check",
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse("accounts:student_list"))
        self.assertGreaterEqual(response.context["unread_notifications"], 1)
