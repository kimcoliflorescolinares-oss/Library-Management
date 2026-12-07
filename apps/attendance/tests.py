"""Dual QR attendance tests: tokens, rules, duplicate prevention."""
from types import SimpleNamespace
from unittest import mock

from django.core import signing
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import ApprovalStatus, Role, StudentQRCode, User
from apps.courses.models import Course

from .models import Attendance, LibraryQRCode
from .qr import entrance_payload, read_entrance_token, read_student_token, student_payload
from .services import record_attendance

OPEN_STATUS = SimpleNamespace(is_open=True, label="OPEN", message="open")


def open_library(*args, **kwargs):
    return OPEN_STATUS


def closed_library(*args, **kwargs):
    return SimpleNamespace(is_open=False, label="CLOSED", message="closed")


class AttendanceBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.course = Course.objects.create(name="BS Criminology", code="BSCrim")
        cls.student = User.objects.create_user(
            username="2024-010", email="s10@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2024-010", course=cls.course,
            first_name="Ana", last_name="Cruz", approval_status=ApprovalStatus.APPROVED,
        )
        cls.librarian = User.objects.create_user(
            username="lib10", email="lib10@csap.edu.ph", password="LibPass123!",
            role=Role.LIBRARIAN, first_name="Lia", last_name="Rarian",
        )
        cls.library_qr = LibraryQRCode.objects.create(label="Main Entrance")


class QRTokenTests(AttendanceBase):
    def test_student_token_roundtrip(self):
        credential, _ = StudentQRCode.objects.get_or_create(student=self.student)
        raw = student_payload(credential.token)
        self.assertEqual(read_student_token(raw), credential.token)

    def test_tampered_student_token_is_rejected(self):
        credential, _ = StudentQRCode.objects.get_or_create(student=self.student)
        raw = student_payload(credential.token)
        with self.assertRaises(signing.BadSignature):
            read_student_token(raw[:-3] + "abc")

    def test_entrance_token_roundtrip(self):
        raw = entrance_payload(self.library_qr.token)
        self.assertEqual(read_entrance_token(raw), self.library_qr.token)

    @override_settings(LIBRARY_QR_TOKEN_TTL=-1)
    def test_expired_entrance_token_is_rejected(self):
        raw = entrance_payload(self.library_qr.token)
        with self.assertRaises(signing.SignatureExpired):
            read_entrance_token(raw)

    def test_student_qr_contains_no_personal_data(self):
        credential, _ = StudentQRCode.objects.get_or_create(student=self.student)
        raw = student_payload(credential.token)
        self.assertNotIn(self.student.email, raw)
        self.assertNotIn(self.student.student_id, raw)


@mock.patch("apps.attendance.services.get_library_status", side_effect=open_library)
class AttendanceRuleTests(AttendanceBase):
    def test_first_scan_is_time_in(self, _status):
        result = record_attendance(self.student, method="mobile")
        self.assertTrue(result.success)
        self.assertEqual(result.action, "time_in")
        self.assertEqual(Attendance.objects.filter(student=self.student).count(), 1)
        self.assertEqual(Attendance.objects.get(student=self.student).status,
                         Attendance.Status.INSIDE)

    def test_second_scan_is_time_out(self, _status):
        record_attendance(self.student, method="mobile")
        result = record_attendance(self.student, method="mobile")
        self.assertEqual(result.action, "time_out")
        record = Attendance.objects.get(student=self.student)
        self.assertEqual(record.status, Attendance.Status.COMPLETED)
        self.assertIsNotNone(record.time_out)
        self.assertIsNotNone(record.duration_minutes)

    def test_third_scan_starts_a_new_visit(self, _status):
        record_attendance(self.student, method="mobile")
        record_attendance(self.student, method="mobile")
        result = record_attendance(self.student, method="mobile")
        self.assertEqual(result.action, "time_in")
        self.assertEqual(Attendance.objects.filter(student=self.student).count(), 2)

    def test_only_one_active_visit_at_a_time(self, _status):
        record_attendance(self.student, method="mobile")
        inside = Attendance.objects.filter(
            student=self.student, status=Attendance.Status.INSIDE).count()
        self.assertEqual(inside, 1)
        record_attendance(self.student, method="mobile")
        inside_after = Attendance.objects.filter(
            student=self.student, status=Attendance.Status.INSIDE).count()
        self.assertEqual(inside_after, 0)

    def test_staff_scan_records_staff_identity(self, _status):
        result = record_attendance(self.student, method="staff", staff=self.librarian)
        self.assertTrue(result.success)
        self.assertEqual(result.attendance.scanned_by_in, self.librarian)
        self.assertEqual(result.attendance.time_in_method, Attendance.Method.STAFF)

    def test_pending_student_is_rejected(self, _status):
        self.student.approval_status = ApprovalStatus.PENDING
        self.student.save()
        result = record_attendance(self.student, method="mobile")
        self.assertFalse(result.success)
        self.assertEqual(Attendance.objects.count(), 0)

    def test_staff_account_cannot_record_attendance(self, _status):
        result = record_attendance(self.librarian, method="mobile")
        self.assertFalse(result.success)


