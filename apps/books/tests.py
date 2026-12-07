"""Book cover image management tests."""
import shutil
import tempfile
from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.accounts.models import ApprovalStatus, Role, User

from .models import (
    DEFAULT_BOOK_COVER, Book, BookCategory, BookCopy, validate_cover_size,
)


def cover_upload(name="cover.png", fmt="PNG", content_type="image/png",
                 size=(300, 400)):
    buffer = BytesIO()
    Image.new("RGB", size, (120, 40, 40)).save(buffer, format=fmt)
    buffer.seek(0)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=content_type)


class CatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = BookCategory.objects.create(name="Nursing")
        cls.book = Book.objects.create(
            isbn="9781110000001", title="Fundamentals of Nursing",
            author="Patricia Potter", category=cls.category,
        )
        BookCopy.objects.create(book=cls.book, copy_code="NUR-1")
        BookCopy.objects.create(book=cls.book, copy_code="NUR-2")
        BookCopy.objects.create(book=cls.book, copy_code="NUR-3",
                                status=BookCopy.Status.LOST)
        cls.student = User.objects.create_user(
            username="2024-030", email="s30@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2024-030",
            approval_status=ApprovalStatus.APPROVED,
        )

    def test_availability_is_computed_from_copies(self):
        self.assertEqual(self.book.total_copies, 3)
        self.assertEqual(self.book.available_copies, 2)

    def test_annotated_availability_matches_copies(self):
        book = Book.objects.with_availability().get(pk=self.book.pk)
        self.assertEqual(book.available_copies, 2)
        self.assertEqual(book.total_copies, 3)

    def test_catalog_search_filters_by_title(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("books:catalog"), {"q": "Nursing"})
        self.assertContains(response, "Fundamentals of Nursing")

    def test_archived_book_hidden_from_catalog(self):
        self.book.is_archived = True
        self.book.save()
        self.client.force_login(self.student)
        response = self.client.get(reverse("books:catalog"))
        self.assertNotContains(response, "Fundamentals of Nursing")

    def test_isbn_must_be_unique(self):
        from .forms import BookForm
        form = BookForm(data={
            "isbn": "9781110000001", "title": "Duplicate", "author": "X",
            "category": self.category.pk,
        })
        self.assertFalse(form.is_valid())
        self.assertIn("isbn", form.errors)

    def test_student_cannot_reach_book_management(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("books:manage_books")).status_code, 403)


class BookCoverTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp(prefix="librix-media-")
        cls._override = override_settings(MEDIA_ROOT=cls._media)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        cls.category = BookCategory.objects.create(name="Filipiniana")
        cls.librarian = User.objects.create_user(
            username="lib-cover", email="libcover@csap.edu.ph",
            password="LibPass123!", role=Role.LIBRARIAN,
            approval_status=ApprovalStatus.APPROVED,
        )
        cls.student = User.objects.create_user(
            username="2024-777", email="s777@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2024-777",
            approval_status=ApprovalStatus.APPROVED,
        )
        cls.plain_book = Book.objects.create(
            isbn="9781110000777", title="Noli Me Tangere", author="Jose Rizal",
            category=cls.category,
        )
        BookCopy.objects.create(book=cls.plain_book, copy_code="FIL-777")

    def _payload(self, **overrides):
        data = {
            "isbn": "9781110000888",
            "title": "El Filibusterismo",
            "author": "Jose Rizal",
            "category": self.category.pk,
            "publication_year": 1891,
            "shelf_location": "F-01",
        }
        data.update(overrides)
        return data

    # -- upload ----------------------------------------------------------
    def test_add_book_with_cover_saves_file_and_path(self):
        self.client.force_login(self.librarian)
        response = self.client.post(reverse("books:book_create"), {
            **self._payload(), "cover_image": cover_upload(),
        })
        self.assertEqual(response.status_code, 302)
        book = Book.objects.get(isbn="9781110000888")
        self.assertTrue(book.cover_image.name.startswith("book_covers/"))
        self.assertTrue(book.cover_image.name.endswith(".png"))
        self.assertTrue(book.has_cover)
        self.assertTrue(book.cover_url.endswith(book.cover_image.name))
        self.assertTrue((book.cover_image.storage.path(book.cover_image.name)))

    def test_add_book_without_cover_uses_default_placeholder(self):
        self.client.force_login(self.librarian)
        response = self.client.post(reverse("books:book_create"), self._payload())
        self.assertEqual(response.status_code, 302)
        book = Book.objects.get(isbn="9781110000888")
        self.assertFalse(book.cover_image)
        self.assertFalse(book.has_cover)
        self.assertIn(DEFAULT_BOOK_COVER, book.cover_url)

    def test_replace_cover_removes_previous_file(self):
        self.client.force_login(self.librarian)
        self.client.post(reverse("books:book_create"), {
            **self._payload(), "cover_image": cover_upload("first.png"),
        })
        book = Book.objects.get(isbn="9781110000888")
        storage = book.cover_image.storage
        old_name = book.cover_image.name
        self.assertTrue(storage.exists(old_name))

        response = self.client.post(reverse("books:book_edit", args=[book.pk]), {
            **self._payload(), "cover_image": cover_upload("second.png"),
        })
        self.assertEqual(response.status_code, 302)
        book.refresh_from_db()
        self.assertNotEqual(book.cover_image.name, old_name)
        self.assertFalse(storage.exists(old_name))
        self.assertTrue(storage.exists(book.cover_image.name))

    def test_remove_cover_clears_field_and_deletes_file(self):
        self.client.force_login(self.librarian)
        self.client.post(reverse("books:book_create"), {
            **self._payload(), "cover_image": cover_upload(),
        })
        book = Book.objects.get(isbn="9781110000888")
        storage = book.cover_image.storage
        stored_name = book.cover_image.name

        response = self.client.post(
            reverse("books:book_cover_remove", args=[book.pk]), follow=True,
        )
        self.assertEqual(response.status_code, 200)
        book.refresh_from_db()
        self.assertFalse(book.cover_image)
        self.assertFalse(storage.exists(stored_name))
        self.assertContains(response, "Book cover removed")
        self.assertContains(response, DEFAULT_BOOK_COVER)

    def test_remove_without_cover_is_a_no_op(self):
        self.client.force_login(self.librarian)
        response = self.client.post(
            reverse("books:book_cover_remove", args=[self.plain_book.pk]),
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "no cover image to remove")

    # -- validation ------------------------------------------------------
    def test_invalid_file_type_is_rejected(self):
        self.client.force_login(self.librarian)
        bad = SimpleUploadedFile(
            "notes.txt", b"just some text", content_type="text/plain",
        )
        response = self.client.post(reverse("books:book_create"), {
            **self._payload(), "cover_image": bad,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Book.objects.filter(isbn="9781110000888").exists())
        self.assertContains(response, "Unsupported file type")

    def test_unreadable_image_is_rejected(self):
        self.client.force_login(self.librarian)
        fake = SimpleUploadedFile(
            "fake.png", b"not really a png", content_type="image/png",
        )
        response = self.client.post(reverse("books:book_create"), {
            **self._payload(), "cover_image": fake,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Book.objects.filter(isbn="9781110000888").exists())
        self.assertContains(response, "Upload a JPG, JPEG, PNG or WEBP")

    def test_oversized_cover_is_rejected(self):
        big = SimpleUploadedFile(
            "huge.png", b"0" * (5 * 1024 * 1024 + 1), content_type="image/png",
        )
        with self.assertRaises(ValidationError):
            validate_cover_size(big)

        self.client.force_login(self.librarian)
        response = self.client.post(reverse("books:book_create"), {
            **self._payload(), "cover_image": big,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Book.objects.filter(isbn="9781110000888").exists())

    # -- student OPAC and permissions -------------------------------------
    def test_opac_shows_uploaded_cover_and_default_placeholder(self):
        self.client.force_login(self.librarian)
        self.client.post(reverse("books:book_create"), {
            **self._payload(), "cover_image": cover_upload(),
        })
        book = Book.objects.get(isbn="9781110000888")
        self.client.force_login(self.student)
        response = self.client.get(reverse("books:catalog"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, book.cover_image.url)
        self.assertContains(response, DEFAULT_BOOK_COVER)
        self.assertContains(response, "Noli Me Tangere")
        # Detail page uses the same cover rendering.
        detail = self.client.get(reverse("books:book_detail", args=[book.pk]))
        self.assertContains(detail, book.cover_image.url)

    def test_missing_cover_file_falls_back_to_placeholder(self):
        self.plain_book.cover_image.name = "book_covers/does-not-exist.png"
        self.assertFalse(self.plain_book.has_cover)
        self.assertIn(DEFAULT_BOOK_COVER, self.plain_book.cover_url)

    def test_student_cannot_upload_or_remove_covers(self):
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.get(reverse("books:book_create")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("books:book_edit", args=[self.plain_book.pk]),
                             self._payload()).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("books:book_cover_remove",
                                     args=[self.plain_book.pk])).status_code, 403)
        self.assertEqual(Book.objects.filter(isbn="9781110000888").count(), 0)
        self.plain_book.refresh_from_db()
        self.assertFalse(self.plain_book.cover_image)

    def test_student_upload_attempt_does_not_write_a_file(self):
        self.client.force_login(self.student)
        response = self.client.post(reverse("books:book_create"), {
            **self._payload(), "cover_image": cover_upload(),
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Book.objects.filter(isbn="9781110000888").exists())
