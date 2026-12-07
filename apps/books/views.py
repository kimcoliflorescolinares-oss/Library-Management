from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import any_role_required, staff_required
from apps.audit.services import log_action
from apps.circulation.models import BorrowTransaction, Reservation

from .forms import BookCategoryForm, BookCopyForm, BookForm
from .models import Book, BookCategory, BookCopy


def _catalog_queryset(request):
    qs = (Book.objects.active().select_related("category")
          .with_availability().order_by("title"))
    query = (request.GET.get("q") or "").strip()
    category = request.GET.get("category") or ""
    availability = request.GET.get("availability") or ""
    if query:
        qs = qs.filter(
            Q(title__icontains=query) | Q(author__icontains=query)
            | Q(isbn__icontains=query) | Q(description__icontains=query)
            | Q(category__name__icontains=query)
        )
    if category:
        qs = qs.filter(category_id=category)
    if availability == "available":
        qs = qs.filter(copies__status=BookCopy.Status.AVAILABLE).distinct()
    elif availability == "unavailable":
        qs = qs.exclude(copies__status=BookCopy.Status.AVAILABLE).distinct()
    return qs, query, category, availability


@any_role_required
def catalog(request):
    qs, query, category, availability = _catalog_queryset(request)
    paginator = Paginator(qs, 12)
    page = paginator.get_page(request.GET.get("page"))
    return render(request, "books/catalog.html", {
        "page_obj": page,
        "books": page.object_list,
        "categories": BookCategory.objects.filter(is_active=True),
        "query": query,
        "category_id": category,
        "availability": availability,
        "total": qs.count(),
    })


@any_role_required
def book_detail(request, pk):
    book = get_object_or_404(
        Book.objects.select_related("category").with_availability(), pk=pk,
    )
    copies = book.copies.all()
    user = request.user
    context = {
        "book": book,
        "copies": copies,
        "available_copies": copies.filter(status=BookCopy.Status.AVAILABLE),
    }
    if user.is_student:
        context["my_request"] = BorrowTransaction.objects.filter(
            student=user, book=book,
            status__in=[BorrowTransaction.Status.REQUESTED,
                        BorrowTransaction.Status.ACTIVE],
        ).first()
        context["my_reservation"] = Reservation.objects.filter(
            student=user, book=book,
            status__in=[Reservation.Status.PENDING, Reservation.Status.READY],
        ).first()
        context["my_borrow_count"] = BorrowTransaction.objects.filter(
            student=user, status=BorrowTransaction.Status.ACTIVE
        ).count()
    return render(request, "books/book_detail.html", context)


# ---------------------------------------------------------------------------
# Staff catalog management
# ---------------------------------------------------------------------------
@staff_required
def manage_books(request):
    qs = Book.objects.select_related("category").with_availability()
    query = (request.GET.get("q") or "").strip()
    if query:
        qs = qs.filter(Q(title__icontains=query) | Q(author__icontains=query)
                       | Q(isbn__icontains=query))
    if request.GET.get("archived") == "1":
        qs = qs.filter(is_archived=True)
    else:
        qs = qs.filter(is_archived=False)
    return render(request, "books/manage_books.html", {
        "books": qs, "query": query,
        "archived": request.GET.get("archived") == "1",
    })


@staff_required
def book_create(request):
    if request.method == "POST":
        form = BookForm(request.POST, request.FILES)
        if form.is_valid():
            book = form.save(commit=False)
            book.created_by = request.user
            book.save()
            log_action(request, "book.create", f"Created book '{book.title}'", target=book)
            if book.cover_image:
                log_action(request, "book.cover.upload",
                           f"Uploaded cover for '{book.title}'", target=book)
                messages.success(request, f"'{book.title}' was added with its book cover.")
            else:
                messages.success(request, f"'{book.title}' was added. "
                                          "Add its physical copies next.")
            return redirect("books:book_edit", pk=book.pk)
    else:
        form = BookForm()
    return render(request, "books/book_form.html", {"form": form, "title": "Add book"})