class ClosedLibraryTests(AttendanceBase):
    @mock.patch("apps.attendance.services.get_library_status", side_effect=closed_library)
    def test_attendance_rejected_when_closed(self, _status):
        result = record_attendance(self.student, method="mobile", require_open=True)
        self.assertFalse(result.success)
        self.assertIn("CLOSED", result.message)
        self.assertEqual(Attendance.objects.count(), 0)

    @mock.patch("apps.attendance.services.get_library_status", side_effect=closed_library)
    def test_override_allows_attendance_when_closed(self, _status):
        result = record_attendance(self.student, method="staff",
                                   staff=self.librarian, allow_when_closed=True)
        self.assertTrue(result.success)


@mock.patch("apps.attendance.services.get_library_status", side_effect=open_library)
class MobileScanEndpointTests(AttendanceBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.student)

    def test_valid_entrance_token_records_time_in(self, _status):
        payload = entrance_payload(self.library_qr.token)
        response = self.client.post(
            reverse("attendance:verify_scan"),
            data={"token": payload}, content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(response.json()["action"], "time_in")

    @override_settings(LIBRARY_QR_TOKEN_TTL=-1)
    def test_expired_token_is_rejected(self, _status):
        payload = entrance_payload(self.library_qr.token)
        response = self.client.post(
            reverse("attendance:verify_scan"),
            data={"token": payload}, content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertTrue(response.json().get("expired"))
        self.assertEqual(Attendance.objects.count(), 0)

    def test_forged_token_is_rejected(self, _status):
        response = self.client.post(
            reverse("attendance:verify_scan"),
            data={"token": "not-a-real-token"}, content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Attendance.objects.count(), 0)

    def test_revoked_entrance_qr_is_rejected(self, _status):
        self.library_qr.is_active = False
        self.library_qr.save()
        payload = entrance_payload(self.library_qr.token)
        response = self.client.post(
            reverse("attendance:verify_scan"),
            data={"token": payload}, content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_unauthenticated_scan_is_redirected(self, _status):
        self.client.logout()
        response = self.client.post(
            reverse("attendance:verify_scan"),
            data={"token": "x"}, content_type="application/json",
        )
        self.assertEqual(response.status_code, 302)


@mock.patch("apps.attendance.services.get_library_status", side_effect=open_library)
class StaffScanEndpointTests(AttendanceBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.librarian)
        self.credential, _ = StudentQRCode.objects.get_or_create(student=self.student)

    def test_preview_shows_student_and_expected_action(self, _status):
        response = self.client.post(
            reverse("attendance:staff_preview"),
            data={"token": student_payload(self.credential.token)},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["action"], "time_in")
        self.assertEqual(Attendance.objects.count(), 0)  # preview records nothing

    def test_confirm_records_attendance_with_staff(self, _status):
        token = student_payload(self.credential.token)
        self.client.post(reverse("attendance:staff_preview"),
                         data={"token": token}, content_type="application/json")
        response = self.client.post(reverse("attendance:staff_confirm"),
                                    data={"token": token}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        record = Attendance.objects.get(student=self.student)
        self.assertEqual(record.scanned_by_in, self.librarian)
        self.assertEqual(record.time_in_method, Attendance.Method.STAFF)

    def test_student_cannot_use_staff_scanner(self, _status):
        self.client.force_login(self.student)
        response = self.client.get(reverse("attendance:staff_scanner"))
        self.assertEqual(response.status_code, 403)

    def test_revoked_student_qr_is_rejected(self, _status):
        self.credential.revoke()
        response = self.client.post(
            reverse("attendance:staff_confirm"),
            data={"token": student_payload(self.credential.token)},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Attendance.objects.count(), 0)
