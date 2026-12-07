from django.conf import settings
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import student_required

from .models import ChatMessage, ChatSession
from .services import (RateLimitExceeded, ai_configured, ask, daily_usage,
                       retrieve_catalog)


@student_required
def assistant(request):
    session = ChatSession.objects.filter(user=request.user).first()
    if request.GET.get("new") == "1":
        session = None
    return render(request, "ai_assistant/chat.html", {
        "session": session,
        "messages": session.messages.all() if session else [],
        "ai_configured": ai_configured(),
        "usage": daily_usage(request.user),
        "limit": settings.AI_DAILY_LIMIT,
    })


@student_required
@require_POST
def send_message(request):
    question = (request.POST.get("question") or "").strip()
    if not question:
        messages.error(request, "Please type a question.")
        return redirect("ai_assistant:assistant")
    session = ChatSession.objects.filter(user=request.user).first()
    try:
        session, _message = ask(request.user, question, session=session)
    except RateLimitExceeded as exc:
        messages.error(request, str(exc))
        return redirect("ai_assistant:assistant")
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("ai_assistant:assistant")
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "redirect": "/assistant/"})
    return redirect("ai_assistant:assistant")


@student_required
def search_books(request):
    """JSON catalog lookup used by the assistant page quick search."""
    query = (request.GET.get("q") or "").strip()
    results = retrieve_catalog(query, limit=8) if query else []
    return JsonResponse({
        "ok": True,
        "results": [
            {
                "id": book.pk,
                "title": book.title,
                "author": book.author,
                "category": book.category.name,
                "available": book.available_copies,
                "total": book.total_copies,
            }
            for book in results
        ],
    })


@student_required
def clear_chat(request):
    if request.method == "POST":
        ChatSession.objects.filter(user=request.user).delete()
        messages.success(request, "Conversation cleared.")
    return redirect("ai_assistant:assistant")
