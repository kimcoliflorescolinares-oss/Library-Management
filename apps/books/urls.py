from django.urls import path

from . import views

app_name = "books"

urlpatterns = [
    path("", views.catalog, name="catalog"),
    path("<int:pk>/", views.book_detail, name="book_detail"),
    path("manage/", views.manage_books, name="manage_books"),
    path("manage/new/", views.book_create, name="book_create"),
    path("manage/<int:pk>/edit/", views.book_edit, name="book_edit"),
    path("manage/<int:pk>/archive/", views.book_archive, name="book_archive"),
    path("manage/<int:pk>/cover/remove/", views.book_cover_remove,
         name="book_cover_remove"),
    path("manage/copies/<int:pk>/edit/", views.copy_edit, name="copy_edit"),
    path("categories/", views.category_list, name="category_list"),
    path("categories/<int:pk>/toggle/", views.category_toggle, name="category_toggle"),
]