@staff_required
def book_edit(request, pk):
    book = get_object_or_404(Book, pk=pk)
    if request.method == "POST":
        if "copy_submit" in request.POST:
            copy_form = BookCopyForm(request.POST)
            if copy_form.is_valid():
                copy = copy_form.save(commit=False)
                copy.book = book
                copy.save()
                log_action(request, "bookcopy.create",
                           f"Added copy {copy.copy_code} to '{book.title}'", target=copy)
                messages.success(request, f"Copy {copy.copy_code} added.")
                return redirect("books:book_edit", pk=book.pk)
        else:
            cover_uploaded = bool(request.FILES.get("cover_image"))
            form = BookForm(request.POST, request.FILES, instance=book)
            if form.is_valid():
                form.save()
                log_action(request, "book.update", f"Updated book '{book.title}'", target=book)
                if cover_uploaded:
                    log_action(request, "book.cover.upload",
                               f"Replaced cover for '{book.title}'", target=book)
                    messages.success(request, "Book details and cover image updated.")
                else:
                    messages.success(request, "Book details updated.")
                return redirect("books:book_edit", pk=book.pk)
            copy_form = BookCopyForm()
    else:
        form = BookForm(instance=book)
        copy_form = BookCopyForm()
    return render(request, "books/book_form.html", {
        "form": form, "copy_form": copy_form, "book": book,
        "copies": book.copies.all(), "title": "Edit book",
    })


@staff_required
def book_cover_remove(request, pk):
    """Remove a book cover. Admin and librarian only; students get a 403."""
    book = get_object_or_404(Book, pk=pk)
    if request.method != "POST":
        return redirect("books:book_edit", pk=book.pk)

    if not book.cover_image:
        messages.info(request, "This book has no cover image to remove.")
        return redirect("books:book_edit", pk=book.pk)

    stored_name = book.cover_image.name
    storage = book.cover_image.storage
    book.cover_image = None
    book.save(update_fields=["cover_image", "updated_at"])
    try:
        if storage.exists(stored_name):
            storage.delete(stored_name)
    except Exception:  # the row is already cleared; storage cleanup is best effort
        pass
    log_action(request, "book.cover.remove",
               f"Removed cover for '{book.title}'", target=book)
    messages.success(request, f"Book cover removed from '{book.title}'. "
                              "The default placeholder is shown instead.")
    return redirect("books:book_edit", pk=book.pk)


@staff_required
def book_archive(request, pk):
    book = get_object_or_404(Book, pk=pk)
    if request.method == "POST":
        book.is_archived = not book.is_archived
        book.save(update_fields=["is_archived"])
        log_action(request, "book.archive",
                   f"'{book.title}' {'archived' if book.is_archived else 'restored'}",
                   target=book)
        messages.success(request, f"'{book.title}' was "
                         f"{'archived' if book.is_archived else 'restored'}.")
    return redirect("books:manage_books")


@staff_required
def copy_edit(request, pk):
    copy = get_object_or_404(BookCopy.objects.select_related("book"), pk=pk)
    if request.method == "POST":
        form = BookCopyForm(request.POST, instance=copy)
        if form.is_valid():
            form.save()
            log_action(request, "bookcopy.update",
                       f"Updated copy {copy.copy_code}", target=copy)
            messages.success(request, f"Copy {copy.copy_code} updated.")
            return redirect("books:book_edit", pk=copy.book_id)
    else:
        form = BookCopyForm(instance=copy)
    return render(request, "books/copy_form.html", {"form": form, "copy": copy})


@staff_required
def category_list(request):
    categories = BookCategory.objects.annotate(book_count=Count("books"))
    form = BookCategoryForm(request.POST or None)
    if request.method == "POST":
        if request.user.is_administrator:
            if form.is_valid():
                category = form.save()
                log_action(request, "category.create",
                           f"Created category {category.name}", target=category)
                messages.success(request, f"Category '{category.name}' created.")
                return redirect("books:category_list")
        else:
            messages.error(request, "Only administrators can manage categories.")
            return redirect("books:category_list")
    return render(request, "books/category_list.html", {
        "categories": categories, "form": form,
    })


@staff_required
def category_toggle(request, pk):
    category = get_object_or_404(BookCategory, pk=pk)
    if request.method == "POST":
        if not request.user.is_administrator:
            messages.error(request, "Only administrators can manage categories.")
        else:
            category.is_active = not category.is_active
            category.save(update_fields=["is_active"])
            log_action(request, "category.toggle", f"{category.name} toggled", target=category)
            messages.success(request, "Category updated.")
    return redirect("books:category_list")
