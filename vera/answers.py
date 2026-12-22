"""Answers to questions people ask mid-chat, built from the current contexts rather than from the message already sent.

`answer()` returns (english, hinglish), or None when no supplied fact covers the question.
"""
import re

from .facts import human, num, number, obj, percent, short_date, text
from .messages import View, cap, join

METRICS = {"views": ("views", r"\b(views?|impressions?|traffic|seen)\b"), "calls": ("calls", r"\b(calls?|phone)\b"), "directions": ("direction requests", r"\bdirections?\b"),
           "leads": ("leads", r"\b(leads?|enquir\w+|inquir\w+)\b"), "ctr": ("click-through rate", r"\b(ctr|click\w*|conversion)\b")}
WHY = r"\b(why|reason|kyun|kyu|kyon|wajah)\b"
MOVED = r"\b(down|up|drop\w*|fall\w*|fell|low|less|increas\w*|decreas\w*|gone|kam|gir\w*|badh\w*|business|sales)\b"
HEALTH = r"\b(safe|side effects?|dos(e|age)|tablets?|medicines?|dawai|dawa|take (this|it|these)|hurts?|pain\w*|dard|allerg\w*|pregnan\w*|injur\w*|bleeding|swelling|surgery|bp|diabet\w*|sugar|fever|bukhar)\b"
DOSE_CHANGED = r"^(?!.*\b(not|nothing|no|hasn t|hasnt|didn t|nahi|same)\b)(?=.*\b(dos(e|age)|tablets?|medicines?|dawai?|prescription|mg)\b).*\b(chang\w*|badal\w*|badl\w*|new|naya|nayi|increas\w*|reduc\w*|stopped|switched)\b"
URGENT = r"\b(chest pain|can t breathe|cannot breathe|unconscious|heavy bleeding|bleeding (a lot|heavily)|overdose)\b"


def shift(value):
    return "steady" if not value else f"{'up' if value > 0 else 'down'} {percent(abs(value))}"


def moves(v):
    """7-day changes; the trigger's own figure wins because it is what the message was about."""
    found = {k: num(v.delta.get(f"{k}_pct")) for k in ("views", "calls")}
    if v.kind in {"perf_dip", "perf_spike", "seasonal_perf_dip"} and text(v.p.get("metric")) in METRICS and num(v.p.get("delta_pct")) is not None: found[text(v.p["metric"])] = num(v.p["delta_pct"])
    return {k: x for k, x in found.items() if x is not None}


def reason(v):
    """Read the numbers together and name the likeliest cause, without claiming certainty."""
    m = moves(v)
    if not m: return None
    seen = " and ".join(f"{METRICS[k][0]} {'are' if k != 'ctr' else 'is'} {shift(x)}" for k, x in m.items())
    views, calls = m.get("views"), m.get("calls"); falling = min(m.values()) < 0; driver = human(v.p.get("likely_driver"))
    if v.p.get("is_expected_seasonal"): cause, cause_hi = "this dip is expected for the season, so it isn't something you did wrong", "yeh season ka normal dip hai, aapki galti nahi"
    elif driver: cause, cause_hi = f"the likeliest driver is {driver}", f"sabse bada kaaran lagta hai: {driver}"
    elif falling and views is not None and views < 0: cause, cause_hi = "fewer people are finding you, so the listing itself is the place to start", "kam log aapko dhoond paa rahe hain, isliye shuruaat listing se karni chahiye"
    elif falling and views is not None: cause, cause_hi = "people still find you but fewer act, so the photo, offer and call button matter most", "log dekh rahe hain par call kam kar rahe hain, isliye photo, offer aur call button par dhyan dein"
    elif not falling: cause, cause_hi = "more people are finding or choosing you, but the numbers don't show what caused it", "zyada log aa rahe hain, par numbers se exact kaaran nahi dikhta"
    else: cause, cause_hi = "the numbers don't show the cause", "numbers se kaaran nahi dikhta"
    gaps = [x for x, on in (("your Google profile is unverified", v.unverified), ("no offer is live", not v.offers)) if on] if falling and not v.p.get("is_expected_seasonal") else []
    gaps_hi = [x for x, on in (("Google profile verified nahi hai", v.unverified), ("koi offer live nahi hai", not v.offers)) if on] if gaps else []
    return (join(f"This week {seen}", f"My read: {cause}", f"Also, {' and '.join(gaps)}" if gaps else ""),
            join("Is hafte " + ", ".join(f"{METRICS[k][0]} {shift(x)}" for k, x in m.items()), f"Mera andaza: {cause_hi}", f"Saath hi, {' aur '.join(gaps_hi)}" if gaps_hi else ""))


