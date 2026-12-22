import json
from pathlib import Path
import random
import importlib.util
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from bot import create_app, compose
from vera.groq_client import GroqSelector
from vera.store import Store
from vera.planner import plan_message


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def dataset():
    # Use provided generator; no mutation of original challenge resources.
    spec = importlib.util.spec_from_file_location("generator", ROOT / "dataset" / "generate_dataset.py")
    g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
    cats, ms, cs, ts = g.load_seeds(ROOT/"dataset")
    rng = random.Random(g.SEED)
    m = g.expand_merchants(ms,rng); c = g.expand_customers(cs,m,rng); t = g.expand_triggers(ts,m,c,rng)
    return cats, {x["merchant_id"]:x for x in m}, {x["customer_id"]:x for x in c}, {x["id"]:x for x in t}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("VERA_GROQ_ENABLED","0")
    return TestClient(create_app(Store(),GroqSelector(api_key="")))


NOW = "2026-04-26T10:30:00Z"


def push(client, scope, key, payload, version=1):
    return client.post("/v1/context",json={"scope":scope,"context_id":key,"payload":payload,"version":version,"delivered_at":NOW})


def load(client, dataset):
    for scope, values in zip(("category","merchant","customer","trigger"),dataset):
        for key, value in values.items(): assert push(client,scope,key,value).status_code == 200


def tick(client, tids, now=NOW):
    response=client.post("/v1/tick",json={"now":now,"available_triggers":tids})
    assert response.status_code == 200
    return response.json()["actions"]


def reply(client, cid, mid, message, turn=2, customer_id=None):
    return client.post("/v1/reply",json={"conversation_id":cid,"merchant_id":mid,"customer_id":customer_id,"from_role":"customer" if customer_id else "merchant","message":message,"received_at":NOW,"turn_number":turn})


def test_warmup_and_teardown(client,dataset):
    load(client,dataset)
    assert client.get("/v1/healthz").json()["contexts_loaded"] == dict(category=5,merchant=50,customer=200,trigger=100)
    assert client.get("/v1/metadata").json()["model"] == "deterministic-local"
    assert client.post("/v1/teardown").json()["cleared"]
    assert sum(client.get("/v1/healthz").json()["contexts_loaded"].values()) == 0


def test_context_idempotence_and_stale_version(client,dataset):
    cats, *_ = dataset; cat=cats["dentists"]
    first=push(client,"category","dentists",cat,3)
    repeat=push(client,"category","dentists",{**cat,"changed":True},3)
    assert first.json() == repeat.json()
    assert push(client,"category","dentists",cat,2).status_code == 409
    assert push(client,"bogus","dentists",cat).status_code == 400
    assert push(client,"category","wrong-id",cat).status_code == 400
    assert push(client,"category","dentists",{**cat,"changed":True},4).status_code == 200
    assert client.app.state.store.snapshot()[("category","dentists")][1]["changed"]


def test_all_expanded_compositions_are_deterministic(dataset):
    cats,ms,cs,ts=dataset; emitted=0
    for t in ts.values():
        m=ms[t["merchant_id"]]; c=cs.get(t.get("customer_id")); cat=cats[m["category_slug"]]
        a=compose(cat,m,t,c); b=compose(cat,m,t,c)
        assert a == b
        assert set(a) == {"body","cta","send_as","suppression_key","rationale"}
        assert a["send_as"] == ("merchant_on_behalf" if t["scope"]=="customer" else "vera")
        emitted += bool(a["body"])
    assert emitted >= 60


def test_tick_limits_dedup_and_priority(client,dataset):
    load(client,dataset); ts=dataset[3]
    ids=list(ts)
    first=tick(client,ids)
    assert 1 <= len(first) <= 20
    targets={(a["merchant_id"],a["customer_id"]) for a in first}
    assert len(targets) == len(first)
    assert len({a["conversation_id"] for a in first}) == len(first)
    assert all(a["body"] and a["template_name"] and a["rationale"] for a in first)
    again = tick(client,ids)
    assert not ({(a["merchant_id"],a["customer_id"],a["suppression_key"]) for a in first} & {(a["merchant_id"],a["customer_id"],a["suppression_key"]) for a in again})


def test_new_context_and_unknown_merchant(client,dataset):
    cats,ms,_,ts=dataset
    t=next(x for x in ts.values() if x["kind"]=="research_digest" and not x["payload"].get("placeholder"))
    m=ms[t["merchant_id"]]; cat=cats[m["category_slug"]]
    fresh={**cat,"digest":[{"id":"new_digest","kind":"research","title":"Fresh research headline", "summary":"Trial observed a 17% change", "source":"New supplied source"}]}
    t={**t,"payload":{"top_item_id":"new_digest"},"id":"new-trigger","suppression_key":"new-key"}
    push(client,"category",cat["slug"],cat); push(client,"trigger",t["id"],t)
    assert tick(client,[t["id"]]) == []
    push(client,"merchant",m["merchant_id"],m); push(client,"category",cat["slug"],fresh,2)
    a=tick(client,[t["id"]])[0]
    assert "Fresh research headline" in a["body"] and "17%" in a["body"]
    assert "New supplied source" in a["body"]


