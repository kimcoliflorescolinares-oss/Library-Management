from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.accounts.permissions import staff_required, student_required
from apps.audit.services import log_action
from apps.books.models import Book, BookCopy

from .models import BorrowTransaction, BorrowTransactionItem, Reservation
from .services import (CirculationError, active_borrow_count, approve_request,
                       cancel_reservation, create_request, create_reservation,
                       expire_reservations, fulfil_reservation, mark_ready,
                       overdue_transactions, reject_request, return_item)


# ---------------------------------------------------------------------------
# Student actions
# ---------------------------------------------------------------------------
@student_required
def request_book(request, book_pk):
    book = get_object_or_404(Book.objects.active(), pk=book_pk)
    if request.method != "POST":
        return redirect("books:book_detail", pk=book.pk)
    try:
        tx = create_request(request.user, book, note=(request.POST.get("note") or "")[:255])
    except CirculationError as exc:
        messages.error(request, str(exc))
        return redirect("books:book_detail", pk=book.pk)
    log_action(request, "borrow.request", f"Requested '{book.title}' ({tx.reference})",
               target=tx)
    messages.success(
        request,
        f"Request submitted ({tx.reference}). A librarian will review it shortly.",
    )
    return redirect("circulation:my_borrowings")


@student_required
def reserve_book(request, book_pk):
    book = get_object_or_404(Book.objects.active(), pk=book_pk)
    if request.method != "POST":
        return redirect("books:book_detail", pk=book.pk)
    try:
        reservation = create_reservation(request.user, book)
    except CirculationError as exc:
        messages.error(request, str(exc))
        return redirect("books:book_detail", pk=book.pk)
    log_action(request, "reservation.create", f"Reserved '{book.title}'",
               target=reservation)
    messages.success(request, "Reservation placed. You will be notified when a copy is available.")
    return redirect("circulation:my_reservations")


@student_required
def my_borrowings(request):
    transactions = BorrowTransaction.objects.filter(
        student=request.user
    ).select_related("book").prefetch_related("items__copy__book")
    return render(request, "circulation/my_borrowings.html", {
        "transactions": transactions,
        "active": transactions.filter(status=BorrowTransaction.Status.ACTIVE),
        "limit": active_borrow_count(request.user),
    })


@student_required
def my_reservations(request):
    expire_reservations()
    reservations = Reservation.objects.filter(
        student=request.user
    ).select_related("book")
    return render(request, "circulation/my_reservations.html", {
        "reservations": reservations,
    })


@student_required
def cancel_my_reservation(request, pk):
    reservation = get_object_or_404(Reservation, pk=pk, student=request.user)
    if request.method == "POST":
        try:
            cancel_reservation(reservation, staff=request.user, reason="Cancelled by student")
            log_action(request, "reservation.cancel",
                       f"Cancelled reservation for '{reservation.book.title}'",
                       target=reservation)
            messages.success(request, "Reservation cancelled.")
        except CirculationError as exc:
            messages.error(request, str(exc))
    return redirect("circulation:my_reservations")


# ---------------------------------------------------------------------------
# Staff circulation desk
# ---------------------------------------------------------------------------
@staff_required
def request_list(request):
    status = request.GET.get("status", BorrowTransaction.Status.REQUESTED)
    qs = BorrowTransaction.objects.select_related("student", "book", "reviewed_by")
    if status in dict(BorrowTransaction.Status.choices):
        qs = qs.filter(status=status)
    query = (request.GET.get("q") or "").strip()
    if query:
        qs = qs.filter(
            Q(reference__icontains=query) | Q(student__last_name__icontains=query)
            | Q(student__student_id__icontains=query) | Q(book__title__icontains=query)
        )
    return render(request, "circulation/requests.html", {
        "transactions": qs,
        "status": status,
        "statuses": BorrowTransaction.Status.choices,
        "query": query,
        "pending_count": BorrowTransaction.objects.filter(
            status=BorrowTransaction.Status.REQUESTED).count(),
    })


