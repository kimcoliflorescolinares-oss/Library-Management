from django.urls import path

from . import views

app_name = "circulation"

urlpatterns = [
    # Student
    path("request/<int:book_pk>/", views.request_book, name="request_book"),
    path("reserve/<int:book_pk>/", views.reserve_book, name="reserve_book"),
    path("my-borrowings/", views.my_borrowings, name="my_borrowings"),
    path("my-reservations/", views.my_reservations, name="my_reservations"),
    path("my-reservations/<int:pk>/cancel/", views.cancel_my_reservation,
         name="cancel_my_reservation"),
    # Staff
    path("requests/", views.request_list, name="request_list"),
    path("requests/<int:pk>/approve/", views.approve, name="approve"),
    path("requests/<int:pk>/reject/", views.reject, name="reject"),
    path("loans/", views.active_loans, name="active_loans"),
    path("loans/<int:pk>/return/", views.return_loan, name="return_loan"),
    path("loans/<int:pk>/", views.transaction_detail, name="transaction_detail"),
    path("overdue/", views.overdue, name="overdue"),
    path("reservations/", views.reservation_list, name="reservation_list"),
    path("reservations/<int:pk>/<str:action>/", views.reservation_action,
         name="reservation_action"),
]
