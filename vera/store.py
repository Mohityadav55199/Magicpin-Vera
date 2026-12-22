"""SQLite context, suppression, conversation and reply-idempotency storage."""
import json
import sqlite3
import threading
from datetime import datetime, timezone


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def recipient(merchant_id: str, customer_id: str | None) -> str:
    return json.dumps([merchant_id, customer_id], separators=(",", ":"))


class Store:
    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS contexts(scope TEXT, id TEXT, version INTEGER, payload TEXT, stored_at TEXT, PRIMARY KEY(scope,id));
                CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY, state TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sent(recipient TEXT, suppression TEXT, PRIMARY KEY(recipient,suppression));
                CREATE TABLE IF NOT EXISTS optouts(recipient TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS pauses(recipient TEXT PRIMARY KEY, until_time REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS replies(conversation TEXT, turn INTEGER, result TEXT, PRIMARY KEY(conversation,turn));
            """)

    def put(self, scope: str, cid: str, version: int, payload: dict) -> tuple[int, dict]:
        with self.lock, self.db:
            cur = self.db.execute("SELECT version,stored_at FROM contexts WHERE scope=? AND id=?", (scope,cid)).fetchone()
            if cur and cur["version"] > version:
                return 409, {"accepted": False, "reason": "stale_version", "current_version": cur["version"]}
            stamp = cur["stored_at"] if cur and cur["version"] == version else utcnow()
            if not cur or cur["version"] < version:
                self.db.execute("INSERT INTO contexts VALUES(?,?,?,?,?) ON CONFLICT(scope,id) DO UPDATE SET version=excluded.version,payload=excluded.payload,stored_at=excluded.stored_at", (scope,cid,version,json.dumps(payload, ensure_ascii=False),stamp))
            return 200, {"accepted": True, "ack_id": f"ack_{scope}_{cid}_v{version}", "stored_at": stamp}

    def snapshot(self) -> dict[tuple[str,str], tuple[int,dict]]:
        with self.lock:
            return {(x["scope"],x["id"]): (x["version"], json.loads(x["payload"])) for x in self.db.execute("SELECT * FROM contexts")}

    def get_context(self, scope: str, cid: str) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT payload FROM contexts WHERE scope=? AND id=?", (scope,cid)).fetchone()
            return json.loads(row[0]) if row else None

    def counts(self) -> dict:
        with self.lock:
            counts = dict.fromkeys(("category", "merchant", "customer", "trigger"), 0)
            counts.update({x[0]: x[1] for x in self.db.execute("SELECT scope,count(*) FROM contexts GROUP BY scope")})
            return counts

    def blocked(self, target: str, suppression: str, now: float | None = None) -> bool:
        with self.lock:
            pause=self.db.execute("SELECT until_time FROM pauses WHERE recipient=?",(target,)).fetchone() if now is not None else None
            return bool((pause and pause[0]>now) or self.db.execute("SELECT 1 FROM optouts WHERE recipient=?", (target,)).fetchone() or self.db.execute("SELECT 1 FROM sent WHERE recipient=? AND suppression=?", (target,suppression)).fetchone())

    def claim(self, target: str, suppression: str, state: dict, versions: dict, now: float | None = None) -> bool:
        """Atomic deduplication and conversation creation; do not send stale plans."""
        with self.lock, self.db:
            if self.blocked(target,suppression,now): return False
            for (scope, cid), expected in versions.items():
                row = self.db.execute("SELECT version FROM contexts WHERE scope=? AND id=?", (scope,cid)).fetchone()
                if not row or row[0] != expected: return False
            self.db.execute("INSERT INTO sent VALUES(?,?)", (target,suppression))
            self.save_conversation(state)
            return True

    def get_conversation(self, cid: str) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT state FROM conversations WHERE id=?", (cid,)).fetchone()
            return json.loads(row[0]) if row else None

    def save_conversation(self, state: dict) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT INTO conversations VALUES(?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state", (state["id"],json.dumps(state,ensure_ascii=False)))

    def get_reply(self, cid: str, turn: int) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT result FROM replies WHERE conversation=? AND turn=?", (cid,turn)).fetchone()
            return json.loads(row[0]) if row else None

    def save_reply(self, cid: str, turn: int, result: dict) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO replies VALUES(?,?,?)", (cid,turn,json.dumps(result,ensure_ascii=False)))

    def save_reply_state(self, state: dict, turn: int, result: dict) -> None:
        """Commit reply state and idempotency record together."""
        with self.lock, self.db:
            self.db.execute("INSERT INTO conversations VALUES(?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state",(state["id"],json.dumps(state,ensure_ascii=False)))
            self.db.execute("INSERT OR IGNORE INTO replies VALUES(?,?,?)",(state["id"],turn,json.dumps(result,ensure_ascii=False)))

    def opt_out(self, target: str) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO optouts VALUES(?)", (target,))

    def pause(self, target: str, until_time: float) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT INTO pauses VALUES(?,?) ON CONFLICT(recipient) DO UPDATE SET until_time=max(until_time,excluded.until_time)",(target,until_time))

    def clear(self) -> None:
        with self.lock, self.db:
            for table in ("contexts","conversations","sent","optouts","pauses","replies"):
                self.db.execute(f"DELETE FROM {table}")

    def close(self) -> None:
        with self.lock:
            self.db.close()
