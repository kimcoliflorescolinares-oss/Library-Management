"""End-to-end page smoke tests: every major template renders for its role."""
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import ApprovalStatus, Role, StudentQRCode, User
from apps.books.models import Book, BookCategory, BookCopy
from apps.courses.models import Course
from apps.schedules.models import LibraryHoliday, LibrarySchedule


class PageSmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.course = Course.objects.create(name="BS Information Systems", code="BSIS")
        cls.category = BookCategory.objects.create(name="Reference")
        cls.book = Book.objects.create(
            isbn="9780000000001", title="Sample Reference", author="Author",
            category=cls.category, description="A reference title.",
        )
        BookCopy.objects.create(book=cls.book, copy_code="REF-01")
        LibrarySchedule.objects.create(day_of_week=0)
        LibraryHoliday.objects.create(date="2026-12-25", name="Christmas")
        cls.admin = User.objects.create_user(
            username="smokeadmin", email="smokeadmin@csap.edu.ph",
            password="AdminPass123!", role=Role.ADMIN, first_name="Admin",
        )
        cls.librarian = User.objects.create_user(
            username="smokelib", email="smokelib@csap.edu.ph",
            password="LibPass123!", role=Role.LIBRARIAN, first_name="Lib",
        )
        cls.student = User.objects.create_user(
            username="2024-900", email="smoke@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2024-900", course=cls.course,
            first_name="Stu", last_name="Dent",
            approval_status=ApprovalStatus.APPROVED,
        )
        StudentQRCode.objects.get_or_create(student=cls.student)

    def assert_pages_ok(self, urls):
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, msg=f"{url} failed")

    def test_public_pages(self):
        self.assert_pages_ok([reverse("home"), reverse("accounts:login"),
                              reverse("accounts:register"), "/api/status/"])

    def test_student_pages(self):
        self.client.force_login(self.student)
        self.assert_pages_ok([
            reverse("core:student_dashboard"),
            reverse("books:catalog"),
            reverse("books:book_detail", args=[self.book.pk]),
            reverse("attendance:my_qr"),
            reverse("attendance:mobile_scan"),
            reverse("attendance:my_history"),
            reverse("circulation:my_borrowings"),
            reverse("circulation:my_reservations"),
            reverse("ai_assistant:assistant"),
            reverse("notifications:list"),
            reverse("accounts:profile"),
            reverse("schedules:schedule_public"),
        ])

    def test_librarian_pages(self):
        self.client.force_login(self.librarian)
        self.assert_pages_ok([
            reverse("core:librarian_dashboard"),
            reverse("attendance:staff_scanner"),
            reverse("attendance:entrance_qr"),
            reverse("attendance:inside_now"),
            reverse("attendance:attendance_list"),
            reverse("attendance:scan_logs"),
            reverse("books:catalog"),
            reverse("books:manage_books"),
            reverse("books:book_create"),
            reverse("books:category_list"),
            reverse("circulation:request_list"),
            reverse("circulation:active_loans"),
            reverse("circulation:overdue"),
            reverse("circulation:reservation_list"),
            reverse("accounts:student_list"),
            reverse("accounts:student_detail", args=[self.student.pk]),
            reverse("reports:index"),
            reverse("reports:attendance"),
            reverse("reports:inventory"),
            reverse("reports:circulation"),
            reverse("reports:reservations"),
            reverse("schedules:schedule_public"),
            reverse("notifications:list"),
        ])

    def test_administrator_pages(self):
        self.client.force_login(self.admin)
        self.assert_pages_ok([
            reverse("core:admin_dashboard"),
            reverse("core:system_settings"),
            reverse("core:backups"),
            reverse("accounts:student_list"),
            reverse("accounts:student_edit", args=[self.student.pk]),
            reverse("accounts:staff_list"),
            reverse("accounts:staff_create"),
            reverse("courses:course_list"),
            reverse("courses:course_create"),
            reverse("books:book_edit", args=[self.book.pk]),
            reverse("books:book_edit", args=[self.book.pk]),
            reverse("schedules:schedule_manage_list"),
            reverse("schedules:holiday_list"),
            reverse("notifications:announcement_list"),
            reverse("audit:audit_list"),
        ])

    def test_admin_can_create_backup(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("core:backups"), {"notes": "smoke test"})
        self.assertEqual(response.status_code, 302)
        from .models import BackupRecord
        self.assertTrue(BackupRecord.objects.exists())
