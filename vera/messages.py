"""Trigger-specific composition. Every number comes from the supplied contexts or simple arithmetic on them.

Each composer returns a Draft: the reason for writing now plus judgement (facts), the closing ask in
English and Hinglish, and `step`, the ready artifact that is delivered when the recipient says yes.
"""
from dataclasses import dataclass
from datetime import timedelta
import re

from .facts import (active_offer, anchor, beat_for, clock, digest_item, find_digest, human, last_thread, num, number,
                    obj, parse_iso, percent, plain_dates, price, review, short_date, text)


@dataclass(frozen=True)
class Draft:
    facts: str
    ask: str
    ask_hi: str
    step: str
    action: str
    cta: str = "binary_yes_no"


class View:
    """Merchant facts used by many composers, already formatted."""
    def __init__(self, category, merchant, trigger):
        self.cat, self.m, self.t = category, merchant, trigger
        self.p = obj(trigger.get("payload")); self.kind = text(trigger.get("kind")); self.slug = text(category.get("slug"))
        i = obj(merchant.get("identity")); self.biz = text(i.get("name")) or "your business"
        self.loc = text(i.get("locality")); self.city = text(i.get("city")); self.unverified = i.get("verified") is False
        self.perf = obj(merchant.get("performance")); self.delta = obj(self.perf.get("delta_7d")); self.peer = obj(category.get("peer_stats"))
        self.agg = obj(merchant.get("customer_aggregate")); self.sub = obj(merchant.get("subscription"))
        self.offers = [text(o.get("title"), 100) for o in merchant.get("offers") or [] if isinstance(o, dict) and o.get("status") == "active" and text(o.get("title"))]
        self.offer = active_offer(merchant); self.good = review(merchant, "pos"); self.bad = review(merchant, "neg")
        self.post = {"dentists": "patient-education post", "salons": "service spotlight", "restaurants": "menu post",
                     "gyms": "class spotlight", "pharmacies": "store update"}.get(self.slug, "listing post")
        self.people = {"dentists": "patients", "gyms": "members", "restaurants": "guests", "salons": "clients"}.get(self.slug, "customers")

    def ctr_gap(self):
        mine, peers = num(self.perf.get("ctr")), num(self.peer.get("avg_ctr"))
        if mine is None or not peers: return ""
        if mine < peers: return f"your listing converts {percent(mine)} of views into clicks vs the {percent(peers)} benchmark for {self.slug}"
        if percent(mine) == percent(peers): return f"your {percent(mine)} click-through is level with the {self.slug} benchmark"
        return f"your {percent(mine)} click-through already beats the {percent(peers)} benchmark for {self.slug}"

    def peer_calls(self):
        mine, peers = num(self.perf.get("calls")), num(self.peer.get("avg_calls_30d"))
        return f"similar {self.slug} average {number(peers)} calls a month and you're at {number(mine)}" if mine is not None and peers and mine < peers else ""

    def reach(self, should):
        views = number(self.perf.get("views"))
        return f"your listing gets {views} views a month; {should}" if views else ""

    def praise(self):
        if not self.good: return ""
        quote = text(self.good.get("common_quote"), 90)
        return f"your reviews keep praising your {human(self.good['theme'])}" + (f" (“{quote}”)" if quote else "")

    def diagnosis(self):
        """Read views and calls together: is the problem being found, or being chosen?"""
        v, c = num(self.delta.get("views_pct")), num(self.delta.get("calls_pct"))
        if v is None or c is None: return ""
        if c < 0 <= v: return f"Views are {'up' if v else 'steady'} in the same week, so people are finding you but not calling. More ads won't fix that."
        if v < 0 and c < 0: return "Views are falling too, so fewer people are finding you in the first place."
        return ""

    def post_draft(self, lead):
        return f"Here's the draft post: “{lead}{' ' + self.offer + '.' if self.offer else ''} Call or message {self.biz}{', ' + self.loc if self.loc else ''} to book.” Check it and tell me what to change; nothing goes live until you approve it."


def cap(value): return value[:1].upper() + value[1:]
def end(value): return value if not value or value[-1] in ".!?" or value[-2:] in (".”", "!”", "?”") else value + "."


def join(*parts):
    """Join sentences; the first follows "Hi Name," so it keeps its own case."""
    kept = [x.strip() for x in parts if x and x.strip()]
    return " ".join(end(x if i == 0 else cap(x)) for i, x in enumerate(kept))


def days_cased(value): return re.sub(r"\b(mon|tues|wednes|thurs|fri|satur|sun)day\b", lambda m: m.group().capitalize(), value)
def cite(d): return f"Source: {plain_dates(text(d.get('source'), 120))}." if text(d.get("source")) else ""


def draft(facts, thing, step, thing_hi=None, action=None, by=("to see it", "Dekhne ke liye bas")):
    """Standard close: the artifact exists already (`step`), so the ask is one tap; posts and messages also state who approves.
    `by` ties the YES to a real reason to answer now, in English and Hinglish."""
    public = re.search(r"\b(post|message|note|request|reply|line)\b", thing) and not re.search(r"checklist|plan\b|steps", thing)
    hindi = cap(re.sub(r"^(a|an|the) ", "", thing_hi or thing))
    return Draft(facts, f"I've drafted {thing}. Reply YES {by[0]}{'; nothing goes out without your OK' if public else ''}.",
                 f"{hindi} ready hai{', aapke OK ke bina kuch live nahi hoga' if public else ''}. {by[1]} YES reply kijiye.", step, action or f"share {thing}")


def research(v):
    d = digest_item(v.cat, v.p) or (find_digest(v.cat, kinds=("research",)) or find_digest(v.cat) if v.p.get("placeholder") else {})
    if not d: return None
    title, summary, src = text(d.get("title"), 170), text(d.get("summary"), 300), text(d.get("source"), 90)
    trial = number(d.get("trial_n")); segment = human(d.get("patient_segment")).replace("high risk", "high-risk")
    sample = f" (n={trial})" if trial and trial not in summary else ""
    fit = ""
    if d.get("patient_segment") == "high_risk_adults" and (count := number(v.agg.get("high_risk_adult_count"))):
        fit = f"Your patient records show {count} high-risk adults at {v.biz}{', ' + v.loc if v.loc else ''}. Anyone in that group still on a 6-month recall is the one to look at first"
    elif segment: fit = f"Relevant if {v.biz} sees many {segment}"
    elif members := number(v.agg.get("total_active_members")): fit = f"With {members} active members in {v.loc or v.city}, it's an easy one to act on"
    move = text(d.get("actionable"), 170)
    facts = join(f"{src or 'this week’s digest'} has one worth your 2 minutes: {title}{sample}", summary, fit, f"Practical move: {move[:1].lower() + move[1:]}" if move else "")
    what = "a one-page recall checklist plus a WhatsApp note for those patients" if v.slug == "dentists" else f"a short team note and a WhatsApp message for your {v.people}"
    step = f"Here's the draft. Team note: {end(move or title)} WhatsApp for {v.people}: “A quick update from {v.biz}: {end(title)} Ask us what it means for you at your next visit.” Source to keep on file: {src or 'the supplied digest'}."
    return draft(facts, what, step, action="share a team checklist and shareable note", by=("now and use it for this week's list", "Is week use karne ke liye abhi"))


