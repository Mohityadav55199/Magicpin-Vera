"""Conversation flow: intents, objections, hostility, slot picks and mid-conversation context changes."""
import json
from pathlib import Path
import unittest

from vera.conversation import classify, reply_to
from vera.engine import Engine
from vera.groq_client import GroqSelector
from vera.store import Store

NOW = "2026-04-26T10:30:00Z"


def state(**kw):
    return {"status": "active", "inbound": [], "outbound": [], "next_step": "Here is the draft post for review.", "language": "en",
            "initial_body": "Hi Dev, calls are down 32% this week. Source: Clinic Journal, Apr 2026. I've drafted a plan — want to see it? Reply YES.", **kw}


class ConversationTests(unittest.TestCase):
    def test_classification(self):
        cases = {"stop": ["STOP", "Please don't message me", "band karo yeh"], "auto_reply": ["Thank you for contacting us! Our team will respond shortly.", "Aapki jaankari ke liye bahut-bahut shukriya, main team tak pahuncha deti hoon", "I am an automated assistant"],
                 "decline": ["No", "not interested", "nahi chahiye"], "accept": ["Yes", "ok let's do it", "haan bhej do", "Yes please, send it tomorrow", "no problem", "Mujhe magicpin judna hai"], "wait": ["busy, later", "let me think"],
                 "hostile": ["You are useless idiots"], "off_topic": ["can you also help me file my GST?"], "objection_price": ["Too expensive for me"], "objection_value": ["It didn't work last time"],
                 "question": ["What is the source?", "kitna time lagega"], "edit": ["make it shorter"], "choice": ["1", "2"], "thanks": ["Thanks a lot"], "other": ["hmm"]}
        for want, messages in cases.items():
            for msg in messages:
                with self.subTest(msg=msg): self.assertEqual(classify(msg, []), want)

    def test_repeated_text_is_auto_reply(self):
        msg = "We are closed on Sunday, visit us Monday"
        self.assertEqual(classify(msg, [msg, msg]), "auto_reply"); self.assertNotEqual(classify(msg, [msg]), "auto_reply")

    def test_accept_moves_to_action_and_does_not_requalify(self):
        s = state(); r = reply_to(s, "Ok lets do it. Whats next?")[0]
        self.assertEqual((r["action"], r["body"]), ("send", s["next_step"])); self.assertNotIn("?", r["body"])

    def test_hostile_then_off_topic(self):
        s = state(); r = reply_to(s, "This is nonsense, you idiots")[0]; self.assertIn("Sorry", r["body"])
        r = reply_to(s, "can you also help me file my GST?")[0]; self.assertEqual(r["action"], "send"); self.assertIn("listing", r["body"])
        self.assertEqual(reply_to(s, "useless bot")[0]["action"], "end")

    def test_question_is_grounded(self):
        self.assertIn("Clinic Journal", reply_to(state(), "What is the source?")[0]["body"])
        self.assertIn("won't guess", reply_to(state(), "Who won the election?")[0]["body"])

    def test_objections_do_not_invent_discounts(self):
        for msg in ("Too expensive", "it didn't work last time"):
            r = reply_to(state(), msg)[0]; self.assertEqual(r["action"], "send"); self.assertNotRegex(r["body"], r"₹|% off")

    def test_slot_choice(self):
        s = state(customer_id="c", next_step="Noted. We'll pass your choice on.", initial_body="Hi Priya. These slots are open: Wed 5 Nov, 6pm or Thu 6 Nov, 5pm. Reply 1 or 2.")
        self.assertIn("Thu 6 Nov, 5pm", reply_to(s, "2")[0]["body"])

    def test_unanswerable_questions_do_not_kill_the_chat(self):
        s = state(); a = reply_to(s, "Who won the election?")[0]; b = reply_to(s, "Who is the mayor?")[0]; c = reply_to(s, "Yes")[0]
        self.assertEqual([a["action"], b["action"], c["action"]], ["send"] * 3); self.assertNotEqual(a["body"], b["body"]); self.assertEqual(c["body"], s["next_step"])

    def test_direct_questions_pick_the_right_fact(self):
        s = state(initial_body="Hi Meera, Smile Studio opened 1.3 km away on 8 Apr. Yours is ₹299. Reply YES.")
        self.assertIn("1.3 km", reply_to(s, "How far is it?")[0]["body"]); self.assertIn("₹299", reply_to(s, "what is the price")[0]["body"])

    def test_named_service_becomes_the_post(self):
        r = reply_to(state(next_step="Here's the outline: “Asked for most: {service}. Message us.”"), "Keratin")[0]; self.assertIn("Asked for most: Keratin", r["body"]); self.assertNotIn("{", r["body"])

    def test_customer_time_request_is_noted_not_promised(self):
        r = reply_to(state(customer_id="c"), "Friday 7pm possible?")[0]; self.assertIn("Friday 7pm", r["body"]); self.assertIn("check availability", r["body"])

    def test_shorten_request(self):
        s = state(next_step="Here's the post: “One. Two is long. Three.”"); reply_to(s, "yes"); self.assertIn("“One. Three.”", reply_to(s, "make it shorter")[0]["body"])

    def test_language_follows_turn(self):
        self.assertTrue(reply_to(state(), "haan bhej do")[0]["body"].startswith("Bilkul")); self.assertFalse(reply_to(state(language="hi-en"), "Yes please send me the draft")[0]["body"].startswith("Bilkul"))

    def test_context_update_changes_the_delivered_draft(self):
        data = json.loads((Path(__file__).parent/"fixtures"/"unseen_cases.json").read_text(encoding="utf-8")); root = Path(__file__).resolve().parents[1]
        cat = json.loads((root/"dataset"/"categories"/"salons.json").read_text(encoding="utf-8")); m = data["merchants"]["u_m3"]; t = data["triggers"]["unseen_03_calls_dip"]
        e = Engine(Store(), GroqSelector("")); self.addCleanup(e.db.close)
        for scope, key, payload in (("category", "salons", cat), ("merchant", "u_m3", m), ("trigger", t["id"], t)): self.assertEqual(e.db.put(scope, key, 1, payload)[0], 200)
        conv = e.tick({"now": NOW, "available_triggers": [t["id"]]})[1]["actions"][0]["conversation_id"]
        e.db.put("merchant", "u_m3", 2, {**m, "offers": [{"id": "x", "title": "Hair Spa @ ₹599", "status": "active"}]})
        r = e.reply({"conversation_id": conv, "merchant_id": "u_m3", "customer_id": None, "from_role": "merchant", "message": "Yes", "received_at": NOW, "turn_number": 2})[1]
        self.assertIn("Hair Spa @ ₹599", r["body"]); self.assertNotIn("Keratin", r["body"])


if __name__ == "__main__": unittest.main()
