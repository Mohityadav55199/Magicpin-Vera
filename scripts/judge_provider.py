"""Paced, cached Groq client for the supplied judge. The scorer and rubric are not changed."""
from collections import deque
import hashlib
import json
from pathlib import Path
import time
import judge_simulator as judge
from vera.groq_transport import request_json

CACHE=Path(__file__).resolve().parents[1]/"reports"/"judge_cache.json"
MIN_INTERVAL=35  # seconds between judge requests


class BudgetedProvider(judge.GroqProvider):
    def __init__(self,key,model,max_requests,use_cache=True):
        super().__init__(key,model)
        self.max_requests=max_requests; self.calls=self.failures=self.cached=0
        self.minute=deque(); self.last=0.0
        # Key = judge model + scoring prompt + full judged message and contexts, so any changed output is rescored.
        self.cache=json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.is_file() else {}
        self.use_cache=use_cache

    def _pace(self,estimate):
        while True:
            now=time.monotonic()
            while self.minute and self.minute[0][0]<=now-60: self.minute.popleft()
            if self.last and now-self.last<MIN_INTERVAL: time.sleep(MIN_INTERVAL-(now-self.last)+.05)
            elif sum(n for _,n in self.minute)+estimate<=6500: break
            else: time.sleep(max(.1,60.1-(now-self.minute[0][0])))
        self.last=time.monotonic(); self.minute.append((self.last,estimate))

    def complete(self,prompt,system=None):
        digest=hashlib.sha256(json.dumps([self.model,system,prompt]).encode("utf-8")).hexdigest()
        if self.use_cache and digest in self.cache: self.cached+=1; return self.cache[digest]
        if self.calls>=self.max_requests: self.failures+=1; raise RuntimeError("Local judge request budget exhausted")
        messages=([{"role":"system","content":system}] if system else [])+[{"role":"user","content":prompt}]
        payload={"model":self.model,"messages":messages,"temperature":0,"max_completion_tokens":1500,"response_format":{"type":"json_object"}}
        if self.model in {"openai/gpt-oss-20b","openai/gpt-oss-120b"}: payload["reasoning_effort"]="low"
        estimate=len(json.dumps(payload,ensure_ascii=False).encode("utf-8"))//3+1500
        if estimate>6500: self.failures+=1; raise RuntimeError("Judge prompt exceeds local free-tier token budget")
        for attempt in range(4):
            self._pace(estimate)
            try:
                content=request_json(self.api_key,"/chat/completions",payload,timeout=30)["choices"][0]["message"]["content"]
                json.loads(content); break
            except Exception as exc:
                detail=str(exc).lower()
                daily="per day" in detail or "(tpd)" in detail or "(rpd)" in detail
                transient=getattr(exc,"status",None) in (429,500,502,503) or "json" in detail or isinstance(exc,(ValueError,TimeoutError))
                if daily or not transient or attempt==3: self.failures+=1; raise
                print(f"[retry] transient Groq error; waiting 60s ({attempt+1}/3)",flush=True); time.sleep(60)
        self.calls+=1; self.cache[digest]=content
        CACHE.parent.mkdir(parents=True,exist_ok=True)
        CACHE.write_text(json.dumps(self.cache,ensure_ascii=False),encoding="utf-8")
        return content
