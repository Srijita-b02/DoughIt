import unittest
from datetime import date
from unittest.mock import patch

from app import ChatRequest, chat
from rag import FALLBACK


class BaselineDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 1)


class PastryBaselineTests(unittest.TestCase):
    def test_price_and_deadline_survive_wording_changes(self):
        questions = [
            "Want pastries on 6th Dec, how much and when should I order?",
            "Want pastries on 6th Dec, when should I order and how much?",
            "Want pastries on 6th Dec how much and when should I order?",
            "I want pastries on December 6. How much will they cost and when should I order?",
        ]

        for question in questions:
            with self.subTest(question=question):
                with (
                    patch("app.date", BaselineDate),
                    patch("app.generate_answer", return_value=(FALLBACK, [])) as model,
                ):
                    reply = chat(ChatRequest(question=question))

                self.assertEqual(
                    model.call_count,
                    0,
                    msg="Price and deadline should use the quote picker and date tool.",
                )
                self.assertIsNotNone(reply.quote)
                self.assertIn("December 5, 2026", reply.answer)
                self.assertIn("December 4, 2026", reply.answer)
                self.assertTrue(reply.quote.items)
                self.assertFalse(
                    reply.quote.suggested,
                    msg="A category alone should not preselect a specific product.",
                )
                self.assertEqual(
                    {source.section for source in reply.sources},
                    {"Order deadlines"},
                )


if __name__ == "__main__":
    unittest.main()