def regulation(v):
    d = digest_item(v.cat, v.p) or (find_digest(v.cat, kinds=("compliance",)) if v.p.get("placeholder") else {})
    if not d: return None
    due = short_date(v.p.get("deadline_iso")); move = plain_dates(text(d.get("actionable"), 200))
    fit = f"For {v.biz}, one check now avoids a scramble{' in the week of ' + due if due else ' later'}"
    facts = join(f"compliance {'deadline ' + due if due else 'alert'}: {plain_dates(text(d.get('title'), 170))}", plain_dates(text(d.get("summary"), 320)), f"What to do: {move}" if move else "", fit, cite(d))
    return draft(facts, "a 4-line audit checklist from this circular", f"Here's the checklist: 1) Read the source: {plain_dates(text(d.get('source'), 120)) or 'the circular'}. 2) {end(move or 'List what is affected')} 3) Note gaps, owner and date for each. 4) File the evidence{' before ' + due if due else ''}. Please confirm the final wording against the official circular.", "4-line audit checklist", "share an audit checklist", by=((f"now and close it well before {due}", f"{due} se pehle nipta dene ke liye abhi") if due else ("now and get it checked this week", "Isi week check karne ke liye abhi")))


def cde(v):
    d = digest_item(v.cat, v.p) or (find_digest(v.cat, kinds=("cde",)) if v.p.get("placeholder") else {})
    if not d: return None
    when = f"{short_date(d.get('date'))}" + (f", {clock(d.get('date'))}" if "T" in text(d.get("date")) else ""); credits = number(v.p.get("credits") or d.get("credits"))
    facts = join(f"{credits + ' CDE credits' if credits else 'a training session'}{' on ' + when if when else ''}: {text(d.get('title'), 150)}", text(d.get("summary"), 240), text(d.get("actionable"), 120) or human(v.p.get("fee")),
                 f"Useful for {v.biz} if a scanner or workflow upgrade is on your list this year — you'd hear the ROI case before a sales rep's version" if "roi" in text(d.get("summary"), 400).lower() else "", cite(d))
    return draft(facts, "a calendar note and 3 questions to ask the speaker", f"Calendar note: {text(d.get('title'), 150)}{' — ' + when if when else ''}. Questions to ask: 1) What did it cost to run in year one, all-in? 2) How many cases a month before it paid back? 3) What would you skip for a practice my size? Registration is with {text(d.get('source'), 90) or 'the organiser'}.", "calendar note aur speaker ke liye 3 sawaal", "share a calendar note and speaker questions")


def supply(v):
    d = digest_item(v.cat, v.p); batches = [text(str(x)) for x in v.p.get("affected_batches") or []]; molecule = human(v.p.get("molecule"))
    if not d and not batches: return None
    maker = text(v.p.get("manufacturer")); where = f"{v.biz}{', ' + v.loc if v.loc else ''}"
    detail = [x for x in re.split(r"(?<=[.])\s+", text(d.get("summary"), 300)) if not (batches and "numbers in alert" in x)]
    if batches and "sub-potency" in text(d.get("summary")): detail.insert(0, "The issue is sub-potency: the tablets may be weaker than labelled.")
    facts = join(f"urgent for {where}: {molecule or text(d.get('title'), 150)} recall{', batches ' + ' and '.join(batches) if batches else ''}{' by ' + maker if maker else ''}", " ".join(detail),
                 "Check repeat-refill packs first, because regular customers are the ones most likely to be handed these next" if num(v.agg.get("chronic_rx_count")) else "Check the shelf before the next pack is handed over", cite(d))
    return draft(facts, "the shelf-check steps and a customer replacement note", f"Shelf check: 1) Match {molecule or 'pack'} batch numbers against {', '.join(batches) or 'the alert'}. 2) Quarantine matches for pharmacist review. 3) Log quantity and return through your distributor. Customer note: “{v.biz} here. A batch of your {molecule or 'medicine'} has been recalled by the manufacturer. Please don't stop your medicine; bring the strip and we'll check the batch and arrange a replacement.”", "shelf-check steps aur customer replacement note", "share recall steps and a customer note", by=("now, before the next refill goes out", "Agla refill nikalne se pehle, abhi"))


def pick_metric(v, sign):
    """Use the trigger's metric; for a bare signal use the snapshot's own strongest matching move."""
    metric, delta = human(v.p.get("metric")), num(v.p.get("delta_pct"))
    if metric and delta is not None: return metric, delta, text(v.p.get("window"))
    moves = [(k[:-4], num(x)) for k, x in v.delta.items() if k.endswith("_pct") and num(x) and num(x) * sign > 0]
    return (*max(moves, key=lambda x: abs(x[1])), "7d") if moves else ("", None, "")


def span(window): return "this week" if window in ("7d", "") else f"in the last {window[:-1]} days" if re.fullmatch(r"\d+d", window) else f"over {window}"


def dip(v):
    metric, delta, window = pick_metric(v, -1); base = number(v.p.get("vs_baseline"))
    lead = f"{metric} to {v.biz} are down {percent(abs(delta))} {span(window)}" + (f" against your usual {base}" if base else "") if metric else f"{v.biz} has been flagged for a dip; {v.ctr_gap()}"
    if v.unverified: fix, thing = f"Your Google profile{' in ' + v.loc if v.loc else ''} is still unverified, so step 1 is verifying it, before any ad or discount", "a 3-step recovery plan, verification first"
    elif v.bad: fix, thing = f"Clue from your own reviews{' in ' + v.loc if v.loc else ''}: people mention “{human(v.bad['theme'])}”. Step 1 is fixing exactly that{', starting with who answers calls at peak hours' if re.search('phone|call', human(v.bad['theme'])) else ' before spending on promotion'}", "a 3-step recovery plan"
    elif not v.offer: fix, thing = f"You also have no live offer{' for people searching in ' + v.loc if v.loc else ''}, so step 1 is one service with a clear price that people can call about", "a 3-step recovery plan"
    else: fix, thing = f"{v.offer} is your strongest reason to call, so step 1 is making it the first thing people{' in ' + v.loc if v.loc else ''} see", "a 3-step recovery plan"
    when = f"Do it today, then check on day 7 whether {metric or 'calls'} are climbing back{' towards ' + base if base else ''}"
    gap = v.ctr_gap() if metric and "vs" in v.ctr_gap() else ""
    first = "Verify the profile through the method Google offers" if v.unverified else f"Address {human(v.bad['theme'])}" if v.bad else "Check phone number, hours and top photo"
    return draft(join(lead, v.diagnosis(), "" if v.diagnosis() and v.bad and not v.unverified else gap, fix, when), thing, f"Here's the plan. Day 1: {first}. Day 2: post {v.offer or 'one real service with its price'} with a call button. Day 7: compare {metric or 'calls'} with this week; if it hasn't moved, we change the photo and headline next. Start with day 1 and tell me when it's done.", "3-step recovery plan", "share a recovery plan", by=("now and start step 1 today", "Step 1 aaj hi shuru karne ke liye"))


