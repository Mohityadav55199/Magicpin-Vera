"""Exercise every endpoint over HTTP: warmup volume, latency, concurrency, bad input, context updates, teardown.

python -B -m scripts.api_check                      starts a private local server
python -B -m scripts.api_check https://host --yes   checks a deployed bot; this WIPES its state
"""
from concurrent.futures import ThreadPoolExecutor
import json
import random
import sys
import threading
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from dataset.generate_dataset import SEED, expand_customers, expand_merchants, expand_triggers, load_seeds
from serve import create_server
from vera.engine import Engine
from vera.groq_client import GroqSelector
from vera.store import Store

NOW = "2026-04-26T10:30:00Z"
times, results = [], []


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]; server = None
    if args:
        if "--yes" not in sys.argv: raise SystemExit("This wipes the target bot's state. Add --yes to continue.")
        base = args[0].rstrip("/")
    else:
        server = create_server("127.0.0.1", 0, Engine(Store(), GroqSelector(""))); threading.Thread(target=server.serve_forever, daemon=True).start(); base = f"http://127.0.0.1:{server.server_port}"

    def call(method, path, body=None, raw=None):
        data = raw if raw is not None else json.dumps(body).encode() if body is not None else None; start = time.perf_counter()
        try:
            with urlopen(Request(base+path, data=data, method=method, headers={"Content-Type": "application/json"}), timeout=30) as r: out = r.status, json.loads(r.read())
        except HTTPError as e: out = e.code, json.loads(e.read() or b"{}")
        times.append((time.perf_counter()-start, path)); return out

    def check(name, ok): results.append(ok); print(("PASS " if ok else "FAIL ")+name, flush=True)
    push = lambda scope, cid, payload, version=1: call("POST", "/v1/context", {"scope": scope, "context_id": cid, "version": version, "payload": payload, "delivered_at": NOW})
    tick = lambda ids: call("POST", "/v1/tick", {"now": NOW, "available_triggers": ids})
    reply = lambda conv, msg, turn, **kw: call("POST", "/v1/reply", {"conversation_id": conv, "merchant_id": None, "customer_id": None, "from_role": "merchant", "message": msg, "received_at": NOW, "turn_number": turn, **kw})

    call("POST", "/v1/teardown", {})
    cats, ms, cs, ts = load_seeds(Path(__file__).resolve().parents[1]/"dataset"); r = random.Random(SEED); ms = expand_merchants(ms, r); cs = expand_customers(cs, ms, r); ts = expand_triggers(ts, ms, cs, r)
    items = [("category", k, v) for k, v in cats.items()]+[("merchant", m["merchant_id"], m) for m in ms]+[("customer", c["customer_id"], c) for c in cs]
    with ThreadPoolExecutor(10) as pool: ok = all(s == 200 and b["accepted"] for s, b in pool.map(lambda i: push(*i), items))
    check("warmup: 255 contexts accepted, 10 at a time", ok)
    health = call("GET", "/v1/healthz"); check("healthz counts match", health[0] == 200 and health[1]["contexts_loaded"] == {"category": 5, "merchant": 50, "customer": 200, "trigger": 0})
    meta = call("GET", "/v1/metadata")[1]; check("metadata has every required field", all(k in meta for k in ("team_name", "team_members", "model", "approach", "contact_email", "version", "submitted_at")))
    for t in ts: push("trigger", t["id"], t)
    m = ms[0]; mid = m["merchant_id"]
    check("same version is a no-op", push("merchant", mid, {**m, "signals": ["changed"]})[0] == 200)
    check("higher version replaces, lower is rejected with 409", push("merchant", mid, m, 5)[0] == 200 and push("merchant", mid, m, 4) == (409, {"accepted": False, "reason": "stale_version", "current_version": 5}))
    bad = [push("planet", "x", {})[0], push("merchant", "x", "text")[0], call("POST", "/v1/context", raw=b"{oops")[0], call("POST", "/v1/context", raw=b"[]")[0], call("POST", "/v1/tick", {"available_triggers": []})[0], call("POST", "/v1/reply", {"message": 5})[0]]
    check("malformed requests return 400", bad == [400]*6)
    with ThreadPoolExecutor(5) as pool: ticks = list(pool.map(lambda _: tick([t["id"] for t in ts]), range(5)))
    actions = [a for _, b in ticks for a in b["actions"]]; need = {"conversation_id", "merchant_id", "customer_id", "send_as", "trigger_id", "template_name", "template_params", "body", "cta", "suppression_key", "rationale"}
    check("concurrent ticks: complete schema, at most 20 each, no duplicate trigger", bool(actions) and all(need <= set(a) and a["body"] for a in actions) and all(len(b["actions"]) <= 20 for _, b in ticks) and len({a["trigger_id"] for a in actions}) == len(actions))
    check("unknown trigger ids are ignored", tick(["nope"]) == (200, {"actions": []}))
    a = next(a for a in actions if not a["customer_id"]); first = reply(a["conversation_id"], "Yes, go ahead", 2); check("accept delivers the artifact, and a retry returns the same reply", first[1]["action"] == "send" and first == reply(a["conversation_id"], "Yes, go ahead", 2))
    check("stop ends the conversation", reply(a["conversation_id"], "STOP", 3)[1]["action"] == "end")
    check("teardown wipes state", call("POST", "/v1/teardown", {})[0] == 200 and sum(call("GET", "/v1/healthz")[1]["contexts_loaded"].values()) == 0)
    s = sorted(x for x, _ in times); worst = max(times); print(f"{len(s)} requests: median {s[len(s)//2]*1000:.0f} ms, p95 {s[int(len(s)*.95)]*1000:.0f} ms, max {worst[0]*1000:.0f} ms ({worst[1]})"); check("every response under 30 s", s[-1] < 30)
    if server: server.shutdown()
    raise SystemExit(0 if all(results) else 1)


if __name__ == "__main__": main()
