"""Run with: python web/manage.py test web

The RAG engine is replaced with a canned answer, so these need no API key or index.
"""

import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from chat import services
from chat.models import Conversation, Message
from chat.templatetags.chat_extras import render_answer
from circulars.models import Circular

RESULT = {
    "answer": "The weekly limit for individuals is N500,000 [1].",
    "abstained": False,
    "sources": [
        {"n": 1, "title": "Revised Cash Withdrawal Limits", "source": "cash.pdf", "reference": "BSD/1", "date": "2022-12-21",
         "url": "https://www.cbn.gov.ng/cash.pdf", "pages": [1, 1], "score": 0.03, "ranks": {"dense": 1}, "text": "limit shall be N500,000"},
        {"n": 2, "title": "Another circular", "source": "other.pdf", "reference": "", "date": "", "url": "",
         "pages": [2, 3], "score": 0.02, "ranks": {"sparse": 1}, "text": "unrelated"},
    ],
    "verification": {"cited_sources": [1], "invalid_citations": [], "citation_coverage": 1.0, "supported_rate": 1.0,
                     "sentences": [{"text": "The weekly limit...", "citations": [1], "support": 1.0, "status": "supported", "missing_numbers": []}]},
}


class ChatTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ada", password="a-long-test-password")
        self.client.force_login(self.user)
        self.circular = Circular.objects.create(cbn_id=1, title="Revised Cash Withdrawal Limits", url="https://x", filename="cash.pdf")

    def post(self, **body):
        return self.client.post(reverse("chat:ask"), json.dumps(body), content_type="application/json")

    def test_chat_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("chat:new"))
        self.assertRedirects(response, "/accounts/login/?next=/chat/")

    @patch.object(services, "ask", return_value=RESULT)
    def test_ask_saves_both_messages_and_links_sources(self, ask):
        data = self.post(question="What is the weekly cash limit?").json()
        conversation = Conversation.objects.get(pk=data["conversation_id"])
        self.assertEqual(conversation.title, "What is the weekly cash limit?")
        self.assertEqual([m.role for m in conversation.messages.all()], ["user", "assistant"])
        self.assertIn('data-n="1"', data["html"])
        self.assertIn(self.circular.get_absolute_url(), data["html"])
        self.assertIn("1 other passage retrieved but not cited", data["html"])
        self.assertIn("The statement matches the cited source", data["html"])

    @patch.object(services, "ask", return_value=RESULT)
    def test_follow_up_sends_history(self, ask):
        first = self.post(question="What is the weekly cash limit?").json()
        self.post(question="And for corporates?", conversation_id=first["conversation_id"])
        question, history = ask.call_args.args
        self.assertEqual(question, "And for corporates?")
        self.assertEqual(history, [("What is the weekly cash limit?", RESULT["answer"])])

    @patch.object(services, "ask", side_effect=services.RagUnavailable("The Gemini API key is missing."))
    def test_engine_problem_is_shown_as_a_message(self, ask):
        data = self.post(question="Anything at all?").json()
        self.assertIn("The Gemini API key is missing.", data["html"])
        self.assertTrue(Message.objects.get(role="assistant").is_error)

    @patch.object(services, "ask", return_value=RESULT)
    def test_daily_question_limit(self, ask):
        with self.settings(DAILY_QUESTION_LIMIT=1):
            self.assertEqual(self.post(question="First question?").status_code, 200)
            self.assertEqual(self.post(question="Second question?").status_code, 429)

    def test_bad_questions_are_rejected(self):
        self.assertEqual(self.post(question=" ").status_code, 400)
        self.assertEqual(self.post(question="x" * 1001).status_code, 400)

    def test_users_cannot_see_or_delete_each_others_chats(self):
        other = Conversation.objects.create(user=User.objects.create_user("bola"), title="Private")
        self.assertEqual(self.client.get(other.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.post(reverse("chat:delete", args=[other.pk])).status_code, 404)
        self.assertEqual(self.post(question="Hello there", conversation_id=other.pk).status_code, 404)

    def test_render_answer_escapes_html_and_makes_chips(self):
        html = render_answer("<script>x</script> **Limit** is N5 [1, 2].\n- first [3]\n- second")
        self.assertNotIn("<script>", html)
        self.assertIn("<strong>Limit</strong>", html)
        self.assertEqual(html.count('class="cite"'), 3)
        self.assertIn("<ul><li>first", html)


class PageTests(TestCase):
    def test_public_pages_load(self):
        circular = Circular.objects.create(cbn_id=7, title="Agent banking cash-out limits", ref_no="PSM/1", url="https://x", filename="a.pdf", date="2024-12-17")
        for url in [reverse("pages:home"), reverse("circulars:list"), circular.get_absolute_url(), reverse("login"), reverse("signup")]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertContains(self.client.get(reverse("circulars:list"), {"q": "agent", "year": "2024"}), "Agent banking")
        self.assertNotContains(self.client.get(reverse("circulars:list"), {"q": "zzz"}), "Agent banking")

    def test_signup_logs_in_and_opens_chat(self):
        response = self.client.post(reverse("signup"), {"username": "chidi", "password1": "a-long-test-password", "password2": "a-long-test-password"})
        self.assertRedirects(response, reverse("chat:new"))