def spike(v):
    metric, delta, window = pick_metric(v, 1); driver = human(v.p.get("likely_driver")); base = number(v.p.get("vs_baseline"))
    if not metric: lead = f"{v.biz} was flagged for a pickup: {number(v.perf.get('views'))} views and {number(v.perf.get('calls'))} calls in 30 days" if v.perf.get("views") and v.perf.get("calls") else v.ctr_gap()
    else: lead = f"{metric} to {v.biz} are up {percent(delta)} {span(window)}" + (f" on a base of {base}" if base else "") + (f", and your {driver} looks like the reason" if driver else "")
    t2p, peer = num(v.agg.get("trial_to_paid_pct")), num(v.peer.get("trial_to_paid_pct"))
    edge = f"Your records show {percent(t2p)} of trials become members, against a {percent(peer)} gym benchmark, so roughly every {max(2, round(1 / t2p))} trials you book from these calls is a new member" if t2p and peer and t2p > peer else v.praise() or v.ctr_gap()
    timing = f"Interest fades in days, so the follow-up should go out this week{' with ' + v.offer if v.offer else ''}"
    topic = driver.removesuffix(" post") if driver else ""
    return draft(join(lead, edge, timing), f"a follow-up {topic + ' ' if topic else ''}post", v.post_draft(f"You asked about {topic} — here's how to start." if topic else f"Thanks for the calls this week, {v.loc or v.city}!"), action="share a follow-up post while interest is high", by=("now, while the interest is fresh", "Interest abhi fresh hai, toh abhi"))


def seasonal_dip(v):
    metric, delta, window = pick_metric(v, -1); d = find_digest(v.cat, r"window|season", ("seasonal",))
    if not metric: return dip(v)
    members = num(v.agg.get("total_active_members"))
    lead = f"{metric} are down {percent(abs(delta))} {span(window)}, but don't panic-spend: " + ("this is the usual seasonal lull" + (f", and {v.ctr_gap()}, so {v.biz}{' in ' + v.loc if v.loc else ''} itself is healthy" if "beats" in v.ctr_gap() else f", not a problem with {v.biz}") if v.p.get("is_expected_seasonal") else "check the season before changing anything")
    stake = f"What pays now is keeping the {v.people} you have" + (f": {number(members)} of them" if members else "") + f". Step 1 this week: message everyone who hasn't come in for 7 days, before a missed week becomes a cancelled membership" if v.slug == "gyms" else f"What pays now is keeping the {v.people} you already have, so start with those you haven't seen this month"
    advice = f"What the season calls for: {text(d.get('actionable'), 140)} (source: {text(d.get('source'), 60)})" if d else ""
    return draft(join(lead, advice, stake), f"a 4-week attendance challenge for your {v.people}" if v.slug == "gyms" else f"a stay-in-touch message for your {v.people}",
                 f"Here's the draft: “{v.biz} summer challenge: 12 visits in 4 weeks. Tick each visit at the front desk; finishers go on our wall. Starts Monday — reply IN to join.” Send it to current {v.people} first; edit the target if 12 is too steep.", action="share a retention message", by=("now and start with this week's absentees", "Isi week se shuru karne ke liye abhi"))


def renewal(v):
    days = number(v.p.get("days_remaining", v.sub.get("days_remaining"))); amount = number(v.p.get("renewal_amount")); plan = text(v.p.get("plan") or v.sub.get("plan"))
    expired = number(v.sub.get("days_since_expiry"))
    lead = f"your {plan} plan expired {expired} days ago" if expired and v.sub.get("status") == "expired" else f"your {plan} plan has {days} days left" + (f" and renewal is ₹{amount}" if amount else "") if days else f"your {plan or 'current'} plan is up for renewal"
    c, views, calls = num(v.delta.get("calls_pct")), number(v.perf.get("views")), number(v.perf.get("calls"))
    honest = f"Before you pay, the honest picture: {v.biz} got {calls} calls from {views} views in 30 days" + (f", {'down' if c < 0 else 'up'} {percent(abs(c))} this week" if c else "") + (f", while similar {v.slug} average {number(v.peer.get('avg_calls_30d'))}" if v.peer_calls() else "") if views and calls else ""
    fixes = [x for x, on in (("verify your Google profile", v.unverified), ("put up one live offer (you have none)", not v.offer)) if on]
    fix = f"Two things are holding it back and both are free: {fixes[0]} and {fixes[1]}" if len(fixes) == 2 else f"One free fix comes first: {fixes[0]}" if fixes else cap(v.ctr_gap())
    return draft(join(lead, honest, fix, f"{days} days is enough to do both and see the effect before you decide" if fixes and (num(v.p.get("days_remaining", v.sub.get("days_remaining"))) or 0) >= 7 else ""), "a one-page fix-first plan so the renewal earns its cost", f"Here's the page. Now: {calls or '?'} calls, {views or '?'} views in 30 days. Week 1: {fixes[0] if fixes else 'refresh photos and hours'}. Week 2: {fixes[1] if len(fixes) > 1 else 'post ' + (v.offer or 'one service with its price')}. Then compare calls{' against ₹' + amount if amount else ''} and decide. You renew only if the numbers make sense.", "renewal se pehle ka one-page fix plan", "share a fix-first renewal plan", by=((f"now and use the {days} days you have left", f"{days} din bache hain, toh abhi") if days and not (expired and v.sub.get("status") == "expired") else ("now and decide with the numbers in front of you", "Numbers dekh kar decide karne ke liye")))


def winback(v):
    days, drop, lapsed = number(v.p.get("days_since_expiry")), num(v.p.get("perf_dip_pct")), number(v.p.get("lapsed_customers_added_since_expiry"))
    total = next((number(x) for k, x in v.agg.items() if k.startswith("lapsed") and num(x)), ""); d = find_digest(v.cat, r"season|window", ("seasonal",))
    lead = f"in the {days} days since your plan ended, performance at {v.biz} has dropped {percent(abs(drop))}" + (f" and {lapsed} more {v.people} went quiet" if lapsed else "") if days and drop else f"{v.biz}'s plan has ended and {v.ctr_gap()}"
    pool = f"Your records show {total} lapsed {v.people} in all. They already know you in {v.loc or v.city}, so they're far easier to bring back than strangers" if total else ""
    timing = f"Good timing too: {text(d.get('title'), 130)} ({text(d.get('source'), 60)})" if d else ""
    return draft(join(lead, pool, timing, "Every quiet week makes them harder to win back"), f"a 2-line comeback message for your opted-in {v.people} (no renewal needed to see it)", f"Here's the message: “Hi {{name}}, {v.biz} here. It's been a while and we'd love to see you again. Reply with a day that suits you and we'll keep a slot.” Send it only to {v.people} who opted in, about 20 at a time so you can answer every reply.", f"opted-in {v.people} ke liye 2-line comeback message", "share a comeback message", by=("now and send the first 20 this week", "Isi week pehle 20 bhejne ke liye"))


