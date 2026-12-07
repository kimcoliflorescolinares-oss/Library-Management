"""AI assistant grounding, fallback and rate-limit tests."""
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import ApprovalStatus, Role, User
from apps.books.models import Book, BookCategory, BookCopy

from .models import ChatMessage, ChatSession
from .services import (RateLimitExceeded, ask, daily_usage, fallback_answer,
                       retrieve_catalog)


@override_settings(OPENAI_API_KEY="", AI_ENABLED=False)
class AssistantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = BookCategory.objects.create(name="Health and Nursing")
        cls.book = Book.objects.create(
            isbn="9780321641627", title="Fundamentals of Nursing",
            author="Patricia A. Potter", category=cls.category,
            description="Core nursing textbook.",
        )
        BookCopy.objects.create(book=cls.book, copy_code="HLT-01")
        cls.student = User.objects.create_user(
            username="2024-040", email="s40@csap.edu.ph", password="StudPass123!",
            role=Role.STUDENT, student_id="2024-040",
            first_name="Rina", last_name="Diaz",
            approval_status=ApprovalStatus.APPROVED,
        )
        cls.librarian = User.objects.create_user(
            username="lib40", email="lib40@csap.edu.ph", password="LibPass123!",
            role=Role.LIBRARIAN,
        )

    def test_catalog_retrieval_finds_matching_book(self):
        results = retrieve_catalog("Do you have fundamentals of nursing?")
        self.assertIn(self.book, results)

    def test_retrieval_returns_empty_for_unrelated_query(self):
        results = retrieve_catalog("quantum chromodynamics primer")
        self.assertNotIn(self.book, results)

    @override_settings(OPENAI_API_KEY="", AI_ENABLED=True)
    def test_fallback_answers_are_grounded_and_labelled(self):
        session, message = ask(self.student, "Is Fundamentals of Nursing available?")
        self.assertFalse(message.ai_generated)
        self.assertTrue(message.used_catalog)
        self.assertIn("Fundamentals of Nursing", message.content)
        self.assertIn("1 available", message.content)
        self.assertIn("fallback", message.content.lower())

    def test_library_hours_question_answered_without_ai(self):
        text = fallback_answer("What are the library hours?", [])
        self.assertIn("Library hours", text)

    @override_settings(AI_DAILY_LIMIT=2)
    def test_daily_limit_enforced(self):
        ask(self.student, "Nursing books?")
        ask(self.student, "Nursing books again?")
        self.assertEqual(daily_usage(self.student), 2)
        with self.assertRaises(RateLimitExceeded):
            ask(self.student, "One more?")

    def test_chat_history_is_persisted(self):
        session, _ = ask(self.student, "Nursing books?")
        self.assertGreaterEqual(
            ChatMessage.objects.filter(session=session).count(), 2)

    def test_student_cannot_open_assistant_when_not_logged_in(self):
        response = self.client.get(reverse("ai_assistant:assistant"))
        self.assertEqual(response.status_code, 302)

    def test_librarian_cannot_use_student_assistant(self):
        self.client.force_login(self.librarian)
        self.assertEqual(self.client.get(reverse("ai_assistant:assistant")).status_code, 403)

    @override_settings(OPENAI_API_KEY="", AI_ENABLED=False)
    def test_api_key_never_rendered_on_page(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("ai_assistant:assistant"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "sk-")
