"""Report export and permission tests."""
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import ApprovalStatus, Role, User
from apps.attendance.models import Attendance
from apps.books.models import Book, BookCategory, BookCopy


class ReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            username="repadmin", email="rep@csap.edu.ph",
            password="AdminPass123!", role=Role.ADMIN,
        )
        cls.student = User.objects.create_user(
            username="2024-050", email="s50@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2024-050",
            first_name="Leo", last_name="Tan",
            approval_status=ApprovalStatus.APPROVED,
        )
        cls.category = BookCategory.objects.create(name="Science and Technology")
        cls.book = Book.objects.create(
            isbn="9780132350884", title="Clean Code", author="Robert C. Martin",
            category=cls.category,
        )
        BookCopy.objects.create(book=cls.book, copy_code="SCI-01")
        Attendance.objects.create(student=cls.student, time_in=timezone.now())

    def setUp(self):
        self.client.force_login(self.admin)

    def test_attendance_report_renders_rows(self):
        response = self.client.get(reverse("reports:attendance"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Leo Tan")

    def test_attendance_csv_export(self):
        response = self.client.get(reverse("reports:attendance"), {"export": "csv"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn("Student ID", response.content.decode())

    def test_attendance_pdf_export(self):
        response = self.client.get(reverse("reports:attendance"), {"export": "pdf"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_inventory_report_exports(self):
        for fmt in ("csv", "pdf"):
            with self.subTest(fmt=fmt):
                response = self.client.get(reverse("reports:inventory"), {"export": fmt})
                self.assertEqual(response.status_code, 200)

    def test_circulation_report_accessible(self):
        self.assertEqual(self.client.get(reverse("reports:circulation")).status_code, 200)

    def test_student_cannot_open_reports(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("reports:index")).status_code, 403)
