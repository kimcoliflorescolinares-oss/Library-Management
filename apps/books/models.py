import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.templatetags.static import static
from django.utils.text import slugify

# Formats accepted for book covers. Extensions are matched case-insensitively
# by FileExtensionValidator.
COVER_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]
COVER_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
DEFAULT_BOOK_COVER = "images/default-book-cover.png"


def book_cover_path(instance, filename):
    """Store covers under book_covers/ with a random, code-safe filename.

    The original filename is never reused, which prevents path traversal,
    collisions and executable extensions leaking into media storage.
    """
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    if ext not in COVER_EXTENSIONS:
        ext = "jpg"
    return f"book_covers/{uuid.uuid4().hex}.{ext}"


def cover_upload_limit():
    return getattr(settings, "BOOK_COVER_MAX_BYTES", 5 * 1024 * 1024)


def validate_cover_size(value):
    """Server-side 5 MB ceiling for uploaded covers.

    A stored FieldFile whose file disappeared from disk must not block
    unrelated edits, so missing files are skipped here and handled by the
    cover_url/has_cover fallback instead.
    """
    if not value:
        return
    try:
        size = value.size
    except (OSError, ValueError):
        return
    if size > cover_upload_limit():
        raise ValidationError(
            "Book cover must be 5 MB or smaller. Please upload a smaller image."
        )


class BookCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "book categories"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:120] or uuid.uuid4().hex[:8]
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class BookQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_archived=False)

    def with_availability(self):
        return self.annotate(
            total_copies_count=models.Count("copies", distinct=True),
            available_copies_count=models.Count(
                "copies",
                filter=models.Q(copies__status=BookCopy.Status.AVAILABLE),
                distinct=True,
            ),
        )


class Book(models.Model):
    isbn = models.CharField(max_length=20, unique=True)
    title = models.CharField(max_length=255, db_index=True)
    author = models.CharField(max_length=255, db_index=True)
    publisher = models.CharField(max_length=255, blank=True)
    publication_year = models.PositiveSmallIntegerField(null=True, blank=True)
    category = models.ForeignKey(
        BookCategory, on_delete=models.PROTECT, related_name="books",
    )
    description = models.TextField(blank=True)
    cover_image = models.ImageField(
        upload_to=book_cover_path, blank=True, null=True,
        verbose_name="book cover",
        validators=[
            FileExtensionValidator(allowed_extensions=COVER_EXTENSIONS),
            validate_cover_size,
        ],
    )
    shelf_location = models.CharField(max_length=60, blank=True)
    is_archived = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="books_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = BookQuerySet.as_manager()

    class Meta:
        ordering = ["title"]
        indexes = [
            models.Index(fields=["title"]),
            models.Index(fields=["author"]),
            models.Index(fields=["isbn"]),
        ]

    @property
    def total_copies(self):
        count = getattr(self, "total_copies_count", None)
        return count if count is not None else self.copies.count()

    @property
    def available_copies(self):
        count = getattr(self, "available_copies_count", None)
        if count is not None:
            return count
        return self.copies.filter(status=BookCopy.Status.AVAILABLE).count()

    @property
    def is_available(self):
        return self.available_copies > 0

    @property
    def has_cover(self):
        """True only when an uploaded cover exists on the storage backend.

        A row can still reference a file that was deleted outside Django; the
        exists() check keeps the templates from rendering a broken image.
        """
        if not self.cover_image or not self.cover_image.name:
            return False
        try:
            return self.cover_image.storage.exists(self.cover_image.name)
        except Exception:
            return False

    @property
    def cover_url(self):
        """URL for the cover, falling back to the bundled placeholder."""
        if self.has_cover:
            return self.cover_image.url
        return static(DEFAULT_BOOK_COVER)

    def save(self, *args, **kwargs):
        previous = None
        if self.pk:
            previous = (Book.objects.filter(pk=self.pk)
                        .values_list("cover_image", flat=True).first())
        super().save(*args, **kwargs)
        # Drop the replaced file so media storage does not accumulate orphans.
        if previous and previous != self.cover_image.name:
            storage = self.cover_image.storage
            try:
                if storage.exists(previous):
                    storage.delete(previous)
            except Exception:  # never block a save because cleanup failed
                pass

    def __str__(self):
        return f"{self.title} — {self.author}"


class BookCopy(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        BORROWED = "borrowed", "Borrowed"
        RESERVED = "reserved", "Reserved"
        DAMAGED = "damaged", "Damaged"
        LOST = "lost", "Lost"

    class Condition(models.TextChoices):
        NEW = "new", "New"
        GOOD = "good", "Good"
        FAIR = "fair", "Fair"
        POOR = "poor", "Poor"

    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="copies")
    copy_code = models.CharField(max_length=40, unique=True)
    status = models.CharField(max_length=20, choices=Status.choices,
                              default=Status.AVAILABLE, db_index=True)
    acquisition_date = models.DateField(null=True, blank=True)
    condition = models.CharField(max_length=10, choices=Condition.choices,
                                 default=Condition.GOOD)
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["book__title", "copy_code"]
        verbose_name = "book copy"
        verbose_name_plural = "book copies"
        indexes = [
            models.Index(fields=["book", "status"]),
        ]

    @property
    def is_available(self):
        return self.status == self.Status.AVAILABLE

    def __str__(self):
        return f"{self.copy_code} ({self.get_status_display()})"