def festival(v):
    name, date, days = human(v.p.get("festival")), v.p.get("date"), num(v.p.get("days_until")); note = beat_for(v.cat, date)
    if not name: note = note or next((text(b.get("note")) for b in v.cat.get("seasonal_beats") or [] if re.search("festiv|wedding|diwali", text(obj(b).get("note")).lower())), "")
    if not name and not note: return None
    far = days is not None and days > 45
    lead = f"{name} is on {short_date(date)}{', ' + number(days) + ' days away' if days is not None else ''}" if name else f"festive planning for {v.biz}"
    demand = (f"That falls in the {note.split(' — ')[0]} for {v.slug}" if name else f"What to plan around: {note}") if note else ""
    priced = sorted((o for o in v.offers if price(o)), key=price)
    pick = priced[-1] if priced else v.offer
    if far: judge = f"No promo needed today, just one decision: what {v.biz} leads with. " + (f"My pick is {pick}, not {priced[0]}: slots fill anyway in a peak window, so fill them with the higher-value service" if len(priced) > 1 and price(pick) > price(priced[0]) else f"My pick is {pick}, since it's already live" if pick else "Pick the one service you'd like to be booked out for")
    else: judge = f"{v.biz} should have its post up this week, while people in {v.loc or v.city} are still deciding" + (f"; {v.offer} is ready to lead with" if v.offer else "")
    calls, peers = num(v.perf.get("calls")), num(v.peer.get("avg_calls_30d"))
    edge = f"You already get {number(calls)} calls a month against a {v.slug} benchmark of {number(peers)}, so the risk{' in ' + v.loc if v.loc else ''} isn't demand, it's running out of slots" if calls and peers and calls > peers else v.ctr_gap(); when = f"by {short_date((parse_iso(date) - timedelta(weeks=6)).isoformat())}" if parse_iso(date) else "6 weeks before the festival"
    if far: return draft(join(lead, demand, judge, edge, f"Decide now and the post goes up {when}, before other {v.slug} start theirs" if parse_iso(date) else ""), f"a 3-date {name or 'festive'} calendar", f"Here's the calendar. 1) {cap(when)}: publish the {pick or 'lead service'} post. 2) 3 weeks before: message opted-in regulars first. 3) 1 week before: post last available slots. Confirm staff and capacity before date 1.", action="share a simple festive calendar", by=("now and this is off your list today", "Yeh kaam aaj hi nipta dene ke liye"))
    return draft(join(lead, demand, judge, edge), f"the {name or 'festive'} post", v.post_draft(f"{name or 'Festive season'} at {v.biz}."), action="share a festive post")


def match(v):
    name, venue, at = text(v.p.get("match")), text(v.p.get("venue")), clock(v.p.get("match_time_iso")); d = find_digest(v.cat, r"\bipl\b"); weeknight = v.p.get("is_weeknight")
    if not name: return None
    start = parse_iso(v.p.get("match_time_iso")); early = clock((start - timedelta(hours=1)).isoformat()) if start else ""
    lead = ("tonight could be quiet in your dining room and busy on delivery: " if weeknight is False else "tonight can be a full house: " if weeknight else "") + f"{name} starts {at + ' ' if at else ''}today{' at ' + venue if venue else ''}"
    data = f"{' '.join(re.split(r'(?<=[.])\s+', text(d.get('summary'), 260))[:2]).rstrip('.')} ({text(d.get('source'), 60)})" if d else ""
    offer_days = re.search(r"\((mon|tue|wed|thu|fri|sat|sun)[^)]*\)", v.offer.lower()) if v.offer else None
    if weeknight is False:
        call = f"So my advice for {v.biz}: skip the dine-in promo tonight and push delivery{' across ' + v.loc if v.loc else ''} before the first ball."
        if offer_days: call += f" Keep {v.offer} for its own days."
        elif v.offer: call += f" Lead with {v.offer}."
        thing = "tonight's match-night delivery post"
    else:
        call = f"So tonight is worth a push for {v.biz}{' in ' + v.loc if v.loc else ''}: {'lead with ' + v.offer if v.offer and not offer_days else 'lead with your best sharing dish'} an hour before the first ball."
        thing = "tonight's match-night post"
    lead_line = f"{name} tonight{', ' + at if at else ''}. You watch, we cook." 
    step = f"Here's the post: “{lead_line} {'' if offer_days or not v.offer else v.offer + '. '}Order before the first ball from {v.biz}{', ' + v.loc if v.loc else ''}.” Best time to post: about an hour before the match. Check rider capacity first."
    if offer_days: step += f" {v.offer} stays unchanged on its own days."
    return draft(join(lead, data, call, v.reach(f"get the post up by {early} so those people see it before ordering") if early else ""), thing, step, "aaj ka match-night post", "share a match-night post", by=((f"now so it can go up by {early}", f"{early} tak post karne ke liye abhi") if early else ("now so it can go up in time", "Time par post karne ke liye abhi")))


def seasonal(v):
    up, down = [], []
    for raw in v.p.get("trends") or []:
        hit = re.fullmatch(r"(.+?)(?:_demand)?_([+-]\d+)", text(str(raw)))
        if hit: (up if hit[2][0] == "+" else down).append((human(hit[1]), hit[2].replace("-", "−") + "%"))
    if not up and not down: return None
    d = find_digest(v.cat, re.split(r"[_ ]", text(v.p.get("season")).lower())[0] or "season", ("seasonal",)); season = re.split(r"[_ ]", text(v.p.get("season")))[0]
    lead = f"{season or 'seasonal'} demand has shifted for {v.slug}: " + ", ".join(f"{a} {b}" for a, b in up) + (f", while {', '.join(f'{a} is {b}' for a, b in down)}" if down else "")
    move = f"This week's move for {v.biz}: {text(d.get('actionable'), 140)}" if d else f"This week's move for {v.biz}: give {up[0][0]} the counter space" if up else ""
    offer = f"Pair it with your {v.offer} so nearby homes{' in ' + v.loc if v.loc else ''} order instead of stepping out" if "deliver" in v.offer.lower() else f"You already have {v.offer} to pull people in" if v.offer else ""
    items = ", ".join(a for a, _ in up) or "seasonal items"
    return draft(join(lead, move, offer, cite(d), v.reach(f"this week it should say you stock {up[0][0]}") if up else ""), "a shelf plan and a 2-line customer message", f"Shelf plan: counter — {items}; back shelf — {', '.join(a for a, _ in down) or 'slow movers'}. Check stock for 2 weeks of the counter items first. Customer message: “{cap(season) or 'Season'} essentials ({items}) are in stock at {v.biz}{', ' + v.loc if v.loc else ''}.{' ' + v.offer + '.' if v.offer else ''}” Edit anything that isn't in stock.", "shelf plan aur 2-line customer message", "share a shelf plan and customer message", by=("now and set the shelf before the weekend", "Weekend se pehle shelf set karne ke liye abhi"))