@staff_required
def approve(request, pk):
    transaction_row = get_object_or_404(BorrowTransaction, pk=pk)
    if request.method == "POST":
        copy = None
        copy_id = request.POST.get("copy")
        if copy_id:
            copy = BookCopy.objects.filter(pk=copy_id, book=transaction_row.book).first()
        try:
            approve_request(transaction_row, request.user, copy=copy)
            log_action(request, "borrow.approve",
                       f"Approved {transaction_row.reference}", target=transaction_row)
            messages.success(request, f"{transaction_row.reference} approved and a copy assigned.")
        except CirculationError as exc:
            messages.error(request, str(exc))
    return redirect("circulation:request_list")


@staff_required
def reject(request, pk):
    transaction_row = get_object_or_404(BorrowTransaction, pk=pk)
    if request.method == "POST":
        try:
            reject_request(transaction_row, request.user,
                           request.POST.get("reason", ""))
            log_action(request, "borrow.reject",
                       f"Rejected {transaction_row.reference}", target=transaction_row)
            messages.warning(request, f"{transaction_row.reference} rejected.")
        except CirculationError as exc:
            messages.error(request, str(exc))
    return redirect("circulation:request_list")


@staff_required
def active_loans(request):
    qs = BorrowTransaction.objects.filter(
        status=BorrowTransaction.Status.ACTIVE
    ).select_related("student", "book").prefetch_related("items__copy__book")
    query = (request.GET.get("q") or "").strip()
    if query:
        qs = qs.filter(
            Q(reference__icontains=query) | Q(student__last_name__icontains=query)
            | Q(student__student_id__icontains=query) | Q(book__title__icontains=query)
        )
    paginator = Paginator(qs, 20)
    page = paginator.get_page(request.GET.get("page"))
    return render(request, "circulation/active_loans.html", {
        "page_obj": page, "transactions": page.object_list, "query": query,
        "today": timezone.localdate(),
    })


@staff_required
def return_loan(request, pk):
    transaction_row = get_object_or_404(BorrowTransaction, pk=pk)
    if request.method == "POST":
        condition = request.POST.get("condition") or BookCopy.Condition.GOOD
        if condition not in dict(BookCopy.Condition.choices):
            condition = BookCopy.Condition.GOOD
        try:
            return_item(transaction_row, request.user, condition=condition)
            log_action(request, "borrow.return",
                       f"Return recorded for {transaction_row.reference}",
                       target=transaction_row)
            messages.success(request, f"Return recorded for {transaction_row.reference}.")
        except CirculationError as exc:
            messages.error(request, str(exc))
    return redirect(request.POST.get("next") or "circulation:active_loans")


@staff_required
def overdue(request):
    return render(request, "circulation/overdue.html", {
        "transactions": overdue_transactions(),
        "today": timezone.localdate(),
    })


@staff_required
def reservation_list(request):
    expire_reservations()
    status = request.GET.get("status") or Reservation.Status.PENDING
    qs = Reservation.objects.select_related("student", "book")
    if status in dict(Reservation.Status.choices):
        qs = qs.filter(status=status)
    return render(request, "circulation/reservations.html", {
        "reservations": qs,
        "status": status,
        "statuses": Reservation.Status.choices,
    })


@staff_required
def reservation_action(request, pk, action):
    reservation = get_object_or_404(Reservation, pk=pk)
    if request.method == "POST":
        try:
            if action == "ready":
                mark_ready(reservation, request.user)
                messages.success(request, "Reservation marked ready; the student was notified.")
            elif action == "fulfil":
                fulfil_reservation(reservation, request.user)
                messages.success(request, "Reservation fulfilled.")
            elif action == "cancel":
                cancel_reservation(reservation, request.user,
                                   request.POST.get("reason", "Cancelled by library staff"))
                messages.success(request, "Reservation cancelled.")
            else:
                messages.error(request, "Unknown reservation action.")
            log_action(request, f"reservation.{action}", f"Reservation #{pk}", target=reservation)
        except CirculationError as exc:
            messages.error(request, str(exc))
    return redirect("circulation:reservation_list")


@staff_required
def transaction_detail(request, pk):
    transaction_row = get_object_or_404(
        BorrowTransaction.objects.select_related("student", "book", "reviewed_by"),
        pk=pk,
    )
    return render(request, "circulation/transaction_detail.html", {
        "tx": transaction_row,
        "items": transaction_row.items.select_related("copy__book"),
        "available_copies": BookCopy.objects.filter(
            book=transaction_row.book, status=BookCopy.Status.AVAILABLE),
    })
