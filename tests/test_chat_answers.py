"""Questions asked mid-chat are answered from the current contexts, not only from the message already sent."""
import json
from pathlib import Path
import random
import unittest

from dataset.generate_dataset import load_seeds
from vera.conversation import classify
from vera.engine import Engine
from vera.groq_client import GroqSelector
from vera.store import Store

NOW = "2026-04-26T10:30:00Z"; CATS, MERCHANTS, CUSTOMERS, TRIGGERS = load_seeds(Path(__file__).resolve().parents[1]/"dataset")


class Chat:
    """One conversation opened by a real tick; `change` edits the merchant after the first message."""
    def __init__(self, test, prefix, change=None):
        self.e = Engine(Store(), GroqSelector("")); test.addCleanup(self.e.db.close); t = next(x for x in TRIGGERS if x["id"].startswith(prefix)); self.turn = 1
        m = next(x for x in MERCHANTS if x["merchant_id"] == t["merchant_id"]); c = next((x for x in CUSTOMERS if x["customer_id"] == t.get("customer_id")), None)
        for scope, key, payload in (("category", m["category_slug"], CATS[m["category_slug"]]), ("merchant", m["merchant_id"], m), ("customer", t.get("customer_id"), c), ("trigger", t["id"], t)):
            if payload: self.e.db.put(scope, key, 1, payload)
        self.a = self.e.tick({"now": NOW, "available_triggers": [t["id"]]})[1]["actions"][0]
        if change: self.e.db.put("merchant", m["merchant_id"], 2, {**m, **change})

    def say(self, message):
        self.turn += 1; a = self.a
        status, r = self.e.reply({"conversation_id": a["conversation_id"], "merchant_id": a["merchant_id"], "customer_id": a["customer_id"], "from_role": "customer" if a["customer_id"] else "merchant", "message": message, "received_at": NOW, "turn_number": self.turn})
        assert status == 200, r
        return r


class AnswerTests(unittest.TestCase):
    def test_why_names_a_likely_cause(self):
        body = Chat(self, "trg_004").say("Why are my calls down?")["body"]
        for part in ("views are down 22%", "fewer people are finding you", "unverified", "no offer is live"): self.assertIn(part, body)

    def test_answers_use_updated_numbers(self):
        chat = Chat(self, "trg_004", {"performance": {"window_days": 30, "views": 1234, "calls": 9, "ctr": 0.02}, "offers": [{"title": "Scaling @ ₹499", "status": "active"}]})
        self.assertIn("1,234", chat.say("How many views do I have?")["body"]); self.assertIn("Scaling @ ₹499", chat.say("Which offers are live?")["body"])

    def test_questions_are_not_mistaken_for_yes(self):
        for msg in ("ok but why?", "Why should I join?", "yes but how much?", "haan lekin kyun?"): self.assertEqual(classify(msg, []), "question", msg)
        for msg in ("yes", "ok do it", "why not, go ahead", "how about yes, go ahead"): self.assertEqual(classify(msg, []), "accept", msg)

    def test_stopping_a_drop_is_not_an_opt_out(self):
        self.assertNotEqual(classify("How do I stop the calls dropping?", []), "stop")
        for msg in ("stop the calls", "Stop calling me", "stop these messages", "How is this useful, stop messaging me"): self.assertEqual(classify(msg, []), "stop", msg)

    def test_health_questions_go_to_a_professional(self):
        chat = Chat(self, "trg_019"); body = chat.say("Can I take this with my BP tablet?")["body"]
        self.assertIn("pharmacist", body); self.assertNotIn("YES", body); self.assertIn("112", chat.say("I have chest pain")["body"])

    def test_changed_dose_stops_the_old_refill(self):
        for msg in ("Dose has changed to 500mg", "Yes, but the doctor changed my medicine", "dawai badal gayi hai"):
            body = Chat(self, "trg_019").say(msg)["body"]; self.assertIn("prescription", body, msg); self.assertNotIn("YES", body, msg)
        self.assertNotIn("new prescription", Chat(self, "trg_019").say("Yes, same dose, nothing changed")["body"])

    def test_stock_is_not_guessed(self): self.assertIn("can't see live stock", Chat(self, "trg_019").say("Do you have my medicine in stock?")["body"])

    def test_booking_with_a_health_concern_is_still_noted(self):
        body = Chat(self, "trg_003").say("I have tooth pain, can I come tomorrow?")["body"]; self.assertIn("check availability", body); self.assertIn("health concern", body)

    def test_asking_for_the_plan_delivers_it(self): self.assertIn("Day 1", Chat(self, "trg_004").say("What is the plan?")["body"])

    def test_no_promises_about_posting_cost_or_results(self):
        self.assertIn("nothing goes out without your OK", Chat(self, "trg_010").say("Will you post it yourself?")["body"]); self.assertIn("don't have magicpin's charges", Chat(self, "trg_010").say("Is it free?")["body"])
        self.assertIn("can't promise", Chat(self, "trg_013").say("How will this help me?")["body"]); self.assertIn("won't guess", Chat(self, "trg_010").say("who will win the match?")["body"])

    def test_the_yes_prompt_is_not_repeated(self):
        chat = Chat(self, "trg_004"); self.assertIn("Say YES", chat.say("Why are my calls down?")["body"]); self.assertNotIn("Say YES", chat.say("How many views do I have?")["body"])

    def test_shorten_before_seeing_the_draft(self): self.assertIn("Shorter version", Chat(self, "trg_013").say("Make it shorter")["body"])

    def test_malformed_updates_never_break_a_reply(self):
        r = random.Random(7); junk = [None, "x", 5, True, [], {}, [None], {"a": None}, -1.5]; asks = ["Why are my calls down?", "How many views?", "which offers are live", "what do my reviews say", "how many customers have I lost", "when does my plan expire", "why?"]
        for _ in range(150):
            change = {k: r.choice(junk) for k in r.sample(["performance", "offers", "review_themes", "customer_aggregate", "subscription", "identity", "signals"], 3)}
            with self.subTest(change=json.dumps(change)): self.assertIn(Chat(self, "trg_004", change).say(r.choice(asks))["action"], {"send", "end"})


if __name__ == "__main__": unittest.main()