def metric(v, key):
    value = num(v.perf.get(key)); label = METRICS[key][0]
    if value is None: return None
    days = number(v.perf.get("window_days")) or "30"; change = moves(v).get(key)
    peer = num(v.peer.get({"ctr": "avg_ctr", "views": "avg_views_30d", "calls": "avg_calls_30d"}.get(key, "")))
    show = percent if key == "ctr" else number
    tail = (f", {shift(change)} this week" if change is not None else "") + (f"; similar {v.slug} average {show(peer)}" if peer and days == "30" else "")
    line = f"{cap(label)} over the last {days} days: {show(value)}{tail}"
    return join(line), join(line)


def plan_left(v):
    days, name, fee = num(v.sub.get("days_remaining")), text(v.sub.get("plan")), number(v.p.get("renewal_amount"))
    gone = num(v.p.get("days_since_expiry")) or num(v.sub.get("days_since_expiry")); expired = v.sub.get("status") == "expired"
    if expired: line = f"Your {name + ' ' if name else ''}plan has expired" + (f", {number(gone)} days ago" if gone else "")
    elif days is not None: line = f"Your {name + ' ' if name else ''}plan has {number(days)} days left"
    else: return None
    fee_en = f"Renewal is ₹{fee}" if fee else "I don't have the renewal price"; fee_hi = f"Renewal ₹{fee} hai" if fee else "Renewal price mere paas nahi hai"
    return join(line, fee_en), join(line, fee_hi)


def theme_name(value):
    """Turn a data label such as delivery_late into "late delivery"."""
    return re.sub(r"^(\w+) (late|slow|cold|bad|rude|poor)$", r"\2 \1", human(value))


def reviews(v):
    parts = []
    for item, label in ((v.bad, "The main complaint is"), (v.good, "What people praise is")):
        if not item: continue
        count = number(item.get("occurrences_30d")); quote = text(item.get("common_quote"), 90)
        parts.append(f"{label} {theme_name(item.get('theme'))}" + (f", {count} times in 30 days" if count else "") + (f" (“{quote}”)" if quote else ""))
    return (join(*parts),) * 2 if parts else None


def customers(v, asked):
    a = v.agg; lost = next(((number(a[k]), d) for k, d in (("lapsed_90d_plus", 90), ("lapsed_180d_plus", 180)) if num(a.get(k)) is not None), None)
    total, active = number(a.get("total_unique_ytd")), number(a.get("total_active_members"))
    lines = [f"{lost[0]} {v.people} haven't visited in over {lost[1]} days" if lost else "", f"You have {active} active members" if active else f"You've had {total} {v.people} this year" if total else ""]
    if not re.search(r"\b(lost|lose|losing|lapsed|inactive|gone|chale)\b", asked): lines.reverse()
    return (join(*lines),) * 2 if any(lines) else None


def merchant_answer(v, asked, sent):
    has = lambda pattern: bool(re.search(pattern, asked))
    if has(r"\b(who are you|who is this|who r u|kaun (ho|hai|bol\w*)|are you (a |an )?(bot|robot|human|real|ai|person)|(is|are) (this|you|it) (a |an )?(scam|fraud|fake|genuine|legit))\b"):
        return (f"I'm Vera, magicpin's assistant for {v.biz}. I'm software, not a person: I watch your listing and draft posts and messages, and you decide what goes out.",
                f"Main Vera hoon, {v.biz} ke liye magicpin ki assistant. Main software hoon, insaan nahi: listing dekhti hoon aur draft banati hoon, final decision aapka.")
    if has(r"\b(when will|how soon|kab)\b.*\b(send|share|bhej\w*|get|milega)\b"): return "It's ready now, so you'll have it as soon as you say YES.", "Ready hai, aapke YES bolte hi yahin mil jayega."
    if has(r"\b(will you|do you|kaun|automatically|khud|apne aap)\b.*\b(post|publish|upload|send|bhej\w*|live)\b"):
        return "Not on my own. I give you the draft here, and nothing goes out without your OK.", "Apne aap nahi. Draft yahin dungi, aapke OK ke bina kuch bahar nahi jayega."
    if has(r"\b(my|pro|current|mera|magicpin) plan\b|\b(subscription|renew\w*|expir\w*)\b"): return plan_left(v)
    if has(r"\b(is (it|this) free|free (hai|of cost)|any charges?|hidden|charge me|cost me|paise? lag\w*|do i (have to )?pay)\b"):
        return "Seeing the draft commits you to nothing. I don't have magicpin's charges, so check your plan before agreeing to anything paid.", "Draft dekhne se koi commitment nahi hai. magicpin ke charges mere paas nahi hain, isliye kuch bhi paid lene se pehle apna plan check kar lijiye."
    if has(WHY) and (has(MOVED) or any(has(p) for _, p in METRICS.values())): return reason(v)
    if has(r"\b(complain\w*|reviews?|feedback|shikayat|unhappy|praise)\b"): return reviews(v)
    if has(r"\b(offers?|discounts?|deals?)\b") and has(r"\b(live|active|which|what|my|current|running|kaun\w*|kya|mere)\b"):
        return (join(f"Live now: {', '.join(v.offers)}"),) * 2 if v.offers else ("You have no offer live right now.", "Abhi koi offer live nahi hai.")
    if has(r"\b(how many|kitne|number of|total|lost|losing)\b") and has(r"\b(customers?|members?|patients?|guests?|clients?|people|grahak|regulars?)\b"): return customers(v, asked)
    if has(r"\b(how many|how much|what|whats|kitn[ei]|my|show|mere)\b"):
        for key, (_, pattern) in METRICS.items():
            if has(pattern) and (found := metric(v, key)): return found
    if has(r"\b(help me|benefit|fayda|faida|worth|why should i|what do i get|kya milega|useful)\b") and sent:
        return (join(sent[0], "This draft works on exactly that", "I can't promise a result, so compare your numbers after 7 days"), join(sent[0], "Yeh draft isi par kaam karta hai", "Result ka vaada nahi karungi; 7 din baad numbers compare kar lijiye"))
    if has(WHY + r"|\b(what is this|whats this|about what|what do you mean|explain|matlab|samjha\w*)\b"):
        if v.kind in {"perf_dip", "perf_spike", "seasonal_perf_dip"} and (found := reason(v)): return found
        if sent: return (join(*sent[:2]),) * 2
    if has(r"\b(price|cost|rate)\b") and v.offers: return (join(f"The prices I have are your live offers: {', '.join(v.offers)}"),) * 2
    return None


