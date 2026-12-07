import os

from django import forms
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from .models import (
    COVER_CONTENT_TYPES, COVER_EXTENSIONS, Book, BookCategory, BookCopy,
    cover_upload_limit,
)


class BookForm(forms.ModelForm):
    cover_image = forms.FileField(
        required=False,
        label="Book cover",
        help_text="JPG, JPEG, PNG or WEBP · maximum 5 MB.",
        widget=forms.FileInput(attrs={
            "class": "cover-file-input",
            "accept": ".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp",
            "data-cover-input": "",
        }),
    )

    class Meta:
        model = Book
        fields = ("isbn", "title", "author", "publisher", "publication_year",
                  "category", "description", "cover_image", "shelf_location")
        widgets = {
            "isbn": forms.TextInput(attrs={"class": "form-control"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "author": forms.TextInput(attrs={"class": "form-control"}),
            "publisher": forms.TextInput(attrs={"class": "form-control"}),
            "publication_year": forms.NumberInput(attrs={"class": "form-control",
                                                         "min": 1400, "max": 2100}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "shelf_location": forms.TextInput(attrs={"class": "form-control",
                                                     "placeholder": "e.g. A-03"}),
        }

    def clean_cover_image(self):
        """Validate the uploaded file on the server, not only in the browser."""
        image = self.cleaned_data.get("cover_image")
        uploaded = self.files.get("cover_image")
        if not image or not uploaded:
            return image

        extension = os.path.splitext(getattr(image, "name", ""))[1].lower()
        if extension.lstrip(".") not in COVER_EXTENSIONS:
            raise forms.ValidationError(
                "Unsupported file type. Upload a JPG, JPEG, PNG or WEBP image."
            )

        content_type = (getattr(uploaded, "content_type", "") or "").lower()
        if content_type and content_type not in COVER_CONTENT_TYPES:
            raise forms.ValidationError(
                "Unsupported file type. Upload a JPG, JPEG, PNG or WEBP image."
            )

        if image.size > cover_upload_limit():
            limit_mb = cover_upload_limit() // (1024 * 1024)
            raise forms.ValidationError(
                f"Book cover must be {limit_mb} MB or smaller."
            )

        try:
            with Image.open(uploaded) as probe:
                probe.verify()
                image_format = (probe.format or "").upper()
        except (UnidentifiedImageError, OSError, ValueError):
            raise forms.ValidationError(
                "That file is not a readable image. Upload a JPG, JPEG, PNG or WEBP file."
            )
        finally:
            try:
                uploaded.seek(0)
            except (AttributeError, ValueError):
                pass

        if image_format not in {"JPEG", "PNG", "WEBP"}:
            raise forms.ValidationError(
                "Unsupported image format. Upload a JPG, JPEG, PNG or WEBP image."
            )
        return image

    def clean_isbn(self):
        isbn = (self.cleaned_data["isbn"] or "").strip()
        qs = Book.objects.filter(isbn__iexact=isbn)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A book with this ISBN already exists.")
        return isbn

    def clean_publication_year(self):
        year = self.cleaned_data.get("publication_year")
        if year and year > timezone.localdate().year + 1:
            raise forms.ValidationError("Publication year cannot be in the future.")
        return year


class BookCategoryForm(forms.ModelForm):
    class Meta:
        model = BookCategory
        fields = ("name", "description", "is_active")
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class BookCopyForm(forms.ModelForm):
    class Meta:
        model = BookCopy
        fields = ("copy_code", "status", "acquisition_date", "condition", "notes")
        widgets = {
            "copy_code": forms.TextInput(attrs={"class": "form-control"}),
            "status": forms.Select(attrs={"class": "form-select"}),
            "acquisition_date": forms.DateInput(attrs={"class": "form-control",
                                                       "type": "date"}),
            "condition": forms.Select(attrs={"class": "form-select"}),
            "notes": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean_copy_code(self):
        code = (self.cleaned_data["copy_code"] or "").strip()
        qs = BookCopy.objects.filter(copy_code__iexact=code)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("That copy code is already in use.")
        return code
