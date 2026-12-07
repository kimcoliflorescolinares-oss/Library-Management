from django.contrib import admin

from .models import BorrowTransaction, BorrowTransactionItem, Reservation


class BorrowTransactionItemInline(admin.TabularInline):
    model = BorrowTransactionItem
    extra = 0


@admin.register(BorrowTransaction)
class BorrowTransactionAdmin(admin.ModelAdmin):
    list_display = ("reference", "student", "status", "borrow_date", "due_date",
                    "returned_at")
    list_filter = ("status",)
    search_fields = ("reference", "student__last_name", "student__student_id")
    inlines = [BorrowTransactionItemInline]


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("book", "student", "status", "reserved_at", "expires_at")
    list_filter = ("status",)
    search_fields = ("book__title", "student__last_name")
