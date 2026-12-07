"""Borrowing, returning and reservation business rules."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.books.models import Book, BookCopy
from apps.core.utils import day_start
from apps.notifications.models import Notification
from apps.notifications.services import notify

from .models import BorrowTransaction, BorrowTransactionItem, Reservation


class CirculationError(Exception):
    pass


def active_borrow_count(student):
    return BorrowTransactionItem.objects.filter(
        transaction__student=student,
        transaction__status__in=[BorrowTransaction.Status.ACTIVE,
                                 BorrowTransaction.Status.APPROVED],
        returned_at__isnull=True,
    ).count()


def borrowing_limit():
    from apps.core.models import SystemSetting
    return SystemSetting.get_int("borrow_limit", settings.LIBRARY_DEFAULT_BORROW_LIMIT)


def loan_days():
    from apps.core.models import SystemSetting
    return SystemSetting.get_int("loan_days", settings.LIBRARY_DEFAULT_LOAN_DAYS)


@transaction.atomic
def create_request(student, book, note=""):
    if book.is_archived:
        raise CirculationError("This title is archived and cannot be borrowed.")
    if not book.is_available:
        raise CirculationError(
            "No copy is currently available. You can reserve this book instead."
        )
    open_request = BorrowTransaction.objects.filter(
        student=student, book=book,
        status__in=[BorrowTransaction.Status.REQUESTED, BorrowTransaction.Status.APPROVED],
    ).exists()
    if open_request:
        raise CirculationError("You already have a pending request for this book.")
    if active_borrow_count(student) >= borrowing_limit():
        raise CirculationError(
            f"You have reached the borrowing limit of {borrowing_limit()} book(s)."
        )
    return BorrowTransaction.objects.create(student=student, book=book, notes=note)


@transaction.atomic
def approve_request(transaction_row, staff, copy=None):
    tx = BorrowTransaction.objects.select_for_update().get(pk=transaction_row.pk)
    if tx.status != BorrowTransaction.Status.REQUESTED:
        raise CirculationError("Only pending requests can be approved.")
    if active_borrow_count(tx.student) >= borrowing_limit():
        raise CirculationError("The student has reached the borrowing limit.")

    if copy is None:
        copy = (
            BookCopy.objects.select_for_update()
            .filter(book=tx.book, status=BookCopy.Status.AVAILABLE)
            .order_by("pk")
            .first()
        )
    if copy is None:
        raise CirculationError("No available copy of this title could be assigned.")
    if copy.book_id != tx.book_id:
        raise CirculationError("The selected copy does not match the requested title.")

    copy.status = BookCopy.Status.BORROWED
    copy.save(update_fields=["status"])

    today = timezone.localdate()
    tx.status = BorrowTransaction.Status.ACTIVE
    tx.reviewed_by = staff
    tx.reviewed_at = timezone.now()
    tx.borrow_date = today
    tx.due_date = today + timedelta(days=loan_days())
    tx.save()

    BorrowTransactionItem.objects.create(transaction=tx, copy=copy)

    notify(
        tx.student, "Borrowing request approved",
        f"Your request for '{copy.book.title}' was approved. Due date: "
        f"{tx.due_date:%B %d, %Y}. Please collect the book at the circulation desk.",
        kind=Notification.Kind.BORROW, link="/circulation/my-borrowings/",
    )
    return tx


@transaction.atomic
def reject_request(transaction_row, staff, reason=""):
    tx = BorrowTransaction.objects.select_for_update().get(pk=transaction_row.pk)
    if tx.status != BorrowTransaction.Status.REQUESTED:
        raise CirculationError("Only pending requests can be rejected.")
    tx.status = BorrowTransaction.Status.REJECTED
    tx.reviewed_by = staff
    tx.reviewed_at = timezone.now()
    tx.rejection_reason = reason[:255]
    tx.save()
    notify(
        tx.student, "Borrowing request rejected",
        f"Your request was not approved. {reason}".strip(),
        kind=Notification.Kind.BORROW, link="/circulation/my-borrowings/",
    )
    return tx


@transaction.atomic
def return_item(transaction_row, staff, condition=None, copy=None):
    tx = BorrowTransaction.objects.select_for_update().get(pk=transaction_row.pk)
    if tx.status not in (BorrowTransaction.Status.ACTIVE,):
        raise CirculationError("This transaction is not an active borrowing.")

    items = list(tx.items.select_related("copy__book").filter(returned_at__isnull=True))
    if not items:
        raise CirculationError("Every copy on this transaction was already returned.")
    item = None
    if copy is not None:
        item = next((i for i in items if i.copy_id == copy.pk), None)
    item = item or items[0]

    now = timezone.now()
    item.returned_at = now
    item.return_condition = condition or item.copy.Condition.GOOD
    item.save()

    book_copy = BookCopy.objects.select_for_update().get(pk=item.copy_id)
    book_copy.condition = item.return_condition
    book_copy.status = (
        BookCopy.Status.DAMAGED
        if item.return_condition == BookCopy.Condition.POOR
        else BookCopy.Status.AVAILABLE
    )
    book_copy.save(update_fields=["condition", "status"])

    remaining = tx.items.filter(returned_at__isnull=True).count()
    if remaining == 0:
        tx.status = BorrowTransaction.Status.RETURNED
        tx.returned_at = now
        tx.received_by = staff
        tx.save()
    notify(
        tx.student, "Book returned",
        f"'{item.copy.book.title}' was recorded as returned. Thank you!",
        kind=Notification.Kind.RETURN, link="/circulation/my-borrowings/",
    )
    return tx


@transaction.atomic
def create_reservation(student, book):
    if book.is_archived:
        raise CirculationError("This title is unavailable for reservation.")
    if Reservation.objects.filter(
        student=student, book=book,
        status__in=[Reservation.Status.PENDING, Reservation.Status.READY],
    ).exists():
        raise CirculationError("You already have an active reservation for this book.")
    if book.is_available:
        raise CirculationError(
            "A copy is available now — submit a borrowing request instead."
        )
    return Reservation.objects.create(student=student, book=book)


@transaction.atomic
def fulfil_reservation(reservation, staff):
    res = Reservation.objects.select_for_update().get(pk=reservation.pk)
    if res.status not in (Reservation.Status.PENDING, Reservation.Status.READY):
        raise CirculationError("This reservation is no longer active.")
    res.status = Reservation.Status.FULFILLED
    res.fulfilled_at = timezone.now()
    res.handled_by = staff
    res.save()
    notify(res.student, "Reservation fulfilled",
           f"Your reservation for '{res.book.title}' was completed.",
           kind=Notification.Kind.RESERVATION)
    return res


@transaction.atomic
def cancel_reservation(reservation, staff=None, reason=""):
    res = Reservation.objects.select_for_update().get(pk=reservation.pk)
    if res.status in (Reservation.Status.FULFILLED, Reservation.Status.CANCELLED):
        raise CirculationError("This reservation cannot be cancelled.")
    res.status = Reservation.Status.CANCELLED
    res.handled_by = staff
    res.notes = reason[:255]
    res.save()
    notify(res.student, "Reservation cancelled",
           f"Your reservation for '{res.book.title}' was cancelled. {reason}".strip(),
           kind=Notification.Kind.RESERVATION)
    return res


@transaction.atomic
def mark_ready(reservation, staff):
    res = Reservation.objects.select_for_update().get(pk=reservation.pk)
    if res.status != Reservation.Status.PENDING:
        raise CirculationError("Only pending reservations can be marked ready.")
    res.status = Reservation.Status.READY
    res.ready_at = timezone.now()
    res.expires_at = timezone.now() + timedelta(
        days=settings.LIBRARY_RESERVATION_HOLD_DAYS
    )
    res.handled_by = staff
    res.save()
    notify(res.student, "Reservation ready for pickup",
           f"'{res.book.title}' is being held for you until "
           f"{timezone.localtime(res.expires_at):%B %d, %Y %I:%M %p}.",
           kind=Notification.Kind.RESERVATION, link="/circulation/my-reservations/")
    return res


def expire_reservations():
    now = timezone.now()
    expired = Reservation.objects.filter(
        status=Reservation.Status.READY, expires_at__lt=now
    )
    count = 0
    for res in expired:
        res.status = Reservation.Status.EXPIRED
        res.save(update_fields=["status"])
        notify(res.student, "Reservation expired",
               f"Your reservation for '{res.book.title}' expired.",
               kind=Notification.Kind.RESERVATION)
        count += 1
    return count


def overdue_transactions():
    today = timezone.localdate()
    return BorrowTransaction.objects.filter(
        status=BorrowTransaction.Status.ACTIVE, due_date__lt=today
    ).select_related("student")


def send_due_reminders(days_ahead=1):
    """Notify students about loans due soon and overdue loans (idempotent per day)."""
    today = timezone.localdate()
    sent = 0
    soon = BorrowTransaction.objects.filter(
        status=BorrowTransaction.Status.ACTIVE,
        due_date=today + timedelta(days=days_ahead),
    ).select_related("student")
    today_start = day_start(today)
    for tx in soon:
        if not Notification.objects.filter(
            recipient=tx.student, kind=Notification.Kind.DUE,
            created_at__gte=today_start, message__contains=tx.reference,
        ).exists():
            notify(tx.student, "Book due soon",
                   f"'{tx.book_title}' ({tx.reference}) is due on "
                   f"{tx.due_date:%B %d, %Y}.",
                   kind=Notification.Kind.DUE, link="/circulation/my-borrowings/")
            sent += 1
    for tx in overdue_transactions():
        if not Notification.objects.filter(
            recipient=tx.student, kind=Notification.Kind.OVERDUE,
            created_at__gte=today_start, message__contains=tx.reference,
        ).exists():
            notify(tx.student, "Book overdue",
                   f"'{tx.book_title}' ({tx.reference}) was due on "
                   f"{tx.due_date:%B %d, %Y}. Please return it to the library.",
                   kind=Notification.Kind.OVERDUE, link="/circulation/my-borrowings/")
            sent += 1
    return sent