def test_missing_customer_and_consent(client,dataset):
    cats,ms,cs,ts=dataset
    t=next(x for x in ts.values() if x["kind"]=="recall_due" and not x["payload"].get("placeholder")); m=ms[t["merchant_id"]]; c=cs[t["customer_id"]]
    push(client,"category",m["category_slug"],cats[m["category_slug"]]); push(client,"merchant",m["merchant_id"],m); push(client,"trigger",t["id"],t)
    assert tick(client,[t["id"]]) == []
    push(client,"customer",c["customer_id"],{**c,"consent":{}})
    assert tick(client,[t["id"]]) == []
    push(client,"customer",c["customer_id"],c,2)
    a=tick(client,[t["id"]])[0]
    assert a["customer_id"] == c["customer_id"] and a["send_as"] == "merchant_on_behalf"
    assert c["identity"]["name"] in a["body"]


def test_expired_and_missing_trigger(client,dataset):
    load(client,dataset); t=next(iter(dataset[3].values()))
    assert tick(client,[t["id"],"missing"],"2030-01-01T00:00:00Z") == []


def test_accept_and_idempotent_reply(client,dataset):
    load(client,dataset); t=next(x for x in dataset[3].values() if x["kind"]=="research_digest")
    a=tick(client,[t["id"]])[0]; cid,mid=a["conversation_id"],a["merchant_id"]
    accepted=reply(client,cid,mid,"Yes, let's do it").json()
    assert accepted["action"]=="send" and accepted["cta"]=="none"
    assert accepted==reply(client,cid,mid,"Yes, let's do it").json()
    assert reply(client,cid,mid,"Yes",3).json()["action"]=="end"


def test_simulator_replay_paths(client):
    assert reply(client,"auto","m","Thank you for contacting us! Our team will respond shortly.").json()["action"]=="end"
    assert reply(client,"intent","m","Ok lets do it. Whats next?").json()["action"]=="send"
    assert reply(client,"hostile","m","Stop messaging me. This is useless spam.").json()["action"]=="end"
    assert reply(client,"later","m2","I'm busy, later").json()["action"]=="wait"


def test_optout_blocks_future_ticks(client,dataset):
    load(client,dataset); t=next(x for x in dataset[3].values() if x["scope"]=="merchant")
    a=tick(client,[t["id"]])[0]
    reply(client,a["conversation_id"],a["merchant_id"],"STOP")
    other={**t,"id":"new","suppression_key":"different"}
    push(client,"trigger","new",other)
    assert tick(client,["new"])==[]


def test_concurrent_duplicate_ticks(client,dataset):
    load(client,dataset); t=next(x for x in dataset[3].values() if x["scope"]=="merchant")
    with ThreadPoolExecutor(max_workers=4) as e:
        outputs=list(e.map(lambda _:tick(client,[t["id"]]), range(4)))
    assert sum(map(len,outputs))==1


def test_groq_disabled_and_quota_fallback(monkeypatch,dataset):
    monkeypatch.setenv("VERA_GROQ_ENABLED","0")
    t=next(iter(dataset[3].values())); m=dataset[1][t["merchant_id"]]; plan=plan_message(dataset[0][m["category_slug"]],m,t)
    g=GroqSelector("not-a-real-key")
    assert g.choose([plan])==[0] and g.calls==0
    monkeypatch.setenv("VERA_GROQ_ENABLED","1"); g=GroqSelector("not-a-real-key")
    for _ in range(5): assert g._reserve()
    assert not g._reserve()
    assert g.choose([plan])==[0]


def test_groq_invalid_response_falls_back(monkeypatch,dataset):
    monkeypatch.setenv("VERA_GROQ_ENABLED","1")
    t=next(iter(dataset[3].values())); m=dataset[1][t["merchant_id"]]; plan=plan_message(dataset[0][m["category_slug"]],m,t)
    def unavailable(*args, **kwargs): raise TimeoutError("mocked timeout")
    monkeypatch.setattr("vera.groq_client.urlopen",unavailable)
    g=GroqSelector("mocked-key")
    assert g.choose([plan])==[0]
    assert g.calls==1 and g.fallbacks==1
    assert g.choose([plan])==[0] and g.calls==1
