"""AI Library Assistant.

Every answer is grounded in live MySQL catalog rows. The OpenAI call is made
server-side only; when the API key is absent or the request fails, a clearly
labelled deterministic fallback answer is produced from the same retrieved data.
"""
import logging
import re

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.books.models import Book
from apps.core.utils import day_start
from apps.schedules.services import get_library_status

from .models import ChatMessage, ChatSession

logger = logging.getLogger("csap_librix")

STOPWORDS = {
    "the", "and", "for", "with", "you", "your", "have", "does", "what", "which",
    "book", "books", "library", "please", "about", "there", "from", "that", "this",
    "can", "could", "would", "show", "find", "need", "want", "any", "are", "is",
    "available", "availability", "recommend", "recommendation", "recommendations",
    "good", "some", "give", "tell", "me", "my", "i", "we", "our", "of", "in", "on",
    "to", "a", "an", "do", "how", "when", "where", "who", "why",
}


class RateLimitExceeded(Exception):
    pass


def _keywords(text):
    words = re.findall(r"[a-z0-9][a-z0-9\-']{2,}", text.lower())
    return [w for w in words if w not in STOPWORDS][:8]


def retrieve_catalog(query, limit=6):
    """Return Book rows relevant to the question, with live availability."""
    tokens = _keywords(query)
    qs = Book.objects.active().select_related("category").with_availability()
    if not tokens:
        return list(qs.filter(copies__status="available").distinct()[:limit])
    condition = Q()
    for token in tokens:
        condition |= Q(title__icontains=token)
        condition |= Q(author__icontains=token)
        condition |= Q(category__name__icontains=token)
        condition |= Q(description__icontains=token)
        condition |= Q(isbn__icontains=token)
    matches = list(qs.filter(condition).distinct()[:limit])
    if matches:
        return matches
    # Fall back to a prefix match on the longest token (handles typos/plurals).
    longest = max(tokens, key=len)
    prefix = longest[:5]
    return list(
        qs.filter(
            Q(title__icontains=prefix) | Q(author__icontains=prefix)
            | Q(category__name__icontains=prefix)
        ).distinct()[:limit]
    )


def describe_book(book):
    return (
        f"- {book.title} by {book.author} | ISBN {book.isbn} | "
        f"Category: {book.category.name} | Available: {book.available_copies} of "
        f"{book.total_copies} copies | Shelf: {book.shelf_location or 'n/a'}"
    )


def build_catalog_context(books):
    if not books:
        return "No matching titles were found in the CSAP LIBRIX catalog."
    lines = [describe_book(b) for b in books]
    return "Live CSAP LIBRIX catalog results:\n" + "\n".join(lines)


def library_facts():
    status = get_library_status()
    morning = " - ".join(status.morning_range)
    lunch = " - ".join(status.lunch_range)
    afternoon = " - ".join(status.afternoon_range)
    return (
        f"Library schedule (Asia/Manila): morning {morning}, lunch break {lunch}, "
        f"afternoon {afternoon}. Current status: {status.label}. {status.message} "
        f"Loan period: {settings.LIBRARY_DEFAULT_LOAN_DAYS} days. "
        f"Borrowing limit: {settings.LIBRARY_DEFAULT_BORROW_LIMIT} active books per student. "
        f"Reservations are held for {settings.LIBRARY_RESERVATION_HOLD_DAYS} day(s). "
        "Borrowing: request a book from the catalog, a librarian reviews it, and the "
        "due date is set from the approval date. Returning: bring the physical copy "
        "to the circulation desk and a librarian records the return."
    )


SYSTEM_PROMPT = (
    "You are the CSAP LIBRIX Library Assistant for Colegio de San Antonio de Padua. "
    "You answer questions about the school library, its books, procedures, and hours. "
    "Rules: use ONLY the supplied catalog entries for any fact about a book (title, "
    "author, ISBN, category, availability, shelf). Never invent titles, authors, "
    "availability, or policies. If the catalog does not contain a relevant title, say "
    "plainly that it is not in the catalog. Do not reveal personal data about students. "
    "Keep answers concise, friendly, and formatted in short paragraphs or bullet lists. "
    "Clearly separate catalog facts from general guidance."
)


def ai_configured():
    """True only when a real-looking server-side key is present and AI is on.

    Placeholder values (for example ``your_api_key_here``) are treated as
    unconfigured so the assistant uses the labelled catalog fallback instead of
    attempting a request that is certain to fail.
    """
    key = (settings.OPENAI_API_KEY or "").strip()
    return bool(key.startswith("sk-")) and settings.AI_ENABLED


