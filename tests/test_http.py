"""Loopback-only HTTP contract tests using Python's standard library."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import random
import threading
import unittest
from unittest.mock import patch

from dataset.generate_dataset import load_seeds,expand_merchants,expand_customers,expand_triggers,SEED
from serve import create_server
from vera.engine import Engine
from vera.groq_client import GroqSelector
from vera.store import Store

NOW="2026-04-26T10:30:00Z"


@contextmanager
def local_api():
    with patch.dict(os.environ,{"VERA_GROQ_ENABLED":"0"}):
        engine=Engine(Store(),GroqSelector(""))
    server=create_server("127.0.0.1",0,engine)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    def call(method,path,body=None,raw=None):
        connection=HTTPConnection("127.0.0.1",server.server_port,timeout=5)
        try:
            payload=raw if raw is not None else json.dumps(body,ensure_ascii=False).encode("utf-8") if body is not None else None
            connection.request(method,path,payload,{"Content-Type":"application/json"})
            result=connection.getresponse()
            return result.status,json.loads(result.read())
        finally: connection.close()
    try: yield call,engine
    finally: server.shutdown(); server.server_close(); thread.join(timeout=5); engine.db.close()


def push(call,scope,key,payload,version=1):
    return call("POST","/v1/context",{"scope":scope,"context_id":key,"version":version,"payload":payload,"delivered_at":NOW})


def tick(call,ids,now=NOW): return call("POST","/v1/tick",{"now":now,"available_triggers":ids})


def reply(call,conv,mid,msg,turn=2,cid=None,role=None):
    return call("POST","/v1/reply",{"conversation_id":conv,"merchant_id":mid,"customer_id":cid,"from_role":role or ("customer" if cid else "merchant"),"message":msg,"turn_number":turn,"received_at":NOW})


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).resolve().parents[1]/"dataset"
        cls.cats,ms,cs,ts=load_seeds(root); rng=random.Random(SEED)
        m=expand_merchants(ms,rng); c=expand_customers(cs,m,rng); t=expand_triggers(ts,m,c,rng)
        cls.ms={x["merchant_id"]:x for x in m}; cls.cs={x["customer_id"]:x for x in c}; cls.ts={x["id"]:x for x in t}
        cls.research=next(x for x in t if x["kind"]=="research_digest" and not x["payload"].get("placeholder")); cls.recall=next(x for x in t if x["kind"]=="recall_due" and not x["payload"].get("placeholder"))

    def load(self,call,trigger,customer=True):
        m=self.ms[trigger["merchant_id"]]; cat=self.cats[m["category_slug"]]
        for scope,key,data in (("category",cat["slug"],cat),("merchant",m["merchant_id"],m),("trigger",trigger["id"],trigger)):
            self.assertEqual(push(call,scope,key,data)[0],200)
        c=self.cs.get(trigger.get("customer_id"))
        if customer and c: self.assertEqual(push(call,"customer",c["customer_id"],c)[0],200)
        return m,cat,c

    def test_health_warmup_teardown(self):
        with local_api() as (call,engine):
            self.assertEqual(call("GET","/v1/healthz")[0],200)
            self.assertEqual(call("GET","/v1/metadata")[1]["model"],"deterministic-local")
            for scope,contexts in (("category",self.cats),("merchant",self.ms),("customer",self.cs),("trigger",self.ts)):
                for key,data in contexts.items(): self.assertEqual(push(call,scope,key,data)[0],200)
            self.assertEqual(call("GET","/v1/healthz")[1]["contexts_loaded"],dict(category=5,merchant=50,customer=200,trigger=100))
            self.assertEqual(call("POST","/v1/teardown",{})[0],200)
            self.assertEqual(sum(call("GET","/v1/healthz")[1]["contexts_loaded"].values()),0)
            self.assertEqual(engine.groq.calls,0)

    def test_versioned_context_and_adaptation(self):
        with local_api() as (call,_):
            t=self.research; m,cat,_=self.load(call,t)
            cat2={**cat,"digest":[{"id":"updated","kind":"research","title":"New supplied headline","summary":"Observed a 17% change","source":"New supplied source"}]}
            self.assertEqual(push(call,"category",cat["slug"],cat2,2)[0],200)
            self.assertEqual(push(call,"category",cat["slug"],cat,1)[0],409)
            t2={**t,"payload":{"top_item_id":"updated"},"id":"fresh","suppression_key":"new"}
            self.assertEqual(push(call,"trigger","fresh",t2,1)[0],200)
            a=tick(call,["fresh"])[1]["actions"][0]
            self.assertIn("17%",a["body"]); self.assertIn("New supplied source",a["body"]); self.assertNotIn("38%",a["body"])
            self.assertEqual(" ".join(a["template_params"]),a["body"])

    def test_customer_scope_and_revoked_consent(self):
        with local_api() as (call,_):
            t=self.recall; m,_,c=self.load(call,t,False)
            self.assertEqual(tick(call,[t["id"]])[1]["actions"],[])
            self.assertEqual(push(call,"customer",c["customer_id"],c)[0],200)
            a=tick(call,[t["id"]])[1]["actions"][0]; self.assertEqual(a["send_as"],"merchant_on_behalf")
            self.assertEqual(a["customer_id"],c["customer_id"])
            self.assertEqual(reply(call,a["conversation_id"],m["merchant_id"],"Yes",role="merchant")[0],400)
            self.assertEqual(push(call,"customer",c["customer_id"],{**c,"consent":{}},2)[0],200)
            self.assertEqual(reply(call,a["conversation_id"],m["merchant_id"],"Yes",cid=c["customer_id"])[1]["action"],"end")

    def test_dedup_and_concurrent_ticks(self):
        with local_api() as (call,_):
            t=self.research; self.load(call,t)
            with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(lambda _:tick(call,[t["id"]]),range(4)))
            self.assertTrue(all(status==200 for status,_ in results))
            self.assertEqual(sum(len(r["actions"]) for _,r in results),1)
            self.assertEqual(tick(call,[t["id"]])[1]["actions"],[])

    def test_expiry_and_cap(self):
        with local_api() as (call,engine):
            # Load complete dataset directly; exercise HTTP on the large tick.
            for scope,contexts in (("category",self.cats),("merchant",self.ms),("customer",self.cs),("trigger",self.ts)):
                for key,data in contexts.items(): engine.db.put(scope,key,1,data)
            self.assertEqual(tick(call,list(self.ts),"2030-01-01T00:00:00Z")[1]["actions"],[])
            actions=tick(call,list(self.ts))[1]["actions"]
            self.assertTrue(1<=len(actions)<=20)
            self.assertEqual(len({(a["merchant_id"],a["customer_id"]) for a in actions}),len(actions))

    def test_reply_idempotence_and_stop(self):
        with local_api() as (call,_):
            t=self.research; m,_,_=self.load(call,t); mid=m["merchant_id"]
            a=tick(call,[t["id"]])[1]["actions"][0]; conv=a["conversation_id"]
            first=reply(call,conv,mid,"Yes, let's do it")
            self.assertEqual(first[1]["action"],"send"); self.assertEqual(first,reply(call,conv,mid,"Yes, let's do it"))
            self.assertEqual(reply(call,conv,"wrong-merchant","Yes")[0],400)
            self.assertEqual(reply(call,conv,mid,"STOP",3)[1]["action"],"end")
            fresh={**t,"id":"fresh","suppression_key":"fresh"}; push(call,"trigger","fresh",fresh)
            self.assertEqual(tick(call,["fresh"])[1]["actions"],[])

    def test_replay_unknown_ids_and_invalid_requests(self):
        with local_api() as (call,_):
            self.assertEqual(reply(call,"conv_auto","m","Thank you for contacting us! Our team will respond shortly.")[1]["action"],"end")
            self.assertEqual(reply(call,"conv_intent","m2","Ok lets do it. Whats next?")[1]["action"],"send")
            self.assertEqual(reply(call,"conv_hostile","m3","Stop messaging me. This is useless spam.")[1]["action"],"end")
            self.assertEqual(reply(call,"conv_busy","m4","busy, later")[1]["action"],"wait")
            self.assertEqual(call("POST","/v1/context",raw=b"not json")[0],400)
            self.assertEqual(call("POST","/v1/tick",{"now":NOW,"available_triggers":[{}]})[0],400)
            self.assertEqual(call("GET","/v1/missing")[0],404)
            self.assertEqual(call("GET","/v1/context")[0],405)

    def test_atomic_stale_plan(self):
        with local_api() as (call,engine):
            t=self.research; m,_,_=self.load(call,t)
            original=engine.groq.choose
            def update_between_plan_and_send(plans):
                engine.db.put("merchant",m["merchant_id"],2,{**m,"signals":["updated"]})
                return [0]*len(plans)
            engine.groq.choose=update_between_plan_and_send
            self.assertEqual(tick(call,[t["id"]])[1]["actions"],[])
            engine.groq.choose=original
            self.assertEqual(len(tick(call,[t["id"]])[1]["actions"]),1)

    def test_wait_blocks_outreach_until_simulated_cooldown(self):
        with local_api() as (call,_):
            t=self.research; m,_,_=self.load(call,t); a=tick(call,[t["id"]])[1]["actions"][0]
            self.assertEqual(reply(call,a["conversation_id"],m["merchant_id"],"I'm busy, later")[1]["action"],"wait")
            fresh={**t,"id":"fresh","suppression_key":"fresh"}; push(call,"trigger","fresh",fresh)
            self.assertEqual(tick(call,["fresh"],"2026-04-26T10:45:00Z")[1]["actions"],[])
            self.assertEqual(len(tick(call,["fresh"],"2026-04-26T11:01:00Z")[1]["actions"]),1)


if __name__=="__main__": unittest.main()
