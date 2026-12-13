import unittest
from datetime import date
from unittest.mock import patch

from app import ChatRequest, calculate_quote, chat
from quotes import QuoteRequest
from rag import OllamaUnavailable


class EarlyDecember(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 1)


class OrderQueryTests(unittest.TestCase):
    def test_pastry_price_and_deadline_use_tools_without_general_retrieval(self):
        request = ChatRequest(question="want pastries on 6th dec, how much and when should i order?")
        with patch("app.date", EarlyDecember), patch("app.generate_answer") as model:
            reply = chat(request)

        model.assert_not_called()
        self.assertIn("Select your items and quantities", reply.answer)
        self.assertIn("Saturday, December 5, 2026", reply.answer)
        self.assertIn("Friday, December 4, 2026", reply.answer)
        self.assertEqual([source.section for source in reply.sources], ["Order deadlines"])
        self.assertIn("chocolate-croissant", reply.quote.related)
        self.assertEqual(
            {item.id for item in reply.quote.items},
            {"butter-croissant", "chocolate-croissant", "cardamom-bun", "raspberry-scone",
             "almond-croissant", "blueberry-muffin"},
        )
        quote = calculate_quote(QuoteRequest(quantities={"chocolate-croissant": 10}))
        self.assertIn("Total: $47.50", quote.answer)

    def test_custom_wedding_order_answers_price_and_pickup(self):
        request = ChatRequest(question=(
            "i want a cake, wedding theme customised on 5th dec, along with cookies "
            "and pastries for 17 people, how much is total cost and when can the get the product"
        ))
        with patch("app.date", EarlyDecember):
            reply = chat(request)

        self.assertIn("changes to cake design", reply.answer)
        self.assertIn("how many of each cookie and pastry", reply.answer)
        self.assertIn("Saturday, December 5, 2026", reply.answer)
        self.assertIn("confirms availability", reply.answer)
        self.assertIn("custom-cake", reply.quote.suggested)
        self.assertIn("tahini-cookie", reply.quote.related)
        self.assertEqual(
            {source.section for source in reply.sources},
            {"Custom cake design, ingredients & pricing", "Opening hours & location"},
        )

    def test_deadline_customization_and_candles_are_all_answered(self):
        request = ChatRequest(question=(
            "i have an event on 5th jan when should i order and i want cake customisted "
            "how charges will differ and candle would be needed too"
        ))
        with patch("app.date", EarlyDecember):
            reply = chat(request)

        self.assertIn("January 2, 2027", reply.answer)
        self.assertIn("final price before you order", reply.answer)
        self.assertIn("birthday candles", reply.answer)

    def test_confirmed_quantities_produce_an_itemized_total(self):
        reply = calculate_quote(QuoteRequest(quantities={"butter-croissant": 3, "tahini-cookie": 2, "cake-8": 1}))
        self.assertIn("3 × Butter croissant at $4.25 · $12.75", reply.answer)
        self.assertIn("Total: $81.75", reply.answer)
        self.assertEqual(len(reply.sources), 3)

    def test_custom_cake_keeps_standard_items_as_a_subtotal(self):
        reply = calculate_quote(QuoteRequest(quantities={"custom-cake": 1, "pastry-box": 2}))
        self.assertIn("Standard items subtotal: $50.00", reply.answer)
        self.assertIn("final quote", reply.answer)
        self.assertNotIn("Total:", reply.answer)

    def test_price_follow_up_suggests_the_previous_item(self):
        with patch("app.generate_answer", side_effect=OllamaUnavailable):
            reply = chat(ChatRequest(question="How much?", previous_question="Tell me about butter croissants."))
        self.assertEqual(reply.quote.suggested, ["butter-croissant"])
        self.assertEqual([item.id for item in reply.quote.items], ["butter-croissant"])
    def test_deadline_survives_a_failed_faq_in_the_same_message(self):
        request = ChatRequest(
            question=(
                "When should I order a cake for December 24, "
                "and do you sell gift cards?"
            )
        )

        with (
            patch("app.date", EarlyDecember),
            patch("app.generate_answer", side_effect=OllamaUnavailable) as model,
        ):
            reply = chat(request)

        model.assert_called_once()
        self.assertIn("December 21, 2026", reply.answer)
        self.assertIn("gift cards", reply.answer.lower())
        self.assertIn("temporarily unavailable", reply.answer.lower())
        self.assertEqual(
            [source.section for source in reply.sources],
            ["Order deadlines"],
        )
    def test_pastry_price_queries_only_send_pastry_evidence(self):
        cases = (
            ("What are your pastry prices?", ""),
            ("How much is a butter croissant?", ""),
            ("How much?", "Tell me about butter croissants."),
        )

        for question, previous_question in cases:
            with self.subTest(question=question):
                request = ChatRequest(
                    question=question,
                    previous_question=previous_question,
                )

                with patch(
                    "app.generate_answer",
                    return_value=("A butter croissant is $4.25.", [1]),
                ) as model:
                    reply = chat(request)

                model.assert_called_once()
                passages = model.call_args.args[1]
                self.assertEqual(
                    [(p.filename, p.heading) for p in passages],
                    [("menu.md", "Pastries")],
                )
                self.assertEqual(
                    [source.section for source in reply.sources],
                    ["Pastries"],
                )