"""Repeatable local evaluation with no judge API requests or paid dependencies.

It measures behavior and coverage; it does not simulate LLM rubric scores.
"""
from collections import Counter
import json
import math
from pathlib import Path
import random
import statistics
import time
from unittest.mock import patch
import os

from dataset.generate_dataset import load_seeds,expand_merchants,expand_customers,expand_triggers,SEED
from vera.engine import Engine
from vera.groq_client import GroqSelector
from vera.planner import plan_message
from vera.store import Store

NOW="2026-04-26T10:30:00Z"


def p95(values):
    return sorted(values)[max(0,math.ceil(len(values)*.95)-1)] if values else 0


def main():
    root=Path(__file__).resolve().parents[1]
    cats,ms,cs,ts=load_seeds(root/"dataset"); seed_ids={t["id"] for t in ts}; rng=random.Random(SEED)
    m=expand_merchants(ms,rng); c=expand_customers(cs,m,rng); t=expand_triggers(ts,m,c,rng)
    merchants={x["merchant_id"]:x for x in m}; customers={x["customer_id"]:x for x in c}
    with patch.dict(os.environ,{"VERA_GROQ_ENABLED":"0"}): engine=Engine(Store(),GroqSelector(""))
    warmup=0; durations=[]; rows=[]; suppressions=Counter(); sent_categories=Counter(); duplicates=0; mismatch=0; contract_errors=0
    try:
        for scope,values,key in (("category",cats.values(),"slug"),("merchant",m,"merchant_id"),("customer",c,"customer_id"),("trigger",t,"id")):
            for payload in values:
                status,_=engine.dispatch("POST","/v1/context",{"scope":scope,"context_id":payload[key],"version":1,"payload":payload,"delivered_at":NOW})
                warmup+=status==200
        for trigger in t:
            merchant=merchants[trigger["merchant_id"]]; customer=customers.get(trigger.get("customer_id")); category=cats[merchant["category_slug"]]
            plan=plan_message(category,merchant,trigger,customer)
            begin=time.perf_counter(); status,data=engine.dispatch("POST","/v1/tick",{"now":NOW,"available_triggers":[trigger["id"]]}); elapsed=(time.perf_counter()-begin)*1000; durations.append(elapsed)
            acts=data.get("actions",[])
            if status!=200: contract_errors+=1
            if acts:
                action=acts[0]; sent_categories[merchant["category_slug"]]+=1
                required={"conversation_id","merchant_id","customer_id","send_as","trigger_id","template_name","template_params","body","cta","suppression_key","rationale"}
                if not required.issubset(action) or " ".join(action["template_params"])!=action["body"] or len(acts)!=1 or action["send_as"]!=plan.send_as: contract_errors+=1
                if action["body"] not in plan.drafts: mismatch+=1
                _,again=engine.dispatch("POST","/v1/tick",{"now":NOW,"available_triggers":[trigger["id"]]}); duplicates+=len(again.get("actions",[]))
                reason="sent"
            else:
                reason=plan.rationale if not plan.drafts else "Engine withheld: expiry, suppression or other dispatch constraint."
                suppressions[reason]+=1
            rows.append({"trigger_id":trigger["id"],"trigger_kind":trigger["kind"],"seed":trigger["id"] in seed_ids,"category":merchant["category_slug"],"scope":trigger["scope"],"sent":bool(acts),"reason":reason,"elapsed_ms":round(elapsed,3)})
        sends=sum(r["sent"] for r in rows)
        report={"evaluation_type":"offline deterministic contract and coverage check; NOT official LLM judge score",
                "fixture_time":NOW,"warmup_contexts_accepted":warmup,"trigger_count":len(rows),"seed_triggers":len(seed_ids),
                "seed_sent":sum(r["seed"] and r["sent"] for r in rows),"total_sent":sends,"total_suppressed":len(rows)-sends,
                "suppression_reasons":dict(suppressions),"sent_by_category":dict(sent_categories),
                "contract_errors":contract_errors,"draft_mismatches":mismatch,"repeated_sends_after_retry":duplicates,
                "latency_ms":{"mean":round(statistics.mean(durations),3),"p95":round(p95(durations),3),"max":round(max(durations),3)},
                "groq_calls":engine.groq.calls,"scenarios":rows}
        (root/"reports"/"evaluation_report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
        print(json.dumps({k:v for k,v in report.items() if k!="scenarios"},indent=2,ensure_ascii=False))
        assert warmup==355 and not contract_errors and not mismatch and not duplicates and not engine.groq.calls
    finally: engine.db.close()


if __name__=="__main__":main()