def feedback(v):
    r = v.p if v.p.get("theme") else v.bad; theme, count = human(r.get("theme")), number(r.get("occurrences_30d")); quote = text(r.get("common_quote"), 100)
    if not theme:  # flagged without detail: say so and ask, never guess a complaint
        return Draft(join(f"a new pattern has been flagged in {v.biz}'s reviews, but the alert doesn't say what it is", f"You hear {v.people} in {v.loc or v.city} first-hand, so you'll know faster than any dashboard"),
                     "What have they mentioned most this week: waiting, price or service? Reply in one word and I'll draft the public reply and a fix check.", "Is week sabse zyada kya sunne ko mila: waiting, price ya service? Ek word reply kijiye, main public reply aur fix check draft kar doongi.",
                     f"Here's the reply to adapt: “Thank you for telling us, and sorry about this. We're looking into it and would like to do better next time. — {v.biz}” Track the issue for 3 busy days and fix the worst hour first.", "ask which complaint is behind the alert", "open_ended")
    theme = {"delivery late": "late delivery"}.get(theme, theme)
    lead = f"{count + ' ' if count else ''}reviews {'in the last 30 days ' if count else ''}mention {theme}" + (f", and it's {text(v.p['trend'])}" if v.p.get("trend") else "") + (f". One says “{quote}”" if quote else "")
    orders = number(v.agg.get("delivery_orders_30d"))
    scale = f"It's still a small share of your deliveries, so fixing it now stops it from becoming what {v.biz} is known for{' in ' + v.loc if v.loc else ''}" if orders and "deliver" in theme else f"Caught this early, it's a quick fix before it shapes how {v.loc or v.city} sees {v.biz}"
    contrast = f"The good news: other reviews praise your {human(v.good['theme'])}, so the product isn't the problem, the {'handoff' if 'deliver' in theme else 'experience around it'} is" if v.good else ""
    check = "note order-in, food-ready and rider-out times for tonight's orders; the biggest gap is your fix" if "deliver" in theme else f"track {theme} for 3 busy days and fix the worst hour first"
    return draft(join(lead, contrast, scale, ("First check tonight: minutes between food-ready and rider pickup. " if "deliver" in theme else "") + "New customers read reviews before they choose"), "a reply to those reviews and a one-shift check to find the delay" if "deliver" in theme else "a reply to those reviews and a 3-day fix check", f"Here's the reply: “Thank you for telling us, and sorry about this. We're checking exactly where it went wrong and would like to do better next time. — {v.biz}” The check: {check}.", "review reply aur ek chhota fix check", "share a review reply and operational check", by=("now and answer them today", "Aaj hi jawab dene ke liye abhi"))


def milestone(v):
    metric, now, goal = human(v.p.get("metric")), num(v.p.get("value_now")), num(v.p.get("milestone_value")); label = "Google reviews" if metric == "review count" else metric
    peer = num(v.peer.get("avg_review_count")) if metric == "review count" else None
    if now is None or goal is None or not metric:
        if not (v.perf.get("views") and v.perf.get("calls")): return None
        lead = f"{v.biz} just hit a milestone; the last 30 days brought {number(v.perf['views'])} views and {number(v.perf['calls'])} calls"
        return draft(join(lead, v.ctr_gap(), v.praise(), "a thank-you post now gives past customers an easy reason to come back"), "a short thank-you post", v.post_draft(f"Thank you, {v.loc or v.city}, for choosing {v.biz}."), action="share a thank-you post")
    lead = f"{v.biz} is {number(goal - now)} away from {number(goal)} {label} (you're at {number(now)})" if goal > now else f"{v.biz} just crossed {number(goal)} {label}"
    compare = f"The average for similar {v.slug} is {number(peer)}, so {number(goal)} puts you past them, and people choosing between two places{' in ' + v.loc if v.loc else ''} notice that number" if peer and goal > peer else ""
    who = f"Easiest ask: guests who already praise your {human(v.good['theme'])} — catch them while the meal is fresh" if v.good and v.slug == "restaurants" else f"Best people to ask: happy {v.people} who mention your {human(v.good['theme'])}" if v.good else ""
    return draft(join(lead, compare, who, f"That's one {v.people[:-1]} a day for {number(goal - now)} days" if 1 < goal - now <= 14 else ""), f"a 1-line review request for this week's {v.people}", f"Here it is, for the bill or WhatsApp: “Enjoyed {human(v.good['theme']) if v.good else 'your visit'} at {v.biz}? An honest Google review helps neighbours{' in ' + v.loc if v.loc else ''} find us.” Ask everyone, not only happy {v.people}, and offer nothing in return; Google removes incentivised reviews.", f"is week ke {v.people} ke liye 1-line review request", "share a review request", by=(f"now and start with today's {v.people}", "Aaj se hi shuru karne ke liye"))


def planning(v):
    topic = human(v.p.get("intent_topic")); lower = topic.lower(); base = price(v.offer); thread = last_thread(v.m)
    lines = []; when = "Post it this week, while people are still planning"
    if re.search(r"bulk|corporate|cater|party", lower):
        item = re.sub(r"\s*@.*", "", v.offer) or "your set menu"
        if base: lines = [f"10+ plates at ₹{round(base * .95)} (5% off your ₹{base})", f"25+ at ₹{round(base * .9)} (10% off)", f"50+ at ₹{round(base * .85)} (15% off)"]
        plan = f"{item} for offices{' around ' + v.loc if v.loc else ''}" + (f": {', '.join(lines)}" if lines else "") + ". Orders by 5pm the day before, one delivery slot at lunch"
        when = f"Offices{' in ' + v.loc if v.loc else ''} fix next week's lunches early, so send it before the weekend"
        thing, hi, note = "the 3-line WhatsApp for office admins", "office admins ke liye 3-line WhatsApp", "These tiers are my suggestion; adjust them to your margin."
        step = f"Here it is: “Hi, {v.biz}{' in ' + v.loc if v.loc else ''} now does {item} for teams of 10+.{' From ₹' + str(round(base * .85)) + ' a plate at 50+.' if base else ''} Order by 5pm for next-day lunch — shall we send a tasting plate?” Confirm the prices suit your margin, then start with 5 nearby offices."
    elif re.search(r"camp|class|program|kids|workshop|batch|course", lower):
        plan = ("Building on the outline from our last chat: " if thread else "") + (re.sub(r"^(suggest|i suggest|we suggest)\s+", "", thread, flags=re.I) if thread else "4 weeks, 3 short classes a week, one age group per batch") + ". Keep week 1 for basics and end week 4 with a small show for families"
        if v.good: note = f"Lead with your {human(v.good['theme'])}, which your reviews already praise" + (" and parents check first." if "kid" in lower else ".")
        else: note = "Keep the first batch small so quality carries the word of mouth."
        if "kid" in lower: when = f"Families{' in ' + v.loc if v.loc else ''} fill summer batches early, so post it this week" + (f"; {v.offer} gives them an easy first step" if v.offer else "")
        thing, hi = "the Google post and a WhatsApp note" + (" for parents" if "kid" in lower else ""), "Google post aur WhatsApp note"
        step = f"Here's the post: “New at {v.biz}{', ' + v.loc if v.loc else ''}: {end(cap(topic))} Small batches, limited places. Message us for dates and to book a trial.” Before it goes live, confirm dates, fee and batch size; for children, collect a parent's consent and any health notes."
    else:
        plan = f"{topic or 'your idea'}: pick one audience, one price and one start date; pilot for 2 weeks; keep it only if enquiries beat your usual week"; note = f"{thread}." if thread else (f"{v.offer} can anchor it." if v.offer else "")
        thing, hi = "the announcement post", "announcement post"; step = v.post_draft(f"New at {v.biz}: {topic or 'something you asked for'}.")
    return draft(join(f"here's a starter plan for your {topic or 'idea'}, ready to edit", cap(plan), note, when), thing, step, hi, "deliver a starter plan and offer the announcement copy", by=("now and send it this week", "Isi week bhejne ke liye abhi"))


