"""Compare deterministic drafts with a free-tier Groq rewrite of the same facts. Development tool only."""
import json, os, re, sys, time
from pathlib import Path
import judge_simulator as judge
from vera.config import load_env
from vera.groq_transport import request_json
from vera.planner import plan_message

ROOT = Path(__file__).resolve().parents[1]
SYSTEM = """Rewrite the draft WhatsApp message so a busy Indian business owner wants to reply. Keep it under 75 words. Use only facts and numbers in the draft; add none. Keep the name, the business name, the source and exact prices. Say why it matters today, give one clear judgement, end with the same single call to action and the same language mix. No hype. Return JSON {"body": "..."}."""


def numbers(s): return set(re.findall(r"\d[\d,.]*\d|\d", s))


def main():
    load_env(); data = judge.DatasetLoader(ROOT/"dataset"); data.load(); out = {}
    for tid, t in data.triggers.items():
        if not any(tid.startswith(x) for x in sys.argv[1:]): continue
        m = data.merchants[t["merchant_id"]]; body = plan_message(data.categories[m["category_slug"]], m, t, data.customers.get(t.get("customer_id"))).output()["body"]
        start = time.perf_counter()
        r = request_json(os.environ["GROQ_API_KEY"], "/chat/completions", {"model": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"), "temperature": 0, "reasoning_effort": "low", "max_completion_tokens": 900, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": body}]}, timeout=30)
        new = json.loads(r["choices"][0]["message"]["content"])["body"]; extra = numbers(new) - numbers(body)
        out[tid] = new; print(f"\n{tid} {time.perf_counter()-start:.1f}s tokens={r['usage']['total_tokens']} invented_numbers={sorted(extra)}\n  {new}", flush=True); time.sleep(35)
    (ROOT/"reports"/"hybrid_candidates.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__": main()
