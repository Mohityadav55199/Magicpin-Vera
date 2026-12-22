"""Play a few chats against a real local server and save them as docs/screenshots/*.html, ready to be photographed.

python -B -m scripts.demo_chats
Every bot message shown is the server's actual reply. Businesses and people come from the challenge's sample data.
"""
from html import escape
import json
import threading
from pathlib import Path
from urllib.request import Request, urlopen

from dataset.generate_dataset import load_seeds
from serve import create_server
from vera.engine import Engine
from vera.groq_client import GroqSelector
from vera.store import Store

ROOT = Path(__file__).resolve().parents[1]; NOW = "2026-04-26T10:30:00Z"
CHATS = [("merchant-chat", "trg_010", ["Yes"]), ("customer-chat", "trg_003", ["1"]), ("stop-chat", "trg_013", ["Stop messaging me"]),
         ("plan-chat", "trg_004", ["Ok do it"]), ("autoreply-chat", "trg_021", ["Thank you for contacting us! Our team will respond shortly.", "Thank you for contacting us! Our team will respond shortly."])]
STYLE = """*{box-sizing:border-box}body{margin:0;background:#efeae2;font:15px/1.45 'Segoe UI',sans-serif;color:#111b21}
header{background:#075e54;color:#fff;padding:14px 18px;font-weight:600}header small{display:block;font-weight:400;opacity:.85}
main{padding:16px;display:flex;flex-direction:column;gap:10px}.b{max-width:86%;padding:9px 12px;border-radius:10px;white-space:pre-wrap;overflow-wrap:anywhere}
.bot{background:#fff;align-self:flex-start}.you{background:#d9fdd3;align-self:flex-end}.n{align-self:center;background:#fff3c4;border-radius:8px;padding:5px 12px;font-size:13px}"""


def main():
    server = create_server("127.0.0.1", 0, Engine(Store(), GroqSelector(""))); threading.Thread(target=server.serve_forever, daemon=True).start()

    def post(path, body):
        with urlopen(Request(f"http://127.0.0.1:{server.server_port}{path}", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}), timeout=30) as r: return json.loads(r.read())
    cats, ms, cs, ts = load_seeds(ROOT/"dataset")
    for scope, items in (("category", cats.items()), ("merchant", ((m["merchant_id"], m) for m in ms)), ("customer", ((c["customer_id"], c) for c in cs)), ("trigger", ((t["id"], t) for t in ts))):
        for cid, payload in items: post("/v1/context", {"scope": scope, "context_id": cid, "version": 1, "payload": payload, "delivered_at": NOW})
    merchants = {m["merchant_id"]: m for m in ms}; customers = {c["customer_id"]: c for c in cs}
    out = ROOT/"docs"/"screenshots"; out.mkdir(parents=True, exist_ok=True)
    for name, prefix, replies in CHATS:
        trigger = next(t["id"] for t in ts if t["id"].startswith(prefix)); a = post("/v1/tick", {"now": NOW, "available_triggers": [trigger]})["actions"][0]
        shop = merchants[a["merchant_id"]]["identity"]["name"]; who = customers[a["customer_id"]]["identity"]["name"] if a["customer_id"] else None
        rows = [("bot", a["body"])]
        for turn, text in enumerate(replies, 2):
            rows.append(("you", text)); r = post("/v1/reply", {"conversation_id": a["conversation_id"], "merchant_id": a["merchant_id"], "customer_id": a["customer_id"], "from_role": "customer" if who else "merchant", "message": text, "received_at": NOW, "turn_number": turn})
            if r.get("body"): rows.append(("bot", r["body"]))
            if r["action"] == "wait": rows.append(("n", "Bot waits"))
            if r["action"] == "end": rows.append(("n", "Bot ended the chat")); break
        title, sub = (shop, f"to {who} (customer)") if who else ("Vera", f"to the owner of {shop}")
        body = "".join(f'<div class="{"n" if k == "n" else "b "+k}">{escape(t)}</div>' for k, t in rows)
        (out/f"{name}.html").write_text(f'<!doctype html><meta charset="utf-8"><title>{escape(title)}</title><style>{STYLE}</style><header>{escape(title)}<small>{escape(sub)}</small></header><main>{body}</main>', encoding="utf-8")
        print(name, json.dumps(rows, ensure_ascii=False), "\n")
    server.shutdown()


if __name__ == "__main__": main()
