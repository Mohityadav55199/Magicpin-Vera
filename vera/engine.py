"""Transport-independent implementation of the challenge HTTP contract."""
from datetime import datetime, timezone
import json
import os
import re
import time
import uuid

from .facts import clean
from .planner import plan_message, obj, customer_allowed
from .groq_client import GroqSelector
from .store import Store, recipient
from .conversation import reply_to

SCOPES = {"category":"slug", "merchant":"merchant_id", "customer":"customer_id", "trigger":"id"}
MAX_BODY = 500 * 1024


def parse_time(value: str) -> datetime:
    if not isinstance(value, str): raise ValueError("time must be an ISO timestamp")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def good_id(value):
    return isinstance(value,str) and 0 < len(value.strip()) <= 300


def invalid(reason="invalid_request", **extras):
    return 400,{"accepted":False,"reason":reason,**extras}


class Engine:
    def __init__(self, store: Store|None=None, selector: GroqSelector|None=None):
        self.db=store if store is not None else Store(os.environ.get("VERA_DB_PATH",":memory:"))
        self.groq=selector if selector is not None else GroqSelector()
        self.started=time.monotonic()

    def dispatch(self, method: str, path: str, body: dict|None=None) -> tuple[int,dict]:
        handlers={
            ("GET","/v1/healthz"):self.healthz,
            ("GET","/v1/metadata"):self.metadata,
            ("POST","/v1/context"):self.push_context,
            ("POST","/v1/tick"):self.tick,
            ("POST","/v1/reply"):self.reply,
            ("POST","/v1/teardown"):self.teardown,
        }
        handler=handlers.get((method,path))
        if handler is None:
            return (405,{"reason":"method_not_allowed"}) if any(p==path for _,p in handlers) else (404,{"reason":"not_found"})
        if method=="GET" or path=="/v1/teardown": return handler()
        if not isinstance(body,dict): return invalid()
        return handler(body)

    def healthz(self):
        return 200,{"status":"ok","uptime_seconds":int(time.monotonic()-self.started),"contexts_loaded":self.db.counts()}

    def metadata(self):
        return 200,{"team_name":os.getenv("VERA_TEAM_NAME","Mohit Yadav"),"team_members":[os.getenv("VERA_MEMBER_NAME","Mohit Yadav")],
                    "model":self.groq.model if self.groq.enabled else "deterministic-local", "approach":"Deterministic trigger-specific composers grounded in the four contexts, consent and dedup gates, stateful replies; optional budgeted Groq draft selection",
                    "contact_email":os.getenv("VERA_CONTACT_EMAIL",""),"version":"1.0.0", "submitted_at":os.getenv("VERA_SUBMITTED_AT","")}

    def push_context(self, body):
        scope,cid,version,payload=(body.get(k) for k in ("scope","context_id","version","payload"))
        if not isinstance(scope,str) or scope not in SCOPES: return invalid("invalid_scope")
        if not good_id(cid) or type(version) is not int or version<0 or not isinstance(payload,dict): return invalid()
        if payload.get(SCOPES[scope])!=cid: return invalid("invalid_payload",details=f"{SCOPES[scope]} must match context_id")
        try:
            parse_time(body.get("delivered_at"))
            if len(json.dumps(body,ensure_ascii=False,allow_nan=False).encode())>MAX_BODY: return invalid("payload_too_large")
        except (ValueError,TypeError): return invalid()
        if scope=="merchant" and not good_id(payload.get("category_slug")): return invalid("invalid_payload",details="merchant category_slug is required")
        if scope=="customer" and not good_id(payload.get("merchant_id")): return invalid("invalid_payload",details="customer merchant_id is required")
        if scope=="trigger" and (payload.get("scope") not in ("merchant","customer") or not good_id(payload.get("kind"))): return invalid("invalid_payload",details="trigger scope and kind are required")
        return self.db.put(scope,cid,version,payload)

    def tick(self,body):
        try: now=parse_time(body.get("now"))
        except (ValueError,TypeError): return invalid("invalid_time")
        tids=body.get("available_triggers",[])
        if not isinstance(tids,list) or len(tids)>1000 or not all(good_id(t) for t in tids): return invalid()
        snapshot=self.db.snapshot()
        candidates=[]
        for tid in dict.fromkeys(tids):
            tkey=("trigger",tid)
            if tkey not in snapshot: continue
            _,t=snapshot[tkey]
            try:
                if t.get("expires_at") and parse_time(t["expires_at"])<=now: continue
            except (ValueError,TypeError): continue
            if t.get("scope") not in ("merchant","customer"): continue
            mid=t.get("merchant_id") or obj(t.get("payload")).get("merchant_id")
            if not good_id(mid): continue
            mkey=("merchant",mid)
            if mkey not in snapshot: continue
            _,m=snapshot[mkey]; category_id=m.get("category_slug")
            if not good_id(category_id): continue
            catkey=("category",category_id)
            if catkey not in snapshot: continue
            _,cat=snapshot[catkey]
            cid=t.get("customer_id") if t.get("scope")=="customer" else None
            if cid is not None and not good_id(cid): continue
            ckey=("customer",cid); customer=snapshot.get(ckey,(0,None))[1] if cid else None
            try: plan=plan_message(cat,m,t,customer)
            except (TypeError,AttributeError,ValueError,KeyError): continue  # malformed nested fixture; stay operational
            if not plan.drafts: continue
            target=recipient(mid,cid)
            if self.db.blocked(target,plan.suppression_key,now.timestamp()): continue
            urgency=t.get("urgency",0); urgency=max(0,min(5,urgency)) if type(urgency) is int else 0
            # Explicit planning intent wins ties; a concrete signal wins over a placeholder.
            priority=(urgency,t.get("kind")=="active_planning_intent",not obj(t.get("payload")).get("placeholder",False))
            versions={key:snapshot[key][0] for key in [tkey,mkey,catkey]+([ckey] if customer else [])}
            candidates.append((priority,tid,mid,cid,target,plan,versions))
        candidates.sort(key=lambda c:(-c[0][0],-int(c[0][1]),-int(c[0][2]),c[1]))
        selected=[]; seen=set()
        for candidate in candidates:
            target=candidate[4]
            if target in seen: continue
            seen.add(target); selected.append(candidate)
            if len(selected)>=20: break
        picks=self.groq.choose([c[5] for c in selected]); actions=[]
        for candidate,idx in zip(selected,picks):
            _,tid,mid,cid,target,plan,versions=candidate
            conv_id=f"conv_{re.sub(r'[^A-Za-z0-9]+','_',tid)[:60]}_{uuid.uuid4().hex[:8]}"; output=plan.output(idx)
            state={"id":conv_id,"merchant_id":mid,"customer_id":cid,"trigger_id":tid,"language":plan.language,
                   "status":"active","next_step":plan.next_step,"initial_body":output["body"],"outbound":[output["body"]],"inbound":[],"last_turn":1}
            if not self.db.claim(target,plan.suppression_key,state,versions,now.timestamp()): continue
            actions.append({"conversation_id":conv_id,"merchant_id":mid,"customer_id":cid,"trigger_id":tid,
                            "template_name":"vera_context_update_v1","template_params":list(plan.template_parts[idx]),**output})
        return 200,{"actions":actions}

    def reply(self,body):
        cid,mid,customer_id,role,message,turn=(body.get(k) for k in ("conversation_id","merchant_id","customer_id","from_role","message","turn_number"))
        if not good_id(cid) or role not in ("merchant","customer") or not isinstance(message,str) or len(message)>10000 or type(turn) is not int or turn<0:
            return invalid()
        if (mid is not None and not good_id(mid)) or (customer_id is not None and not good_id(customer_id)): return invalid()
        try: received=parse_time(body.get("received_at"))
        except (ValueError,TypeError): return invalid("invalid_time")
        with self.db.lock:
            state=self.db.get_conversation(cid)
            if state is not None and ((mid is not None and mid!=state.get("merchant_id")) or (customer_id is not None and customer_id!=state.get("customer_id")) or (state.get("customer_id") is not None and role!="customer") or (state.get("customer_id") is None and role!="merchant")):
                return invalid("recipient_mismatch")
            if (cached:=self.db.get_reply(cid,turn)) is not None: return 200,cached
            if state is None:
                # The official local replay uses fresh conversation IDs. Do not invent past content.
                state={"id":cid,"merchant_id":mid,"customer_id":customer_id,"status":"active","inbound":[],"outbound":[],"language":"en","last_turn":-1}
            if turn<state.get("last_turn",-1): return 409,{"reason":"stale_turn"}
            if state.get("trigger_id") and state.get("customer_id"):
                snap=self.db.snapshot(); t=snap.get(("trigger",state["trigger_id"]),(0,{}))[1]; m=snap.get(("merchant",state.get("merchant_id")),(0,{}))[1]; c=snap.get(("customer",state.get("customer_id")),(0,None))[1]
                if not t or not m or not customer_allowed(t,m,c):
                    state["status"]="ended"  # consent may be revoked mid-conversation
            contexts=self._current_contexts(state); self._refresh_next_step(state,contexts)
            result,optout=reply_to(state,message,contexts); state["last_turn"]=max(turn,state.get("last_turn",-1))
            if optout and state.get("merchant_id"): self.db.opt_out(recipient(state["merchant_id"],state.get("customer_id")))
            elif result.get("action")=="wait" and state.get("merchant_id"):
                self.db.pause(recipient(state["merchant_id"],state.get("customer_id")),received.timestamp()+result.get("wait_seconds",1800))
            self.db.save_reply_state(state,turn,result)
            return 200,result

    def _current_contexts(self,state):
        """Latest (category, merchant, trigger, customer) for this chat, or None if any needed one is missing."""
        get=lambda scope,key:self.db.get_context(scope,key) if key else None
        t=get("trigger",state.get("trigger_id")); m=get("merchant",state.get("merchant_id")); c=get("customer",state.get("customer_id"))
        cat=get("category",m.get("category_slug")) if m else None
        return (clean(cat),clean(m),clean(t),clean(c) if c else None) if t and m and cat and (c or not state.get("customer_id")) else None

    def _refresh_next_step(self,state,contexts):
        """If contexts changed since the first message, act on the current facts rather than the old draft."""
        if state.get("status")!="active" or not contexts: return
        cat,m,t,c=contexts
        try: plan=plan_message(cat,m,t,c)
        except (TypeError,AttributeError,ValueError,KeyError): return
        if plan.drafts: state["next_step"]=plan.next_step

    def teardown(self):
        self.db.clear(); self.groq.clear_cache(); return 200,{"status":"ok","cleared":True}
