"""Reply state machine, with explicit opt-out/auto-reply precedence."""
import re

from .answers import DOSE_CHANGED, HEALTH, URGENT, answer

HINDI = re.compile(r"\b(aap|haan|kaise|kya|bhai|kar do|karo|chahiye|nahi|hai|mujhe|kitn[aei]|bhej|theek|accha|kyun|kyu|kaun|kab|kahan|mera|meri|mere|gaye|gaya|hoga|karna|karu)\b|[\u0900-\u097f]")
PATTERNS = {
    "stop": r"\b(stop(?! (the |my |these |this )?(\w+ )?(from )?(dropping|falling|drop|fall|declining|decline|dip|leaving|going down))|unsubscribe|spam|do not (message|contact)|don t (message|contact)|remove me|band karo|mat bhej\w*|message mat)\b|मत भेजो|बंद करो",
    "auto_reply": r"thank(s| you) for (contacting|reaching out|your message|messaging)|team will (respond|get back|reply|contact)|automated (assistant|reply|response|message)|auto ?reply|away message|get back to you (shortly|soon)|received your message|currently (unavailable|closed)|(jaankari|madad) ke liye .*shukriya|team tak pahuncha",
    "decline": r"\b(not interested|no thanks|no thank you|don t want|do not want|don t need|nahi chahiye|zaroorat nahi|interest nahi)\b|नहीं चाहिए",
    "hostile": r"\b(useless|idiots?|stupid|shut up|nonsense|bakwas|faltu|pagal|scam\w*|fraud|cheat\w*|waste of time|bloody|damn|harass\w*)\b",
    "off_topic": r"\b(gst|tax|income tax|itr|loan|visa|cricket score|weather today|passport|rent agreement|homework|electricity bill)\b",
    "objection_price": r"\b(expensive|costly|mehnga|mehenga|too much|no budget|budget nahi|afford|paise nahi)\b",
    "objection_value": r"\b(no results?|not working|doesn t work|didn t work|waste|no benefit|fayda nahi|kuch nahi hua|already have|already using|agency|not sure|don t trust|really work)\b",
    "wait": r"\b(later|busy|not now|baad mein|abhi nahi|some other time|call me tomorrow|kal baat|give me (some )?time|let me think|soch)\b|बाद में|अभी नहीं",
    "accept": r"\b(yes|yeah|yep|yup|haan|haa|han|ha|ji|sure|go ahead|lets do|let s do|proceed|interested|kar do|kardo|bhej do|bhejo|join|confirm|confirmed|please do|send it|do it|sounds good|chalega|theek hai|done deal|judna)\b|कर दो|हाँ|हां|ठीक है",
    "edit": r"\b(change|edit|shorter|longer|rewrite|modify|instead|badal|replace|add|remove)\b",
    "thanks": r"^(thanks?|thank you|great|perfect|nice|good|shukriya|dhanyavaad|got it|cool|noted)( \w+){0,3}$",
}

# "Why should I join?" and "ok, but why?" are questions even though they contain a word that can mean yes.
ASKS = re.compile(r"^((ok|okay|yes|but|and|so|haan|acha|accha) )*(but |par |lekin )(why|how|what|kyun|kaise|is|are|will|can|does|do|kya)\b|^(but |and |so )?(why|how|what|whats|which|who|when|where|kyun|kyu|kaise|kaun|kitn[aei]|kahan)\b|^(is|are|does|will|did) (it|this|that|you|the|my)\b")
NEXT = re.compile(r"\b((what is|whats|what s|show me|tell me) (the|your|this) (plan|draft|post|message|steps?)|what (should|do|can) i do|what (is |s )?next|whats next|first step|where do i start|how (do|should|can) i (start|fix|begin)|kya (karu|karna|karoon)\w*|kaise (theek|shuru))\b")
SENTENCE = re.compile(r"(?<!\bDr\.)(?<=[.?!])\s+")


