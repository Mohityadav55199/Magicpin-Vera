"""Score one optimization round: chosen seed triggers plus held-out unseen cases.

Same supplied scorer and rubric as the full evaluation, but a subset; never report it as a final score.
"""
import argparse
import json
import os
from pathlib import Path
import judge_simulator as judge
from scripts.judge_provider import BudgetedProvider
from vera.config import load_env
from vera.planner import plan_message

ROOT=Path(__file__).resolve().parents[1]
DIMS=("specificity","category_fit","merchant_fit","decision_quality","engagement_compulsion")


def main():
    load_env()
    ap=argparse.ArgumentParser()
    ap.add_argument("ids",nargs="*",help="trigger id prefixes, e.g. trg_010 or unseen_01")
    ap.add_argument("--out",default="round")
    ap.add_argument("--dry",action="store_true",help="Print messages without scoring.")
    args=ap.parse_args()
    data=judge.DatasetLoader(ROOT/"dataset"); data.load()
    unseen=json.loads((ROOT/"tests"/"fixtures"/"unseen_cases.json").read_text(encoding="utf-8"))
    for name in ("merchants","customers","triggers"): getattr(data,name).update(unseen[name])
    for slug,items in unseen["digest"].items(): data.categories[slug]["digest"]=items+data.categories[slug]["digest"]
    provider=None if args.dry else BudgetedProvider(os.environ["GROQ_API_KEY"],os.getenv("GROQ_JUDGE_MODEL","openai/gpt-oss-120b"),30)
    scorer=judge.LLMScorer(provider,data); rows=[]
    for tid,t in data.triggers.items():
        if args.ids and not any(tid.startswith(x) for x in args.ids): continue
        m=data.merchants[t["merchant_id"]]; c=data.customers.get(t.get("customer_id")); cat=data.categories[m["category_slug"]]
        action=plan_message(cat,m,t,c).output()
        print(f"\n{tid}\n  {action['body'] or '[SUPPRESSED] '+action['rationale']}",flush=True)
        if args.dry or not action["body"]: continue
        s=scorer.score(action,cat,m,t,c)
        if provider.failures or "fallback" in s.specificity_reason.lower(): raise SystemExit("Judge failure; round stopped, no fallback score recorded.")
        rows.append({"trigger_id":tid,"total":s.total,"body":action["body"],**{d:getattr(s,d) for d in DIMS},
                     "reasons":[s.specificity_reason,s.category_fit_reason,s.merchant_fit_reason,s.decision_quality_reason,s.engagement_reason],"hint":s.hint})
        print(f"  {s.total}/50  "+" ".join(f"{d[:8]}={getattr(s,d)}" for d in DIMS)); print("   - "+"\n   - ".join([*rows[-1]["reasons"],"hint: "+s.hint]),flush=True)
    if rows:
        n=len(rows); summary={"scored":n,"percent":round(sum(r["total"] for r in rows)*2/n,1),"dimensions":{d:round(sum(r[d] for r in rows)/n,2) for d in DIMS},"new_requests":provider.calls,"cached":provider.cached}
        (ROOT/"reports"/f"{args.out}.json").write_text(json.dumps({"note":"subset round, not a final score","summary":summary,"records":rows},indent=2,ensure_ascii=False),encoding="utf-8")
        print("\nROUND",json.dumps(summary))


if __name__=="__main__": main()
