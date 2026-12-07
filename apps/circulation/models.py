from django.conf import settings
from django.db import models
from django.utils import timezone


class BorrowTransaction(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        ACTIVE = "active", "Borrowed"
        RETURNED = "returned", "Returned"
        CANCELLED = "cancelled", "Cancelled"

    reference = models.CharField(max_length=20, unique=True, editable=False)
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="borrow_transactions",
    )
    book = models.ForeignKey(
        "books.Book", on_delete=models.PROTECT, related_name="borrow_transactions",
    )
    status = models.CharField(max_length=20, choices=Status.choices,
                              default=Status.REQUESTED, db_index=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="reviewed_borrow_transactions",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    borrow_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True, db_index=True)
    returned_at = models.DateTimeField(null=True, blank=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="received_returns",
    )
    notes = models.CharField(max_length=255, blank=True)
    rejection_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-requested_at"]
        indexes = [
            models.Index(fields=["status", "due_date"]),
            models.Index(fields=["student", "status"]),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = self._generate_reference()
        super().save(*args, **kwargs)

    @staticmethod
    def _generate_reference():
        stamp = timezone.localtime().strftime("%y%m%d")
        last = BorrowTransaction.objects.filter(reference__startswith=f"BR{stamp}").count() + 1
        candidate = f"BR{stamp}{last:04d}"
        while BorrowTransaction.objects.filter(reference=candidate).exists():
            last += 1
            candidate = f"BR{stamp}{last:04d}"
        return candidate

    @property
    def is_overdue(self):
        return (
            self.status == self.Status.ACTIVE
            and self.due_date is not None
            and self.due_date < timezone.localdate()
        )

    @property
    def days_overdue(self):
        if not self.is_overdue:
            return 0
        return (timezone.localdate() - self.due_date).days

    @property
    def first_item(self):
        return self.items.select_related("copy__book").first()

    @property
    def book_title(self):
        item = self.first_item
        return item.copy.book.title if item else self.book.title

    def __str__(self):
        return f"{self.reference} — {self.student.display_name}"


class BorrowTransactionItem(models.Model):
    transaction = models.ForeignKey(
        BorrowTransaction, on_delete=models.CASCADE, related_name="items",
    )
    copy = models.ForeignKey(
        "books.BookCopy", on_delete=models.PROTECT, related_name="borrow_items",
    )
    returned_at = models.DateTimeField(null=True, blank=True)
    return_condition = models.CharField(max_length=10, blank=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = "borrowed copy"
        verbose_name_plural = "borrowed copies"
        constraints = [
            # A physical copy cannot sit in two open borrowing transactions.
            models.UniqueConstraint(
                fields=["copy"], condition=models.Q(returned_at__isnull=True),
                name="unique_open_borrow_per_copy",
            ),
        ]

    def __str__(self):
        return f"{self.copy.copy_code} @ {self.transaction.reference}"


class Reservation(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        READY = "ready", "Ready for pickup"
        FULFILLED = "fulfilled", "Fulfilled"
        EXPIRED = "expired", "Expired"
        CANCELLED = "cancelled", "Cancelled"

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="reservations",
    )
    book = models.ForeignKey(
        "books.Book", on_delete=models.CASCADE, related_name="reservations",
    )
    status = models.CharField(max_length=20, choices=Status.choices,
                              default=Status.PENDING, db_index=True)
    reserved_at = models.DateTimeField(auto_now_add=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    fulfilled_at = models.DateTimeField(null=True, blank=True)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="handled_reservations",
    )
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["reserved_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "book"],
                condition=models.Q(status__in=["pending", "ready"]),
                name="unique_active_reservation",
            ),
        ]

    def __str__(self):
        return f"{self.book.title} — {self.student.display_name}"