def normalize(message: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", message.lower()).split())


def classify(message: str, history: list[str]) -> str:
    msg = normalize(message); has = lambda key: bool(re.search(PATTERNS[key], msg))
    if has("stop"): return "stop"
    if has("auto_reply"): return "auto_reply"
    if msg and len(msg) > 12 and sum(msg == normalize(t) for t in history) >= 2: return "auto_reply"
    if has("decline"): return "decline"
    if re.match(r"(is|are) (this|you|it) (a |an )?(scam|fraud|fake)\b", msg): return "question"
    if has("hostile"): return "hostile"
    if has("off_topic"): return "off_topic"
    if has("objection_price"): return "objection_price"
    if has("objection_value"): return "objection_value"
    if has("wait"): return "wait"
    if re.fullmatch(r"(option )?[12]", msg): return "choice"
    if re.match(r"(no|nah|nahi|nope|नहीं)\b", msg) and not re.match(r"no (problem|issues?|worries)\b", msg) and len(msg.split()) <= 4: return "decline"
    if ASKS.search(msg) and not re.match(r"(how about|why not)\b", msg): return "question"
    if has("accept") or re.match(r"(ok|okay|no problem)\b", msg): return "accept"
    if has("edit"): return "edit"
    if has("thanks"): return "thanks"
    if "?" in message or re.search(r"\b(what|why|how|when|where|who|which|price|cost|kitna|kaise|kya|kab|kaun)\b", msg): return "question"
    return "other"


DAY_OR_TIME = re.compile(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\b|\b\d{1,2}(:\d\d)?\s*(am|pm|baje)\b|\b(tomorrow|kal|morning|evening|subah|shaam|weekend)\b")
ASKED_FOR = ((r"\b(slots?|appointment)\b", r"\bslots?\b"), (r"\b(how far|distance|kitni door)\b", r"\d km"), (r"\b(when|what time|which day|what day|deadline|kab|kitne baje|timing)\b", r"\d ?(am|pm)\b|\b\d{1,2} (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)|\bdays\b"),
             (r"\b(price|cost|charges?|fees?|rate|kitna|kitne ka|how much)\b", r"₹"), (r"\b(where|kahan|address)\b", r" in [A-Z]| at [A-Z]"))


def shorten(text: str) -> str:
    """First and last sentence of the draft quoted in our previous message."""
    quoted = re.search(r"“([^”]+)”", text)
    if not quoted: return ""
    parts = re.split(r"(?<=[.?!])\s+", quoted.group(1))
    return " ".join((parts[0], parts[-1])) if len(parts) > 2 else ""


def best_fact(question: str, body: str) -> str:
    """Return the already-sent sentence that overlaps the question most, so answers stay grounded."""
    asked = normalize(question)
    if re.search(r"\bwho (will|is going to|would)\b", asked): return ""  # a prediction, not a fact
    sentences = [x for x in SENTENCE.split(body) if "reply" not in x.lower()]
    for ask, answer in ASKED_FOR:
        if re.search(ask, asked): return next((x for x in sentences if re.search(answer, x, re.I if "am|pm" in answer else 0)), "")
    if re.search(r"\b(source|proof|where did|sure|who (says|told|said))\b", asked):
        sourced = [s for s in SENTENCE.split(body) if re.search(r"source:|\([^)]*20\d\d\)|, 20\d\d|20\d\d, p", s.lower())]
        return sourced[-1] if sourced else ""
    stop = {"what", "when", "where", "which", "would", "could", "about", "there", "their", "this", "that", "your", "have", "with", "will", "does", "much", "from"}
    words = {w[:5] for w in normalize(question).split() if len(w) > 3 and w not in stop}
    scored = [(len(words & {w[:5] for w in normalize(s).split()}), s) for s in SENTENCE.split(body) if "Reply" not in s and "reply" not in s]
    top = max(scored, default=(0, ""), key=lambda x: x[0])
    return top[1] if top[0] else ""


def facts_in(body: str) -> list[str]:
    """Factual sentences of a sent message, without the greeting or the closing ask."""
    body = re.sub(r"^(hi|hello|namaste|dear)\s+[^,]{1,40},\s*|^Dr\. [^,]{1,40},\s*", "", body, flags=re.I)
    kept = [x for x in SENTENCE.split(body) if x and not re.search(r"\breply\b|ready hai|I've drafted", x)]
    return [x[:1].upper() + x[1:] for x in kept]


def reply_to(state: dict, message: str, contexts: tuple | None = None) -> tuple[dict, bool]:
    """Return response + whether the recipient explicitly opted out.

    `contexts` is (category, merchant, trigger, customer); with it, questions are answered from current data."""
    if state.get("status") == "ended":
        # A later explicit STOP still counts as an opt-out.
        return {"action": "end", "rationale": "Conversation already closed."}, classify(message, []) == "stop"
    intent = classify(message, state.get("inbound", [])); asked = normalize(message)
    if state.get("customer_id") and intent in {"accept", "other", "objection_value", "edit", "wait"} and (re.search(URGENT, asked) or "?" in message and re.search(HEALTH, asked)): intent = "question"
    state.setdefault("inbound", []).append(message)

    def close(reason, optout=False):
        state["status"] = "ended"
        return {"action": "end", "rationale": reason}, optout

    if intent == "stop": return close("Explicit stop request; no further outreach.", True)
    if intent == "auto_reply": return close("Detected canned or repetitive automated reply; avoid a bot-to-bot loop.")
    if intent == "decline": return close("Recipient declined; close without pressure.")
    if intent == "wait":
        state["status"] = "waiting"
        return {"action": "wait", "wait_seconds": 1800, "rationale": "Recipient requested time; back off instead of sending another nudge."}, False
    if intent == "hostile" and state.get("upset"): return close("Second hostile message; leave politely rather than argue.")
    if state.get("status") == "actioned" and intent in {"accept", "thanks"}: return close("Agreed next step already provided; avoid repeated promises.")
    if intent == "thanks": return close("Friendly sign-off with nothing pending.")
    if len(state["inbound"]) >= 6: return close("Conversation reached its turn budget; avoid repetitive nudges.")

    # Language follows the latest message, not only the stored preference.
    hi = bool(HINDI.search(message.lower())) or (state.get("language") == "hi-en" and len(normalize(message).split()) <= 2)
    step = state.get("next_step") or ""; sent = state.get("initial_body", ""); customer = bool(state.get("customer_id"))
    offer = ("Bas YES bhej dijiye, draft yahin bhej doongi." if hi else "Say YES and I'll send the draft right here.") if step and not customer and state.get("status") != "actioned" else ("Bas YES bhej dijiye." if hi else "Just reply YES if you'd like to go ahead.") if step and state.get("status") != "actioned" else ""

    if offer and any(offer in x for x in state.get("outbound", [])): offer = ""  # ask once, then just answer
    word_count = len(asked.split())
    if intent == "question" and not customer and NEXT.search(asked) and step and "{service}" not in step and state.get("status") != "actioned": intent = "accept"  # the draft is the answer
    if "{service}" in step and intent in {"other", "accept", "question", "edit"} and 1 <= word_count <= 8 and not re.fullmatch(r"(yes|haan|han|ok|okay|sure|ji)( .*)?", normalize(message)) and "?" not in message:
        service = re.sub(r"^(it s|its|mostly|mainly|probably|yes|haan)\s+", "", message.strip().rstrip("."), flags=re.I)
        state["status"] = "actioned"; draft = re.search(r"“([^”]+)”", step); post = (draft.group(1) if draft else "{service}").replace("{service}", service)
        result = ("Badhiya! Post ready: " if hi else "Good to know! Here's the post: ") + f"“{post}” " + ("Iska price bhej dijiye, add karke final kar deti hoon." if hi else "Send me its price and I'll add it before you approve."), "open_ended", "The merchant named a service; turn the answer straight into the promised draft."
    elif customer and intent not in {"hostile", "off_topic"} and re.search(DOSE_CHANGED, asked):
        state["status"] = "actioned"
        result = ("Batane ke liye shukriya. Pehle nayi prescription yahan bhej dijiye. Pharmacist check karne se pehle purani dose ka refill confirm na karein." if hi else "Thanks for telling me. Please share the new prescription here first, and don't confirm the old refill until the pharmacist has checked it."), "open_ended", "The prescription changed; stop the old refill request and ask for the new one."
    elif customer and intent in {"question", "other", "accept"} and not re.search(URGENT, asked) and not re.match(r"(when|what time|kab)\b", asked) and DAY_OR_TIME.search(message.lower()):
        state["status"] = "actioned"; wish = message.strip().rstrip("?.!")
        result = (f"Note kar liya: “{wish}”. Team availability check karke yahin confirm karegi." if hi else f"Noted: “{wish}”. The team will check availability and confirm here.") + ((" Dard ya health ki baat visit se pehle team ko zaroor bataiye." if hi else " Tell them about the health concern too, so the right person sees you.") if re.search(HEALTH, asked) else ""), "none", "Customer proposed a time; pass it on without promising the slot."
    elif intent in {"accept", "choice"}:
        state["status"] = "actioned"
        body = step or "Great, let's proceed. Next: I'll prepare the draft here for you to confirm; nothing goes live without your approval."
        if intent == "choice":
            slots = re.search(r"open(?: hain| hai)?: (.+?)(?:\.|$)", sent); options = re.split(r" ya | or ", slots.group(1)) if slots else []; pick = int(normalize(message)[-1]) - 1
            if pick < len(options): body = (f"{options[pick]} note kar liya. " if hi else f"Noted: {options[pick]}. ") + step.removeprefix("Noted. ")
        elif hi: body = "Bilkul. " + body
        result = body, "none", "Clear commitment; move immediately to the agreed next step without claiming an external action."
    elif intent == "hostile":
        state["upset"] = True
        body = "Maaf kijiye, aapka samay kharab nahi karna tha. Aap STOP likh denge toh main message nahi karungi." if hi else "Sorry, I didn't mean to waste your time. Reply STOP and I won't message again; otherwise I'll stay quiet unless you need me."
        result = body, "none", "Acknowledge frustration once, offer a clean exit, and do not pitch."
    elif intent == "off_topic":
        body = "Is kaam mein main madad nahi kar sakti; aapke CA ya sahi expert behtar rahenge. " if hi else "That one's outside what I can do, so the right expert is a safer bet. "
        body += ("Main aapki listing, offers aur customer messages sambhalti hoon. " if hi else "I look after your listing, offers and customer messages. ") + offer if not customer else "We can help with your visit here."
        result = body.strip(), "open_ended", "Politely stay on mission; avoid unsupported external tasks."
    elif intent == "objection_price":
        body = "Samajh sakti hoon. Draft dekhne ka koi charge ya commitment nahi hai; " if hi else "Fair point. Looking at this draft commits you to nothing; "
        body += "pehle dekh lijiye, phir decide kijiye. " if hi else "see it first, then decide if it's worth acting on. "
        result = (body if not customer else "Understood, there's no obligation. The team can confirm the exact price before you decide. ") + offer, "binary_yes_no", "Lower the commitment instead of defending price or inventing a discount."
    elif intent == "objection_value":
        fact = next((s for s in SENTENCE.split(sent) if re.search(r"\d", s) and "Reply" not in s), "")
        body = ("Sawaal sahi hai. Main result ka vaada nahi karungi. " if hi else "Fair to question it, and I won't promise results. ") + (f"{'Jo dikh raha hai' if hi else 'What I can point to'}: {fact} " if fact else "") + ("Ek chhota step try karke 7 din baad numbers dekh lete hain. " if hi else "Try one small step and compare your numbers after 7 days. ") + offer
        result = body.strip(), "binary_yes_no", "Answer doubt with the merchant's own supplied fact and a small, measurable test."
    elif intent == "edit" and re.search(r"\b(short\w*|chhota)\b", asked) and "{service}" not in step and (brief := shorten((state.get("outbound") or [""])[-1]) or shorten(step)):
        state["status"] = "actioned"
        result = ("Chhota version: " if hi else "Shorter version: ") + f"“{brief}”", "none", "Return the shortened draft immediately."
    elif intent == "edit":
        body = "Theek hai, yeh change note kar liya. Exact wording ya price bhej dijiye, usi ke hisaab se draft final hoga." if hi else "Sure, noted. Send me the exact wording or price you want in it and I'll treat that as final before anything is posted."
        result = body, "open_ended", "Accept the edit and ask only for the missing detail."
    elif intent == "question" and not customer and NEXT.search(asked) and state.get("status") == "actioned":
        result = ("Upar wale draft ka pehla step kijiye, phir bataiye kaisa raha." if hi else "Start with the first step in the draft above, then tell me how it went and we'll take the next one."), "open_ended", "The draft is already delivered; point to its first step."
    elif intent == "question":
        try: found = answer(asked, facts_in(sent), *contexts) if contexts else None
        except (TypeError, AttributeError, ValueError, KeyError): found = None  # malformed context; fall back to what was sent
        fact = "" if found else best_fact(message, " ".join(facts_in(sent)))
        if found: body = found[1 if hi else 0] + ("" if re.search(URGENT, asked) or customer and re.search(HEALTH, asked) else " " + offer)
        elif fact: body = ("Jo mere paas hai: " if hi else "Here's what I have on that: ") + fact + " " + offer
        elif state.get("unknown"): body = "Yeh bhi mere data mein nahi hai. Listing, offers, reviews ya customers ke baare mein poochiye toh bata sakti hoon." if hi and not customer else "That's one for the team to answer directly." if customer else "That isn't in my data either. I can answer questions about your listing, offers, reviews and customers."
        else: state["unknown"] = True; body = ("Is par mere paas verified jaankari nahi hai, isliye guess nahi karungi. " if hi else "I don't have verified details on that, so I won't guess. ") + ("The team can answer it directly. " if customer else "") + offer
        result = body.strip(), "open_ended", "Answer from facts already supplied; say so plainly when the context has no answer."
    else:
        body = ("Samajh gayi. " if hi else "Got it. ") + (offer or ("Bataiye, kis cheez mein madad chahiye?" if hi else "Tell me which part would help and I'll start there."))
        result = body, "open_ended", "Acknowledge an ambiguous reply and leave one easy next step, without assuming consent."
    body, cta, why = result
    if body in state.get("outbound", []):
        # Never repeat a message verbatim; give one different way forward, then stop.
        body = "Yeh main check karke hi bata sakti hoon. Jo draft ready hai, woh dekhna ho toh YES likh dijiye." if hi else ("That's one for the team to answer directly. Your booking options above stay open." if customer else "I'd have to check that before answering. The draft is still here whenever you want it.")
        if body in state["outbound"]: return close("Nothing new to add; stop rather than repeat.")
    state.setdefault("outbound", []).append(body)
    return {"action": "send", "body": body, "cta": cta, "rationale": why}, False
