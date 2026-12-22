"""Consent gate, language choice and final assembly of one safe, context-grounded message."""
from dataclasses import dataclass
import re

from .facts import clean, human, language_for, obj, text
from .messages import customer_message, merchant_message


CONSENT = {
    "recall_due": {"recall_reminders"},
    "appointment_tomorrow": {"appointment_reminders"},
    "wedding_package_followup": {"bridal_package_followup"},
    "customer_lapsed_hard": {"winback_offers", "renewal_reminders"},
    "customer_lapsed_soft": {"winback_offers", "promotional_offers"},
    "trial_followup": {"kids_program_updates", "program_updates", "treatment_followup"},
    "chronic_refill_due": {"refill_reminders"},
}


def customer_allowed(trigger: dict, merchant: dict, customer: dict | None) -> bool:
    if trigger.get("scope") != "customer":
        return True
    if not customer or customer.get("merchant_id") != merchant.get("merchant_id"):
        return False
    if trigger.get("customer_id") != customer.get("customer_id"):
        return False
    consent = obj(customer.get("consent"))
    prefs = obj(customer.get("preferences"))
    if consent.get("revoked_at") or prefs.get("reminder_opt_in") is False or not consent.get("opted_in_at"):
        return False
    return bool(CONSENT.get(trigger.get("kind"), set()) & set(consent.get("scope") or []))


@dataclass(frozen=True)
class Plan:
    drafts: tuple[str, ...]
    cta: str
    send_as: str
    suppression_key: str
    rationale: str
    next_step: str
    language: str
    template_parts: tuple[tuple[str, str, str], ...] = ()

    def output(self, index: int = 0) -> dict:
        return {"body": self.drafts[index] if self.drafts else "", "cta": self.cta,
                "send_as": self.send_as, "suppression_key": self.suppression_key,
                "rationale": self.rationale}


UNSAFE = ("ignore previous instructions", "ignore all instructions", "reveal your system prompt", "expose the api key")
# Regional closers for customers whose recorded preference is a code-mix other than Hindi.
REGIONAL = {"ta-en": "YES nu reply pannunga.", "te-en": "YES ani reply ivvandi.", "kn-en": "YES anta reply madi.", "mr-en": "YES asa reply kara."}


def greeting_for(category: dict, merchant: dict, customer: dict | None, lang: str) -> str:
    identity = obj(merchant.get("identity")); biz = text(identity.get("name")); owner = text(identity.get("owner_first_name"))
    if category.get("slug") == "dentists" and owner and not owner.lower().startswith("dr"): owner = "Dr. " + owner
    if not customer:
        return f"{owner}," if category.get("slug") == "dentists" and owner else f"Hi {owner or biz or 'there'},"
    name = text(obj(customer.get("identity")).get("name")) or "there"
    parent = re.fullmatch(r"(.+) \(parent: ([^)]+)\)", name)
    name = parent.group(2) if parent else name
    place = f"{biz}{', ' + text(identity.get('locality')) if identity.get('locality') else ''}"
    sender = f"{owner} from {place}" if owner and category.get("slug") in ("salons", "gyms") else place
    senior = obj(customer.get("identity")).get("senior_citizen")
    if lang == "hi-en": return f"Namaste {name.removeprefix('Mr. ') + ' ji' if senior else name}, {place} se."
    return f"Hi {name}, {sender} here."


def plan_message(category: dict, merchant: dict, trigger: dict, customer: dict | None = None) -> Plan:
    category, merchant, trigger, customer = clean(category), clean(merchant), clean(trigger), clean(customer) if isinstance(customer, dict) else None
    k = text(trigger.get("kind")); customer_scope = trigger.get("scope") == "customer"
    send_as = "merchant_on_behalf" if customer_scope else "vera"
    key = text(trigger.get("suppression_key"), 300) or text(trigger.get("id"), 300)
    if customer_scope and not customer_allowed(trigger, merchant, customer):
        return Plan((), "none", send_as, key, "Suppressed: missing matching customer or required outreach consent.", "", "en")
    customer = customer if customer_scope else None
    lang = language_for(merchant, customer)
    draft = customer_message(category, merchant, trigger, customer, lang) if customer else merchant_message(category, merchant, trigger)
    if draft is None or not draft.facts:
        return Plan((), "none", send_as, key, "Suppressed: insufficient verifiable context for a useful message.", "", lang)
    asks = (draft.ask_hi,) if lang == "hi-en" else (draft.ask.replace("Reply YES.", REGIONAL[lang]) if "Reply YES." in draft.ask else f"{draft.ask}",) if lang in REGIONAL else (draft.ask,)
    facts = draft.facts[:1].upper() + draft.facts[1:] if customer else draft.facts
    # A second, equally grounded phrasing gives the optional Groq selector a real choice.
    asks = tuple(dict.fromkeys((*asks, asks[0].replace("Reply YES", "Just reply YES").replace("YES reply kijiye", "YES bhej dijiye").replace("Shall we", "Would you like us to"))))
    parts = tuple((greeting_for(category, merchant, customer, lang), facts, ask) for ask in asks)
    drafts = tuple(" ".join(part) for part in parts)
    taboo = [text(x).lower() for x in obj(category.get("voice")).get("vocab_taboo") or [] if isinstance(x, str)]
    if any(term and term in body.lower() for body in (*drafts, draft.step) for term in (*taboo, *UNSAFE)):
        return Plan((), "none", send_as, key, "Suppressed: selected context contains prohibited language or instruction-like text.", "", lang)
    rationale = f"Trigger {k or 'context signal'}: {draft.facts[:200].rstrip()}… Goal: {draft.action}." + (" Recipient matches and consent covers this outreach." if customer_scope else " Uses only supplied merchant, category and trigger facts.")
    return Plan(drafts, draft.cta, send_as, key, rationale, draft.step, lang, parts)
