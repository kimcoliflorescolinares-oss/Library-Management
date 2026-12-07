from django.urls import path

from . import views

app_name = "ai_assistant"

urlpatterns = [
    path("", views.assistant, name="assistant"),
    path("send/", views.send_message, name="send_message"),
    path("search/", views.search_books, name="search_books"),
    path("clear/", views.clear_chat, name="clear_chat"),
]