def competitor(v):
    name, dist, theirs, opened = text(v.p.get("competitor_name")), number(v.p.get("distance_km")), text(v.p.get("their_offer")), short_date(v.p.get("opened_date"))
    lead = f"{name} opened {dist + ' km away ' if dist else 'nearby '}{'on ' + opened if opened else 'recently'}" + (f" with {theirs}" if theirs else "") if name else f"a new {v.slug.rstrip('s') if v.slug != 'pharmacies' else 'pharmacy'} listing has come up near {v.loc or v.city}"
    a, b = price(v.offer), price(theirs); same = a and b and v.offer.split("@")[0].strip().lower() == theirs.split("@")[0].strip().lower()
    if same and a > b: view = f"Yours is ₹{a}, but I wouldn't match a ₹{a - b} gap: a price war is the one fight a new place can afford"
    elif v.offer: view = f"You have {v.offer} live, so there's no need to react on price"
    else: view = f"I wouldn't answer with a discount{', though having no live offer makes ' + v.biz + ' easy to skip' if not v.offer else ''}"
    edge = f"What they can't copy yet: {v.praise()}" if v.good else cap(v.ctr_gap())
    strength = human(v.good["theme"]) if v.good else "what regulars come back for"
    quote = text(v.good.get("common_quote"), 90) if v.good else ""
    return draft(join(lead, view, edge, f"People{' in ' + v.loc if v.loc else ''} compare most while a place is new. Your post makes sure the next person comparing sees your {human(v.good['theme']) if v.good else 'strengths'} first{', not a ' + chr(8377) + str(b) + ' tag' if b else ''}"), f"a Google post for {v.biz} that leads with {'that' if v.good else 'your strengths, not price'}", v.post_draft(f"{('Our ' + v.people + ' say: ' + quote + '.') if quote else 'Known for ' + strength + ' in ' + (v.loc or v.city) + '.'}"), f"{'isi strength' if v.good else 'aapki strengths'} par Google post", "share a strengths-first post", by=("now to have it up this week", "Isi week post karne ke liye abhi"))


def verify(v):
    if not v.unverified and v.p.get("verified") is not False: return None
    views, calls, lift = number(v.perf.get("views")), number(v.perf.get("calls")), num(v.p.get("estimated_uplift_pct")); path = human(v.p.get("verification_path")).replace("postcard or phone call", "a phone call or a postcard")
    lead = f"{v.biz}{' in ' + v.loc if v.loc else ''} still shows as unverified on Google"
    extra = round((num(v.perf.get("calls")) or 0) * lift) if lift else 0
    stake = (f"You're getting {views} views but only {calls} calls a month" + (f", while similar {v.slug} average {number(v.peer.get('avg_calls_30d'))}" if v.peer_calls() else "") if views and calls else "") + (f". Verifying is estimated to add about {percent(lift)}" + (f", roughly {extra} extra calls you're missing every month" if extra else "") if lift else "")
    trust = "For a pharmacy, that missing tick is a trust question before anyone asks for a medicine" if v.slug == "pharmacies" else "Until then, anyone can suggest edits and you can't fully control hours or posts"
    return draft(join(lead, stake, trust, f"It takes {path}" if path else ""), "the exact steps, about 5 minutes on your phone", f"Here are the steps: 1) Open Google Maps, tap your photo, then Your Business Profile. 2) Tap Get verified and choose {path or 'the method Google offers'}. 3) Enter the code when it arrives. Only you can do this part. Message me once the code is in and I'll have your first post draft ready.", "5-minute verification steps", "share verification steps", by=("now and finish it today", "Aaj hi khatam karne ke liye"))


def dormant(v):
    days = number(v.p.get("days_since_last_merchant_message")); c = num(v.delta.get("calls_pct")); topic = human(v.p.get("last_topic"))
    lead = f"it's been {days + ' days' if days else 'a while'} since we last spoke{' (about ' + topic + ')' if topic else ''}, so no pitch today — just one thing I noticed"
    issue = f"calls to {v.biz} are {'down' if c < 0 else 'up'} {percent(abs(c))} this week, and {v.ctr_gap()}" if c and v.ctr_gap() else v.ctr_gap()
    d = find_digest(v.cat, r"gbp description", ("trend",))
    if not issue: return None
    if d: tip, thing, step = f"A free fix to try: {text(d.get('title'), 130)} ({text(d.get('source'), 60)})", "the exact line for your Google description", (f"Here's the line to paste: “{v.biz}{', ' + v.loc if v.loc else ''}. Walk-in available on weekday afternoons.” Use it only if it's true for you, then compare calls after 7 days." if "walk-in" in text(d.get("title")).lower() else f"Here's the change: {end(text(d.get('actionable'), 140))} Open the description with “{v.biz}{', ' + v.loc if v.loc else ''}” and your main service, then compare calls after 7 days.")
    else: tip, thing, step = (f"The quickest lever is {v.offer} placed first on your listing" if v.offer else "The quickest lever is one live offer with a clear price"), f"a {v.post}", v.post_draft(f"This week at {v.biz}.")
    return draft(join(lead, issue, tip), thing, step, "Google description ki exact line" if d else None, "share one free listing fix", by=("now, it's a 2-minute job", "2 minute ka kaam hai, abhi"))


def curious(v):
    trends = [x for x in v.cat.get("trend_signals") or [] if isinstance(x, dict) and num(x.get("delta_yoy")) and text(x.get("query"))]
    quote = text(v.good.get("common_quote")).lower() if v.good else ""
    trends.sort(key=lambda x: (not any(w in quote for w in text(x["query"]).lower().split() if len(w) > 4), -x["delta_yoy"]))
    guess = re.sub(r"\s+(near me|price|cost|delhi|mumbai|bangalore|hyderabad|chennai|pune)$", "", text(trends[0]["query"])) if trends else ""
    known = " ".join(v.offers).lower(); fresh = guess and not any(w in known for w in guess.lower().split() if len(w) > 3)
    calls, views = number(v.perf.get("calls")), number(v.perf.get("views")); live = " and ".join(v.offers[:2])
    pulled = f"{v.biz} got {calls} calls from {views} views in the last 30 days" + (f", with {live} live" if live else ", with no live offer to steer them") if calls and views else ""
    seen = quote and any(w in quote for w in guess.lower().split() if len(w) > 3)
    why = f"My hunch: {guess}{', which your reviews mention too' if seen else ''}, and it isn't on your offer list yet" if fresh else f"My hunch: {guess}" if guess else ""
    ask = "Am I right, or is it something else? Just reply with the service name; I'll turn it into a Google post and a ready price reply for you to approve."
    hi = "Sahi hai, ya kuch aur? Bas service ka naam reply kijiye; main usse Google post aur ready price reply bana doongi, aap approve karenge."
    return Draft(join(pulled, f"What are {v.people} in {v.loc or v.city} asking for most this week?" if pulled else f"quick question: what are {v.people} in {v.loc or v.city} asking for most this week?", why), ask, hi, f"Here's the outline for whichever service you name: “Asked for most this week at {v.biz}: {{service}}. Message us for price and slots.” Reply with the service and its price and I'll finish it.", "learn the most-asked service", "open_ended")


def weather(v):
    temp = number(v.p.get("temp_c") or v.p.get("temperature_c") or v.p.get("max_temp_c")); city = text(v.p.get("city")) or v.city; day = short_date(v.p.get("date"))
    label = human(v.kind.replace("weather_", ""))
    lead = f"{label} alert for {city}{': ' + temp + '°C' if temp else ''}{' on ' + day if day else ''}"
    move = {"restaurants": f"In that heat people skip the walk to lunch and order in, so push delivery{' in ' + v.loc if v.loc else ''} from 11am",
            "pharmacies": "ORS and sunscreen belong at the counter today, and older customers will prefer delivery", "gyms": "Move outdoor or midday sessions to early morning and remind members to hydrate",
            "salons": "Midday walk-ins usually thin out, so steer clients to morning and evening slots", "dentists": "Expect midday no-shows; offer patients morning or evening slots now"}.get(v.slug, "Plan the day around the cooler hours")
    return draft(join(lead, move, f"Lead with {v.offer}: it's already live and needs no new discount" if v.offer else "", v.reach(f"today the first thing people see at {v.biz} should be relief from the heat")), "a 2-line post for it", v.post_draft(f"{city} is at {temp + '°C' if temp else 'its hottest'} — stay in, we'll take care of you."), action="share a weather-timed post")


