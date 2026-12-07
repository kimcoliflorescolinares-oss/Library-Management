"""Borrowing, returning, reservation and limit tests."""
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import ApprovalStatus, Role, User
from apps.books.models import Book, BookCategory, BookCopy

from .models import BorrowTransaction, Reservation
from .services import (CirculationError, approve_request, create_request,
                       create_reservation, mark_ready, reject_request, return_item)


class CirculationTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = BookCategory.objects.create(name="Filipiniana")
        cls.book = Book.objects.create(
            isbn="9789710000001", title="Noli Me Tangere", author="Jose Rizal",
            category=cls.category, publisher="Anvil", publication_year=2006,
        )
        cls.copy = BookCopy.objects.create(book=cls.book, copy_code="FIL-0001")
        cls.student = User.objects.create_user(
            username="2024-020", email="s20@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2024-020",
            first_name="Jose", last_name="Santos",
            approval_status=ApprovalStatus.APPROVED,
        )
        cls.other_student = User.objects.create_user(
            username="2024-021", email="s21@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2024-021",
            first_name="Maria", last_name="Clara",
            approval_status=ApprovalStatus.APPROVED,
        )
        cls.librarian = User.objects.create_user(
            username="lib20", email="lib20@csap.edu.ph", password="LibPass123!",
            role=Role.LIBRARIAN, first_name="Lena", last_name="Lib",
        )


class BorrowingTests(CirculationTestBase):
    def test_request_created_pending(self):
        tx = create_request(self.student, self.book)
        self.assertEqual(tx.status, BorrowTransaction.Status.REQUESTED)
        self.assertTrue(tx.reference.startswith("BR"))

    def test_cannot_request_unavailable_book(self):
        BookCopy.objects.filter(pk=self.copy.pk).update(status=BookCopy.Status.BORROWED)
        with self.assertRaises(CirculationError):
            create_request(self.student, self.book)

    def test_cannot_request_same_book_twice(self):
        create_request(self.student, self.book)
        with self.assertRaises(CirculationError):
            create_request(self.student, self.book)

    def test_approval_assigns_copy_and_due_date(self):
        tx = create_request(self.student, self.book)
        approved = approve_request(tx, self.librarian)
        approved.refresh_from_db()
        self.assertEqual(approved.status, BorrowTransaction.Status.ACTIVE)
        self.assertEqual(approved.items.count(), 1)
        self.copy.refresh_from_db()
        self.assertEqual(self.copy.status, BookCopy.Status.BORROWED)
        self.assertEqual(approved.borrow_date, timezone.localdate())
        self.assertEqual(approved.due_date, timezone.localdate() + timezone.timedelta(days=7))

    def test_availability_reflects_borrowed_copy(self):
        self.assertEqual(self.book.available_copies, 1)
        approve_request(create_request(self.student, self.book), self.librarian)
        self.assertEqual(self.book.available_copies, 0)

    def test_return_makes_copy_available(self):
        tx = approve_request(create_request(self.student, self.book), self.librarian)
        return_item(tx, self.librarian, condition="good")
        tx.refresh_from_db()
        self.copy.refresh_from_db()
        self.assertEqual(tx.status, BorrowTransaction.Status.RETURNED)
        self.assertIsNotNone(tx.returned_at)
        self.assertEqual(self.copy.status, BookCopy.Status.AVAILABLE)

    def test_damaged_return_marks_copy_damaged(self):
        tx = approve_request(create_request(self.student, self.book), self.librarian)
        return_item(tx, self.librarian, condition="poor")
        self.copy.refresh_from_db()
        self.assertEqual(self.copy.status, BookCopy.Status.DAMAGED)

    def test_rejection_notifies_student(self):
        tx = create_request(self.student, self.book)
        reject_request(tx, self.librarian, "Reserved for faculty")
        tx.refresh_from_db()
        self.assertEqual(tx.status, BorrowTransaction.Status.REJECTED)
        self.assertTrue(self.student.notifications.filter(title="Borrowing request rejected").exists())

    @override_settings(LIBRARY_DEFAULT_BORROW_LIMIT=1)
    def test_borrowing_limit_enforced(self):
        second_book = Book.objects.create(
            isbn="9789710000002", title="El Filibusterismo", author="Jose Rizal",
            category=self.category,
        )
        BookCopy.objects.create(book=second_book, copy_code="FIL-0002")
        approve_request(create_request(self.student, self.book), self.librarian)
        with self.assertRaises(CirculationError):
            create_request(self.student, second_book)

    def test_overdue_flag(self):
        tx = approve_request(create_request(self.student, self.book), self.librarian)
        tx.due_date = timezone.localdate() - timezone.timedelta(days=3)
        tx.save()
        self.assertTrue(tx.is_overdue)
        self.assertEqual(tx.days_overdue, 3)


class ReservationTests(CirculationTestBase):
    def setUp(self):
        BookCopy.objects.filter(pk=self.copy.pk).update(status=BookCopy.Status.BORROWED)

    def test_reserve_unavailable_book(self):
        reservation = create_reservation(self.student, self.book)
        self.assertEqual(reservation.status, Reservation.Status.PENDING)

    def test_cannot_reserve_available_book(self):
        BookCopy.objects.filter(pk=self.copy.pk).update(status=BookCopy.Status.AVAILABLE)
        with self.assertRaises(CirculationError):
            create_reservation(self.student, self.book)

    def test_duplicate_reservation_rejected(self):
        create_reservation(self.student, self.book)
        with self.assertRaises(CirculationError):
            create_reservation(self.student, self.book)

    def test_mark_ready_sets_expiry_and_notifies(self):
        reservation = create_reservation(self.student, self.book)
        mark_ready(reservation, self.librarian)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.READY)
        self.assertIsNotNone(reservation.expires_at)
        self.assertTrue(self.student.notifications.filter(
            title="Reservation ready for pickup").exists())


class CirculationPermissionTests(CirculationTestBase):
    def test_student_cannot_approve(self):
        tx = create_request(self.student, self.book)
        self.client.force_login(self.student)
        response = self.client.post(f"/circulation/requests/{tx.pk}/approve/")
        self.assertEqual(response.status_code, 403)
        tx.refresh_from_db()
        self.assertEqual(tx.status, BorrowTransaction.Status.REQUESTED)

    def test_student_only_sees_own_borrowings(self):
        create_request(self.other_student, self.book)
        self.client.force_login(self.student)
        response = self.client.get("/circulation/my-borrowings/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.other_student.display_name)
