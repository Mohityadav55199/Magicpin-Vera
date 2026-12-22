"""Formatting and fact-lookup helpers shared by the message composers."""
from datetime import datetime
from typing import Any
import re


def obj(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def text(value: Any, limit: int = 240) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()[:limit]


def human(value: Any) -> str:
    return text(value).replace("_", " ")


def number(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return ""
    return f"{value:,.2f}".rstrip("0").rstrip(".") if isinstance(value, float) else f"{value:,}"


def percent(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return ""
    return f"{value * 100:.1f}".rstrip("0").rstrip(".") + "%"


def display_date(value: Any) -> str:
    raw = text(value)
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return f"{dt.day} {dt.strftime('%b %Y')}"
    except ValueError:
        return raw


def display_time(value: Any) -> str:
    raw = text(value)
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return f"{dt.day} {dt.strftime('%b')}, {dt.strftime('%I:%M %p').lstrip('0')}" + (f" ({dt.strftime('%z')[:3]}:{dt.strftime('%z')[3:]})" if dt.tzinfo else "")
    except ValueError:
        return raw


def language_for(merchant: dict, customer: dict | None) -> str:
    if customer:
        pref = text(obj(customer.get("identity")).get("language_pref")).lower()
        for code in ("hi", "ta", "te", "kn", "mr"):
            if pref==code or pref.startswith(code+"-"): return code+"-en"
        return "hi-en" if "hindi" in pref else "en"
    langs = obj(merchant.get("identity")).get("languages", [])
    # A recent merchant message demonstrates language preference more directly than a supported-language list.
    for entry in reversed(merchant.get("conversation_history",[])):
        if isinstance(entry,dict) and entry.get("from")=="merchant" and (body:=text(entry.get("body"))):
            if "hi" in langs and re.search(r"[\u0900-\u097f]|\b(aap|haan|mujhe|chahiye|karna|karo|hai|nahi|kaise)\b",body.lower()): return "hi-en"
            if "en" in langs: return "en"
    return "hi-en" if "hi" in langs else "en"


def active_offer(merchant: dict) -> str:
    return next((text(o.get("title"), 100) for o in merchant.get("offers", [])
                 if isinstance(o, dict) and o.get("status") == "active" and text(o.get("title"))), "")


def anchor(category: dict, merchant: dict) -> str:
    perf = obj(merchant.get("performance")); peer = obj(category.get("peer_stats"))
    if perf.get("ctr") is not None and peer.get("avg_ctr") is not None:
        a, b = percent(perf.get("ctr")), percent(peer.get("avg_ctr"))
        if a and b:
            return f"Your listing's click-through rate is {a}, compared with the category average of {b}."
    if (calls := number(perf.get("calls"))) and (days := number(perf.get("window_days"))):
        return f"Your listing recorded {calls} calls in {days} days."
    if offer := active_offer(merchant):
        return f"Your active offer is {offer}."
    return ""


def digest_item(category: dict, payload: dict) -> dict:
    ref = payload.get("top_item_id") or payload.get("digest_item_id") or payload.get("alert_id")
    return next((x for x in category.get("digest", []) if isinstance(x, dict) and x.get("id") == ref), {})


def positive_review(merchant: dict) -> tuple[str,str]:
    items=[x for x in merchant.get("review_themes",[]) if isinstance(x,dict) and x.get("sentiment")=="pos" and number(x.get("occurrences_30d")) and human(x.get("theme"))]
    best=max(items,key=lambda x:x["occurrences_30d"]) if items else {}
    return human(best.get("theme")),number(best.get("occurrences_30d"))


MONTHS = ("jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec")


def num(value: Any) -> float | None:
    return None if isinstance(value, bool) or not isinstance(value, (int, float)) else value


def parse_iso(value: Any) -> datetime | None:
    try: return datetime.fromisoformat(text(value).replace("Z", "+00:00"))
    except ValueError: return None


def short_date(value: Any) -> str:
    dt = parse_iso(value)
    return f"{dt.day} {dt.strftime('%b')}" if dt else text(value)


def clock(value: Any) -> str:
    dt = parse_iso(value)
    return (dt.strftime("%I:%M").lstrip("0").replace(":00", "") + dt.strftime("%p").lower()) if dt else ""


def plain_dates(value: str) -> str:
    return re.sub(r"\b\d{4}-\d{2}-\d{2}\b", lambda m: display_date(m.group()), value)


def beat_for(category: dict, value: Any) -> str:
    """Seasonal note from the category pack covering the month of an ISO date."""
    dt = parse_iso(value)
    if not dt: return ""
    for beat in category.get("seasonal_beats") or []:
        months = [MONTHS.index(x) + 1 for x in re.findall("|".join(MONTHS), text(obj(beat).get("month_range")).lower())]
        if not months: continue
        a, b = months[0], months[-1]
        if (a <= dt.month <= b) if a <= b else (dt.month >= a or dt.month <= b): return text(beat.get("note"))
    return ""


def find_digest(category: dict, words: str = "", kinds: tuple[str, ...] = ()) -> dict:
    for item in category.get("digest") or []:
        if not isinstance(item, dict) or not text(item.get("title")): continue
        if kinds and item.get("kind") not in kinds: continue
        if not words or re.search(words, " ".join(text(item.get(k), 600) for k in ("title", "summary", "actionable")).lower()): return item
    return {}


def review(merchant: dict, sentiment: str) -> dict:
    items = [x for x in merchant.get("review_themes") or [] if isinstance(x, dict) and x.get("sentiment") == sentiment and num(x.get("occurrences_30d")) and human(x.get("theme"))]
    return max(items, key=lambda x: x["occurrences_30d"]) if items else {}


def price(value: str) -> int | None:
    found = re.search(r"₹\s?([\d,]+)", value or "")
    return int(found.group(1).replace(",", "")) if found else None


def last_thread(merchant: dict) -> str:
    """Concrete, non-question sentence from Vera's last message, to continue instead of restarting."""
    for entry in reversed(merchant.get("conversation_history") or []):
        if isinstance(entry, dict) and entry.get("from") == "vera":
            hits = [s for s in re.split(r"(?<=[.?!])\s+", text(entry.get("body"), 500)) if re.search(r"\d", s) and not s.endswith("?")]
            return hits[-1].rstrip(".") if hits else ""
    return ""


LIST_FIELDS = {"languages","offers","conversation_history","review_themes","signals","digest","seasonal_beats","trend_signals","vocab_taboo",
               "available_slots","next_session_options","trends","affected_batches","molecule_list","services_received"}


def clean(value: Any, key: str = "", parent: str = "") -> Any:
    """Copy a context with list fields guaranteed to be lists, so one malformed field cannot sink a message."""
    if key in LIST_FIELDS or (key == "scope" and parent == "consent"):
        return [clean(x) for x in value if x is not None] if isinstance(value, list) else []
    if isinstance(value, dict): return {k: clean(v, k, key) for k, v in value.items()}
    return value