def trend(v):
    query, delta, city = text(v.p.get("query") or v.p.get("trend")), num(v.p.get("delta_yoy") or v.p.get("delta_pct")), text(v.p.get("city")) or v.city
    if not query or delta is None: return None
    has = v.offer and any(w in v.offer.lower() for w in query.lower().split() if len(w) > 4)
    gap = f"Your {v.offer} already fits, it just needs to be visible" if has else f"I don't see an active offer for it at {v.biz}, so someone else{' in ' + v.loc if v.loc else ''} may be getting those calls"
    return draft(join(f"“{query}” searches{' in ' + city if city else ''} are {'up' if delta > 0 else 'down'} {percent(abs(delta))} year on year", gap, v.ctr_gap()), "a listing line that answers that search", f"Here's the line: “{cap(query)} — ask {v.biz}{', ' + v.loc if v.loc else ''}.” Use it only if you offer this today; if so, add your price or timing after it.", action="share a listing line for a rising search")


def signal(v):
    """Unknown trigger kinds: report the supplied payload plainly, then tie it to this merchant's numbers."""
    facts = [f"{human(k)} {percent(x) if k.endswith('_pct') and num(x) is not None else number(x) or text(x, 90)}" for k, x in v.p.items()
             if k not in ("placeholder", "metric_or_topic", "category", "merchant_id") and not k.endswith("_id") and (number(x) or text(x))][:4]
    headline = text(v.p.get("headline") or v.p.get("title"), 160)
    lead = f"{headline or 'heads-up, ' + human(v.kind)}" + ("" if headline or not facts else f" — {', '.join(facts)}")
    if not facts and not headline and not v.ctr_gap(): return None
    return draft(join(lead, f"for {v.biz}{' in ' + v.loc if v.loc else ''}, {v.ctr_gap()}" if v.ctr_gap() else "", f"{v.offer} is live and can carry a timely post" if v.offer else ""), f"a timely {v.post}", v.post_draft(f"This week at {v.biz}."), action=f"share a timely {v.post}")


COMPOSERS = {"research_digest": research, "category_research_digest_release": research, "regulation_change": regulation, "cde_opportunity": cde, "supply_alert": supply,
             "perf_dip": dip, "perf_spike": spike, "seasonal_perf_dip": seasonal_dip, "renewal_due": renewal, "winback_eligible": winback, "festival_upcoming": festival,
             "ipl_match_today": match, "category_seasonal": seasonal, "review_theme_emerged": feedback, "milestone_reached": milestone, "active_planning_intent": planning,
             "competitor_opened": competitor, "gbp_unverified": verify, "dormant_with_vera": dormant, "curious_ask_due": curious, "scheduled_recurring": curious,
             "category_trend_movement": trend}


def merchant_message(category, merchant, trigger) -> Draft | None:
    v = View(category, merchant, trigger)
    if composer := COMPOSERS.get(v.kind) or (weather if v.kind.startswith("weather") else None): 
        if result := composer(v): return result
    return signal(v)


# --- Customer-facing, sent on the merchant's behalf ---

