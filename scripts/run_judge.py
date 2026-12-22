"""Groq-only runner around the provided simulator, keeping its scorer unchanged."""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import judge_simulator as judge
from vera.config import load_env
from scripts.judge_provider import BudgetedProvider
from vera.groq_transport import preflight,GroqAPIError


def main():
    load_env()
    parser=argparse.ArgumentParser()
    parser.add_argument("--scenario",default="phase2_short",choices=["warmup","phase2_short","auto_reply_hell","intent_transition","hostile","all","full_evaluation"])
    parser.add_argument("--fixture-clock",action="store_true",help="Use April 26 2026 for historical challenge fixtures (local replay only).")
    parser.add_argument("--include-customers",action="store_true",help="Push customer seeds omitted by the supplied simulator's warmup.")
    parser.add_argument("--max-requests",type=int,default=30,choices=range(1,41),metavar="1..40")
    parser.add_argument("--target-percent",type=float,default=85.0)
    parser.add_argument("--report",default=str(Path(__file__).resolve().parents[1]/"reports"/"judge_scores.json"))
    parser.add_argument("--no-cache",action="store_true",help="Rescore every message instead of reusing scores for byte-identical judge prompts.")
    args=parser.parse_args()
    key=os.getenv("GROQ_API_KEY")
    if not key: parser.error("Set GROQ_API_KEY privately in the project .env or shell environment. Use a Groq free-plan account.")
    model=os.getenv("GROQ_JUDGE_MODEL","openai/gpt-oss-120b")
    try: preflight(key,model)
    except (GroqAPIError,TimeoutError,ValueError) as exc:
        print(f"[ERROR] Preflight failed: {exc}")
        print("Scoring was not started. No heuristic score will be presented as an evaluation.")
        raise SystemExit(1)

    class AbortEvaluation(Exception): pass

    class FixtureClient(judge.BotClient):
        def tick(self,triggers):
            if not args.fixture_clock: return super().tick(triggers)
            return self._request("POST","/v1/tick",15,{"now":"2026-04-26T10:30:00Z","available_triggers":triggers})

    class LocalJudge(judge.JudgeSimulator):
        records=[]
        def _warmup(self):
            ok=super()._warmup()
            if ok and args.include_customers:
                for cid,c in self.dataset.customers.items(): self.client.push_context("customer",cid,1,c)
            return ok
        def _full(self):
            # The supplied loop offers each trigger once, but the bot sends one message per recipient per tick.
            # Offer held-back triggers again so that every seed trigger is judged, not only the first per merchant.
            ok=super()._full()
            while ok:
                left=[t for t in self.dataset.triggers if t not in {r["trigger_id"] for r in self.records}]
                actions=(self.client.tick(left)[0] or {}).get("actions",[]) if left else []
                if not actions: break
                for action in actions: self._score_and_display(action,verbose=False)
            print(f"Seed triggers judged: {len(self.records)}/{len(self.dataset.triggers)}")
            return ok
        def _score_and_display(self,action,verbose=True):
            count=len(self.all_scores)
            super()._score_and_display(action,verbose)
            if len(self.all_scores)>count:
                score=self.all_scores[-1]
                self.records.append({"trigger_id":action.get("trigger_id"),"merchant_id":action.get("merchant_id"),"customer_id":action.get("customer_id"),"body":action.get("body"),"total":score.total,"percent":score.total*2,**asdict(score)})
                if self.llm.failures or "fallback" in score.specificity_reason.lower() or "fallback" in score.hint.lower():
                    raise AbortEvaluation("Judge API failed or returned an invalid scoring response. Aborting to avoid misleading fallback scores.")

    judge.BOT_URL=os.getenv("BOT_URL","http://localhost:8080")
    provider=BudgetedProvider(key,model,args.max_requests,use_cache=not args.no_cache)
    sim=LocalJudge(provider); sim.client=FixtureClient(judge.BOT_URL)
    if args.fixture_clock: print("LOCAL HISTORICAL REPLAY ONLY — scorer is unchanged; clock set to April 26 2026.")
    try: ok=sim.run(args.scenario)
    except AbortEvaluation as exc: print(f"[ERROR] {exc}"); ok=False
    fallbacks=sum("fallback" in str(getattr(x,"specificity_reason","")).lower() or "fallback" in str(getattr(x,"hint","")).lower() for x in sim.all_scores)
    print(f"Groq judge requests: {provider.calls}/{args.max_requests}; failed requests: {provider.failures}; heuristic fallback scores: {fallbacks}; scored messages: {len(sim.all_scores)}; cached scores reused: {provider.cached}")
    if provider.failures or fallbacks: print("WARNING: Scores contain or may contain heuristic fallbacks; do not report them as verified LLM scores.")
    if args.scenario in ("phase2_short","full_evaluation") and not sim.all_scores: print("WARNING: No scored messages; check the fixture clock and reset stale bot state."); ok=False
    if sim.all_scores:
        dims=("specificity","category_fit","merchant_fit","decision_quality","engagement_compulsion")
        n=len(sim.all_scores)
        average={d:sum(getattr(s,d) for s in sim.all_scores)/n for d in dims}
        displayed=max(0,sum(int(v) for v in average.values())-sum(s.penalties for s in sim.all_scores))*2
        valid=bool(ok and provider.failures==0 and fallbacks==0)
        report={"evaluation":"provided local simulator using Groq; not official portal score","scenario":args.scenario,
                "judge_model":provider.model,"fixture_clock":args.fixture_clock,"customer_contexts_included":args.include_customers,
                "context_trigger_count":len(sim.dataset.triggers),"scored_count":n,"groq_calls":provider.calls,"failed_calls":provider.failures,
                "fallback_count":fallbacks,"cached_scores":provider.cached,"valid_scored_run":valid,"average_dimensions":average,
                "mean_message_percent":round(sum(s.total for s in sim.all_scores)*2/n,2),"simulator_displayed_percent":displayed,
                "target_percent":args.target_percent,"target_met":valid and displayed>=args.target_percent,
                "records":sorted(sim.records,key=lambda x:x["total"])}
        out=Path(args.report); out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
        print(f"Report: {out}")
        print(f"Local simulator target {args.target_percent:g}%: {'MET' if report['target_met'] else 'NOT VERIFIED / BELOW TARGET'}")
        if valid:
            print("Lowest scoring triggers:")
            for row in report["records"][:5]: print(f"  {row['trigger_id']}: {row['total']}/50 — {row.get('hint','')}")
    raise SystemExit(0 if ok and provider.failures==0 and not fallbacks else 1)


if __name__=="__main__": main()