def customer_answer(v, asked, customer):
    has = lambda pattern: bool(re.search(pattern, asked)); expert = {"pharmacies": "pharmacist or your doctor", "dentists": "dentist", "gyms": "trainer and your doctor"}.get(v.slug, "team")
    if has(URGENT): return "This could be urgent. Please call 112 or go to the nearest hospital now.", "Yeh urgent ho sakta hai. Abhi 112 par call karein ya nazdeeki hospital jaayein."
    if has(r"\b(in stock|out of stock|stock (me|mein|hai))\b"): return f"I can't see live stock. The team at {v.biz} will check and confirm here.", f"Live stock mujhe nahi dikhta. {v.biz} ki team check karke yahin confirm karegi."
    if has(HEALTH) and v.slug in {"pharmacies", "dentists", "gyms"}:
        return f"That's a health question, so please ask the {expert} at {v.biz} before you decide. I can't advise on it safely.".replace("pharmacist or your doctor at " + v.biz, f"pharmacist at {v.biz} or your doctor").replace("trainer and your doctor at " + v.biz, f"trainer at {v.biz} and your doctor"), \
               f"Yeh health ka sawaal hai, isliye {v.biz} ke {expert.split()[0]} ya apne doctor se zaroor poochiye. Main is par salah nahi de sakti."
    if has(r"\b(who are you|who is this|kaun (ho|hai|bol\w*)|are you (a |an )?(bot|robot|human|real|ai|person))\b"): return f"This is an automated assistant messaging for {v.biz}. The team there handles your request.", f"Main {v.biz} ki automated assistant hoon. Aapki request wahan ki team dekhti hai."
    if has(r"\b(where|address|location|located|kahan|kidhar)\b") and v.loc:
        place = f"{v.loc}{', ' + v.city if v.city else ''}"; return f"{v.biz} is in {place}. The team can send you the exact address.", f"{v.biz} {place} mein hai. Exact address team bhej degi."
    if has(r"\b(total|final|bill)\b"):
        offers = f" ({', '.join(v.offers)})" if v.offers else ""; return f"I have the live offers{offers}, but not your final amount. The team will confirm it before you pay.", f"Mere paas live offers hain{offers}, par final amount nahi. Payment se pehle team confirm karegi."
    if has(r"\b(last (time|visit)|pichhl\w+|when did i)\b") and (seen := short_date(obj(customer.get("relationship")).get("last_visit"))): return f"Your last visit was on {seen}.", f"Aapki last visit {seen} ko thi."
    if has(r"\b(offers?|discounts?|price|cost|rate|charges?|fees?|kitn[ae]|free|delivery)\b") and v.offers: return (join(f"Live offers at {v.biz}: {', '.join(v.offers)}"),) * 2
    return None


def answer(asked: str, sent: list[str], category, merchant, trigger, customer=None):
    """`asked` is normalized text; `sent` holds the factual sentences of our first message."""
    v = View(obj(category), obj(merchant), obj(trigger))
    return customer_answer(v, asked, obj(customer)) if customer else merchant_answer(v, asked, sent)