def customer_message(category, merchant, trigger, customer, lang) -> Draft | None:
    v = View(category, merchant, trigger); p = v.p; rel = obj(customer.get("relationship")); prefs = obj(customer.get("preferences")); hi = lang == "hi-en"
    pref = days_cased(human(prefs.get("preferred_slots"))); last = short_date(rel.get("last_visit")); visits = num(rel.get("visits_total")) or 0
    slots = [text(obj(x).get("label")) for x in p.get("available_slots") or p.get("next_session_options") or [] if text(obj(x).get("label"))][:2]
    if v.kind == "recall_due":
        service = re.sub(r"(\d+) month", r"\1-month", human(p.get("service_due"))); due = short_date(p.get("due_date")); seen = short_date(p.get("last_service_date")) or last
        if not service and not last: return None
        match_word = service.split()[-1].lower() if service else ""
        offer = f"{v.offer} abhi available hai" if hi else f"{v.offer} is available now"
        offer = offer if match_word and match_word in v.offer.lower() else ""
        why = ("Time par recall se chhoti problem chhoti hi rehti hai" if hi else "Regular recalls catch small problems while they are still small") if slots else ""
        if hi: facts = join(f"aapka {service or 'follow-up'} {due + ' ko due hai' if due else 'due hai'}" + (f" (last visit {seen})" if seen else ""), f"{'Aapke ' + pref + ' preference ke hisaab se ' if pref else ''}{len(slots)} slot{'s' if len(slots) > 1 else ''} open {'hain' if len(slots) > 1 else 'hai'}: {' ya '.join(slots)}" if slots else "", offer, why)
        else: facts = join(f"your {service or 'follow-up'} is due{' on ' + due if due else ''}" + (f"; we last saw you on {seen}" if seen else ""), f"{'Keeping your ' + pref + ' preference in mind, ' if pref else ''}{'these slots are' if len(slots) > 1 else 'this slot is'} open: {' or '.join(slots)}" if slots else "", offer, why)
        step = f"Aapki choice {v.biz} front desk ko bata denge, aur woh yahin slot confirm karenge." if hi else f"Noted. We'll pass your choice to the {v.biz} front desk, and they'll confirm the slot with you here."
        if len(slots) == 2: return Draft(facts, f"Reply 1 for {slots[0].split(',')[0]}, 2 for {slots[1].split(',')[0]}, or send a time that suits you.", f"{slots[0].split(',')[0]} ke liye 1, {slots[1].split(',')[0]} ke liye 2 reply karein, ya apna time bata dijiye.", step, "offer the open slots", "multi_choice_slot")
        if slots: return Draft(facts, "Shall we hold it for you? Reply YES, or send a time that suits you better.", "Aapke liye hold kar dein? Reply YES, ya apna time bata dijiye.", step, "offer the open slot")
        return Draft(facts, "Shall we find you a slot this week? Reply YES.", "Is week slot dekh lein? Reply YES.", step, "offer to find a slot")
    if v.kind == "wedding_package_followup":
        date, days, trial, nxt = short_date(p.get("wedding_date")), number(p.get("days_to_wedding")), short_date(p.get("trial_completed")), re.sub(r"(\d+) ?day", r"\1-day", human(p.get("next_step_window_open")))
        if not date: return None
        nxt = re.sub(r"^(.*) (\d+-day)$", r"\2 \1", nxt)
        facts = join(f"{days + ' days to go until your wedding on ' + date if days else 'your wedding on ' + date + ' is getting closer'}, and we loved having you in for your bridal trial{' on ' + trial if trial else ''}", f"Next on your timeline is the {nxt}; planning it early means you get the dates you want before the wedding-season rush" if nxt else "")
        day = pref or "convenient"
        return Draft(facts, f"Shall we keep a {day} slot for a quick planning chat? Reply YES — no payment needed to plan.", f"Ek {day} slot planning chat ke liye rakh dein? Reply YES — abhi koi payment nahi.", f"Lovely! We'll ask the team at {v.biz} to share {day} timings here. Bring any skin allergies or treatments to mention, so the plan suits you.", "offer a planning slot")
    if v.kind in ("customer_lapsed_hard", "customer_lapsed_soft"):
        days = num(p.get("days_since_last_visit")); focus = human(p.get("previous_focus") or prefs.get("training_focus")); months = number(p.get("previous_membership_months"))
        gap = f"about {round(days / 7)} weeks" if days and days >= 14 else f"{number(days)} days" if days else ""
        if not gap and not last: return None
        no_shame = "It happens to most people, no judgement" if v.slug == "gyms" else "We'd love to see you again"
        past = f"You put in {months} months{' towards ' + focus if focus else ''} with us, and that base comes back faster than you'd think" if months and v.slug == "gyms" else f"You've visited us {number(visits)} times{', so we know what you like' if v.slug in ('salons', 'restaurants') else ''}" if visits > 1 else ""
        offer = f"{v.offer} {'are' if 'classes' in v.offer.lower() else 'is'} on right now, an easy way to restart" if v.offer else ""
        facts = join(f"{'it’s been ' + gap + ' since your last visit' if gap else 'we last saw you on ' + last}", no_shame, past, offer)
        if hi: facts = join(f"aapki last visit ko {gap} ho gaye" if gap else f"aap last time {last} ko aaye the", "Aapko phir se dekh kar khushi hogi", f"Aap {number(visits)} baar aa chuke hain, toh shuruaat se samjhane ki zaroorat nahi" if visits > 1 else "", f"{v.offer} abhi chal raha hai" if v.offer else "")
        slot = f"{'an' if pref[:1] in 'aeiou' else 'a'} {pref} slot" if pref else "a slot"
        return Draft(facts, f"Shall we keep {slot} for you this week? Reply YES — no commitment.", f"Is week {pref + ' ' if pref else ''}slot rakh dein? Reply YES — koi commitment nahi.", f"{v.biz} team yahin {pref + ' ' if pref else ''}timings bhejegi, jo theek lage chun lijiye. Reply karne ka koi charge nahi." if hi else f"Great to hear! The {v.biz} team will share {pref + ' ' if pref else ''}timings here and you pick what suits you. Nothing is charged for replying.", "offer an easy return slot")
    if v.kind == "trial_followup":
        when = short_date(p.get("trial_date")) or last; child = re.fullmatch(r"(.+) \(parent: ([^)]+)\)", text(obj(customer.get("identity")).get("name")))
        if not when: return None
        lead = f"thank you for bringing {child[1]} to the {'kids yoga ' if 'yoga' in ' '.join(map(str, rel.get('services_received') or [])) else ''}trial on {when}" if child else f"thank you for joining the trial on {when}"
        edge = f"At this age one fixed weekly slot builds the habit, and families often praise our {human(v.good['theme'])}" if child and v.good else f"{v.praise()}".replace("your reviews keep praising your", "members keep praising our") if v.good else ""
        nxt = f"The next session is {slots[0]}{', a ' + pref + ' like you prefer' if pref and re.search('sat', slots[0].lower()) and 'Saturday' in pref else ''}" if slots else ""
        who = child[1] if child else "you"
        plan = f"Tell us before {slots[0].split(',')[0]} so the instructor can plan for {'one more child' if child else 'you'}" if slots else ""
        price_line = f"If {child[1] if child else 'you'} would like to continue, {v.offer} is live at the studio" if price(v.offer) else ""
        return Draft(join(lead, nxt, edge, price_line, plan), f"Shall we keep a place for {who}? Reply YES, and nothing is charged for replying.", f"{who if child else 'Aap'} ke liye jagah rakh dein? Reply YES.", f"Wonderful! We'll ask {v.biz} to confirm {'the ' + slots[0] + ' session' if slots else 'the next session'} here. Comfortable clothes and a water bottle are enough; please mention any injury or health condition.", "offer the next session")
    if v.kind == "chronic_refill_due":
        meds, out, refill = [human(x) for x in p.get("molecule_list") or []], short_date(p.get("stock_runs_out_iso")), short_date(p.get("last_refill")); names = ", ".join(meds[:-1]) + (" aur " if hi else " and ") + meds[-1] if len(meds) > 1 else "".join(meds)
        if not (out or refill): return None
        senior = obj(customer.get("identity")).get("senior_citizen"); offers = [text(o.get("title")) for o in v.m.get("offers") or [] if isinstance(o, dict) and o.get("status") == "active" and ("senior" not in text(o.get("title")).lower() or senior)]
        home = p.get("delivery_address_saved")
        last_day = parse_iso(p.get("stock_runs_out_iso")); by = short_date((last_day - timedelta(days=1)).isoformat()) if last_day else ""
        safe = (f"{by} tak confirm karenge toh ek bhi dose miss nahi hogi" if hi else f"Confirm by {by} so you don't miss a dose") if by else ""
        if hi: facts = join(f"aapki {names or 'regular'} ki medicines {out + ' ko khatam ho rahi hain' if out else 'ka refill due hai'}" + (f" (last refill {refill})" if refill else ""), f"Aapke liye active: {' aur '.join(offers)}" if offers else "", f"{cap(pref) + ' ' if pref else 'Delivery '}saved address par ho sakti hai, bahar aane ki zaroorat nahi" if home else "", safe)
        else: facts = join(f"your {names or 'regular medicines'} {'run out on ' + out if out else 'are due for a refill'}" + (f" (last refill {refill})" if refill else ""), f"Active for you: {' and '.join(offers)}" if offers else "", "We can deliver to your saved address, so no trip needed" if home else "", safe)
        return Draft(facts, "Shall our pharmacist get the same refill ready? Reply YES, or tell us if your doctor changed anything.", "Same refill ready karwa dein? Reply YES, ya doctor ne dose badli ho toh bata dijiye.", f"{v.biz} ke pharmacist aapke prescription se stock check karke total aur delivery time yahin confirm karenge. Tab tak medicines doctor ke bataye anusaar lete rahiye." if hi else f"Thank you. We'll ask the pharmacist at {v.biz} to check stock against your prescription and confirm the total and delivery time here. Please continue your medicines as your doctor advised.", "offer to prepare the refill")
    if v.kind == "appointment_tomorrow":
        at = p.get("appointment_time_iso") or p.get("appointment_date"); day = short_date(at); service = human(p.get("service"))
        facts = join(f"a reminder of your {service + ' ' if service else ''}appointment {'on ' + day if day else 'tomorrow'}{' at ' + clock(at) if at and 'T' in text(at) else ''}{' in ' + v.loc if v.loc else ''}")
        return Draft(facts, "Reply YES to confirm, or send a time that suits you better.", "Confirm karne ke liye YES reply karein, ya apna time bata dijiye.", f"Thank you, we'll let the {v.biz} team know you're coming.", "confirm the appointment")
    return Draft(join(f"we last saw you on {last}", f"{v.offer} is available now" if v.offer else ""), "Shall we help you book your next visit? Reply YES.", "Next visit book karne mein madad karein? Reply YES.", f"Thank you. The {v.biz} team will share timings here.", "offer a visit") if last else None