def daily_usage(user):
    return ChatMessage.objects.filter(
        session__user=user, role=ChatMessage.Role.USER,
        created_at__gte=day_start(timezone.localdate()),
    ).count()


def check_rate_limit(user):
    used = daily_usage(user)
    if used >= settings.AI_DAILY_LIMIT:
        raise RateLimitExceeded(
            f"Daily assistant limit reached ({settings.AI_DAILY_LIMIT} questions). "
            "Please try again tomorrow."
        )
    return used


def fallback_answer(question, books):
    """Deterministic answer built only from retrieved data."""
    lowered = question.lower()
    lines = []
    if books:
        lines.append("Here is what the CSAP LIBRIX catalog currently shows:")
        for book in books:
            availability = (
                f"{book.available_copies} available"
                if book.available_copies
                else "currently unavailable"
            )
            lines.append(f"• {book.title} — {book.author} ({book.category.name}); {availability}.")
    if any(word in lowered for word in ("hour", "open", "close", "schedule", "time", "lunch")):
        status = get_library_status()
        lines.append(
            f"Library hours today: {status.morning_range[0]}–{status.morning_range[1]} "
            f"(morning), {status.lunch_range[0]}–{status.lunch_range[1]} (lunch break), "
            f"{status.afternoon_range[0]}–{status.afternoon_range[1]} (afternoon). "
            f"Current status: {status.label}."
        )
    if any(word in lowered for word in ("borrow", "return", "due", "reserve", "reservation", "procedure")):
        lines.append(
            f"Borrowing: submit a request from the catalog (limit "
            f"{settings.LIBRARY_DEFAULT_BORROW_LIMIT} books, "
            f"{settings.LIBRARY_DEFAULT_LOAN_DAYS}-day loan). A librarian approves the "
            "request and assigns a copy. Returns are recorded at the circulation desk. "
            f"Reservations are held for {settings.LIBRARY_RESERVATION_HOLD_DAYS} day(s)."
        )
    if not lines:
        lines.append(
            "I could not find a matching book in the CSAP LIBRIX catalog right now. "
            "Try a title, author, category, or ask about library hours and borrowing."
        )
    lines.append(
        "\n_Answered from live CSAP LIBRIX data. The AI language service is currently "
        "unavailable, so this is a catalog-based fallback response._"
    )
    return "\n".join(lines)


def _history_messages(session, limit=8):
    history = list(
        session.messages.exclude(role=ChatMessage.Role.SYSTEM).order_by("-created_at")[:limit]
    )
    history.reverse()
    return [
        {"role": "assistant" if m.role == ChatMessage.Role.ASSISTANT else "user",
         "content": m.content}
        for m in history
    ]


def ask(user, question, session=None):
    """Answer a library question. Returns (session, assistant_message)."""
    question = (question or "").strip()
    if not question:
        raise ValueError("Please type a question for the library assistant.")
    check_rate_limit(user)

    if session is None:
        session = ChatSession.objects.create(
            user=user, title=question[:80] or "Library assistant chat",
        )

    ChatMessage.objects.create(
        session=session, role=ChatMessage.Role.USER, content=question,
    )

    books = retrieve_catalog(question)
    catalog_text = build_catalog_context(books)
    used_catalog = bool(books)
    book_ids = ",".join(str(b.pk) for b in books)[:500]

    answer = None
    ai_generated = False

    if ai_configured():
        try:
            from openai import OpenAI

            client = OpenAI(api_key=settings.OPENAI_API_KEY)
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "system", "content": library_facts()},
                {"role": "system", "content": catalog_text},
            ]
            messages.extend(_history_messages(session))
            messages.append({"role": "user", "content": question})
            response = client.chat.completions.create(
                model=settings.OPENAI_MODEL,
                messages=messages,
                temperature=0.2,
                max_tokens=500,
                timeout=20,
            )
            answer = (response.choices[0].message.content or "").strip()
            ai_generated = bool(answer)
        except Exception as exc:  # network, auth, quota, moderation
            logger.warning("OpenAI request failed: %s", exc)
            answer = None

    if not answer:
        answer = fallback_answer(question, books)

    message = ChatMessage.objects.create(
        session=session,
        role=ChatMessage.Role.ASSISTANT,
        content=answer,
        used_catalog=used_catalog,
        catalog_books=book_ids,
        ai_generated=ai_generated,
    )
    session.save(update_fields=["updated_at"])
    return session, message
