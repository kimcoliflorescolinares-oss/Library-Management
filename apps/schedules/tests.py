"""Library status and schedule calculation tests (Asia/Manila)."""
from datetime import datetime, time
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from .models import LibraryHoliday, LibrarySchedule
from .services import CLOSED, LUNCH, OPEN, get_library_status

MANILA = "Asia/Manila"


def manila(year, month, day, hour, minute=0):
    naive = datetime(year, month, day, hour, minute)
    return timezone.make_aware(naive, timezone.get_fixed_timezone(480))


@override_settings(TIME_ZONE=MANILA)
class LibraryStatusTests(TestCase):
    def setUp(self):
        for weekday in range(7):
            LibrarySchedule.objects.create(
                day_of_week=weekday,
                is_open=weekday < 5,
                morning_start=time(8, 0),
                morning_end=time(12, 0),
                afternoon_start=time(13, 0),
                afternoon_end=time(17, 0),
            )

    def test_morning_session_is_open(self):
        status = get_library_status(manila(2026, 3, 2, 9, 30))  # Monday
        self.assertEqual(status.status, OPEN)
        self.assertEqual(status.label, "OPEN")
        self.assertTrue(status.message)

    def test_lunch_break(self):
        status = get_library_status(manila(2026, 3, 2, 12, 30))
        self.assertEqual(status.status, LUNCH)
        self.assertEqual(status.label, "LUNCH BREAK")

    def test_afternoon_session_is_open(self):
        status = get_library_status(manila(2026, 3, 2, 14, 0))
        self.assertEqual(status.status, OPEN)

    def test_before_opening_is_closed_with_next_opening(self):
        status = get_library_status(manila(2026, 3, 2, 7, 0))
        self.assertEqual(status.status, CLOSED)
        self.assertIsNotNone(status.next_opening)
        self.assertIn("Opens", status.next_change_label)

    def test_after_closing_is_closed_and_next_opening_is_tomorrow(self):
        status = get_library_status(manila(2026, 3, 2, 18, 0))
        self.assertEqual(status.status, CLOSED)
        self.assertEqual(status.next_opening.date(), manila(2026, 3, 3, 8).date())

    def test_weekend_is_closed(self):
        status = get_library_status(manila(2026, 3, 7, 10, 0))  # Saturday
        self.assertEqual(status.status, CLOSED)

    def test_holiday_closes_library(self):
        LibraryHoliday.objects.create(
            date=manila(2026, 3, 2, 0).date(), name="Founding Anniversary",
            kind=LibraryHoliday.Kind.HOLIDAY, is_closed=True,
        )
        status = get_library_status(manila(2026, 3, 2, 9, 0))
        self.assertEqual(status.status, CLOSED)
        self.assertIn("Founding Anniversary", status.message)

    def test_special_hours_override_schedule(self):
        LibraryHoliday.objects.create(
            date=manila(2026, 3, 2, 0).date(), name="Half day",
            kind=LibraryHoliday.Kind.SPECIAL_HOURS, is_closed=False,
            morning_start=time(8, 0), morning_end=time(10, 0),
            afternoon_start=time(10, 30), afternoon_end=time(12, 0),
        )
        self.assertEqual(get_library_status(manila(2026, 3, 2, 9, 0)).status, OPEN)
        self.assertEqual(get_library_status(manila(2026, 3, 2, 14, 0)).status, CLOSED)

    def test_countdown_points_at_next_change(self):
        status = get_library_status(manila(2026, 3, 2, 11, 30))
        self.assertEqual(status.status, OPEN)
        self.assertTrue(0 < status.seconds_to_change <= 1800)

    def test_status_api_is_public(self):
        response = self.client.get("/api/status/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn(payload["status"], {OPEN, LUNCH, CLOSED})
        self.assertIn("server_time", payload)


class ScheduleAdminTests(TestCase):
    def setUp(self):
        from apps.accounts.models import Role, User
        self.admin = User.objects.create_user(
            username="schedadmin", email="sched@csap.edu.ph",
            password="AdminPass123!", role=Role.ADMIN,
        )

    def test_schedule_validation_rejects_inverted_sessions(self):
        self.client.force_login(self.admin)
        schedule = LibrarySchedule.objects.create(day_of_week=0)
        response = self.client.post(
            f"/schedule/manage/{schedule.pk}/",
            {"is_open": "on", "morning_start": "13:00", "morning_end": "12:00",
             "afternoon_start": "09:00", "afternoon_end": "17:00"},
        )
        self.assertEqual(response.status_code, 200)
        schedule.refresh_from_db()
        self.assertEqual(schedule.morning_start, time(8, 0))
