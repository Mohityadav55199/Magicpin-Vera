"""Composition quality: grounding, provenance, sparse payloads, malformed contexts and unseen trigger kinds."""
import copy
import json
from pathlib import Path
import random
import re
import unittest

from dataset.generate_dataset import SEED, expand_customers, expand_merchants, expand_triggers, load_seeds
from vera.planner import plan_message

ROOT = Path(__file__).resolve().parents[1]
DIGITS = re.compile(r"\d+")


class MessageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cats, ms, cs, ts = load_seeds(ROOT/"dataset"); r = random.Random(SEED); m = expand_merchants(ms, r); c = expand_customers(cs, m, r); cls.ts = expand_triggers(ts, m, c, r)
        cls.ms = {x["merchant_id"]: x for x in m}; cls.cs = {x["customer_id"]: x for x in c}
        cls.unseen = json.loads((ROOT/"tests"/"fixtures"/"unseen_cases.json").read_text(encoding="utf-8"))

    def cases(self):
        for t in self.ts:
            m = self.ms[t["merchant_id"]]; yield self.cats[m["category_slug"]], m, t, self.cs.get(t.get("customer_id"))
        for t in self.unseen["triggers"].values():
            m = self.unseen["merchants"][t["merchant_id"]]; cat = copy.deepcopy(self.cats[m["category_slug"]]); cat["digest"] = self.unseen["digest"].get(m["category_slug"], []) + cat["digest"]
            yield cat, m, t, self.unseen["customers"].get(t.get("customer_id"))

    def test_clean_text_and_business_identity(self):
        for cat, m, t, c in self.cases():
            p = plan_message(cat, m, t, c)
            if not p.drafts: continue
            with self.subTest(t=t["id"]):
                body = p.drafts[0]; self.assertNotRegex(body, r"None|\{|\}|\[|  |\.\.|placeholder|\w_\w"); self.assertLess(len(body), 900); self.assertTrue(p.next_step)
                self.assertIn(m["identity"]["owner_first_name"] if t["scope"] == "merchant" else m["identity"]["name"], body)

    def test_changed_numbers_flow_through(self):
        """Messages follow the context, not remembered dataset values."""
        t = copy.deepcopy(next(x for x in self.ts if x["id"].startswith("trg_004"))); m = copy.deepcopy(self.ms[t["merchant_id"]]); t["payload"].update(delta_pct=-0.17, vs_baseline=41); m["identity"].update(name="New Name Dental", locality="Powai", verified=True); m["performance"]["delta_7d"] = {"views_pct": 0.09, "calls_pct": -0.17}
        body = plan_message(self.cats["dentists"], m, t).drafts[0]
        for want in ("17%", "41", "New Name Dental", "Powai", "Views are up"): self.assertIn(want, body)
        for old in ("50%", "Andheri", "unverified", "22%"): self.assertNotIn(old, body)

    def test_weekend_and_weeknight_matches_get_opposite_advice(self):
        t = next(x for x in self.ts if x["kind"] == "ipl_match_today"); m = self.ms[t["merchant_id"]]; cat = self.cats["restaurants"]
        weekend = plan_message(cat, m, t).drafts[0]; week = plan_message(cat, m, {**t, "payload": {**t["payload"], "is_weeknight": True}}).drafts[0]
        self.assertIn("skip the dine-in promo", weekend); self.assertNotIn("skip the dine-in promo", week)

    def test_missing_competitor_name_is_not_invented(self):
        t = next(x for x in self.ts if x["kind"] == "competitor_opened"); m = self.ms[t["merchant_id"]]
        self.assertNotIn("Smile Studio", plan_message(self.cats[m["category_slug"]], m, {**t, "payload": {"placeholder": True}}).drafts[0])

    def test_senior_offer_only_for_seniors(self):
        t = next(x for x in self.ts if x["kind"] == "chronic_refill_due" and not x["payload"].get("placeholder")); m = self.ms[t["merchant_id"]]; c = copy.deepcopy(self.cs[t["customer_id"]]); cat = self.cats["pharmacies"]
        self.assertIn("Senior Citizen", plan_message(cat, m, t, c).drafts[0]); c["identity"]["senior_citizen"] = False; self.assertNotIn("Senior Citizen", plan_message(cat, m, t, c).drafts[0])

    def test_malformed_contexts_never_raise(self):
        rng = random.Random(7)
        def mutate(o):
            o = copy.deepcopy(o)
            for _ in range(3):
                n = o
                while isinstance(n, dict) and n:
                    k = rng.choice(list(n))
                    if isinstance(n[k], dict) and n[k] and rng.random() < .7: n = n[k]; continue
                    n[k] = rng.choice([None, "", 0, [], {}, "x", -1]); break
            return o
        for cat, m, t, c in self.cases():
            for _ in range(12): plan_message(mutate(cat), mutate(m), {**mutate(t), "scope": t["scope"], "kind": t["kind"]}, mutate(c) if c else None)


if __name__ == "__main__": unittest.main()
