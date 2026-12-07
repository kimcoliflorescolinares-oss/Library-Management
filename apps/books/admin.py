from django.contrib import admin

from .models import Book, BookCategory, BookCopy


@admin.register(BookCategory)
class BookCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active", "created_at")
    prepopulated_fields = {"slug": ("name",)}


class BookCopyInline(admin.TabularInline):
    model = BookCopy
    extra = 0


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "isbn", "category", "is_archived")
    list_filter = ("category", "is_archived")
    search_fields = ("title", "author", "isbn")
    inlines = [BookCopyInline]


@admin.register(BookCopy)
class BookCopyAdmin(admin.ModelAdmin):
    list_display = ("copy_code", "book", "status", "condition")
    list_filter = ("status", "condition")
    search_fields = ("copy_code", "book__title")
