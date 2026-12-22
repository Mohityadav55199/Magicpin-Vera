"""Small Groq API transport with a truthful app identifier and safe diagnostics."""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE="https://api.groq.com/openai/v1"
USER_AGENT="VeraChallenge/0.3"


class GroqAPIError(RuntimeError):
    def __init__(self,status,detail):
        self.status=status
        super().__init__(f"Groq HTTP {status}: {detail}" if status else f"Groq connection error: {detail}")


def safe_detail(error: HTTPError,key: str) -> str:
    try:
        raw=error.read(8192).decode("utf-8",errors="replace")
        try:
            parsed=json.loads(raw); detail=str(parsed.get("error",{}).get("message") or parsed.get("message") or error.reason)
        except (ValueError,AttributeError):
            if "1010" in raw and ("cloudflare" in raw.lower() or "error code" in raw.lower()): detail="Cloudflare error 1010: HTTP client signature blocked before Groq API processing."
            elif "cloudflare" in raw.lower(): detail="Cloudflare access restriction. Check Groq service access and supported client configuration."
            elif "<html" in raw.lower() or "<!doctype" in raw.lower(): detail="Non-JSON access-denied response from an intermediary."
            else: detail=raw or str(error.reason)
    except Exception: detail=str(error.reason)
    if key: detail=detail.replace(key,"[REDACTED]")
    detail=re.sub(r"gsk_[A-Za-z0-9_-]+","[REDACTED]",detail)
    return " ".join(detail.split())[:400]


def request_json(key: str, path: str, payload: dict|None=None, *, timeout: float=15, opener=None) -> dict:
    # Use a recognizable application header; never impersonate a browser or another client.
    req=Request(BASE+path,data=json.dumps(payload).encode("utf-8") if payload is not None else None,
                headers={"Authorization":"Bearer "+key,"Content-Type":"application/json","Accept":"application/json","User-Agent":USER_AGENT},
                method="POST" if payload is not None else "GET")
    try:
        with (opener or urlopen)(req,timeout=timeout) as response: return json.loads(response.read())
    except HTTPError as exc: raise GroqAPIError(exc.code,safe_detail(exc,key)) from None
    except URLError as exc: raise GroqAPIError(None,str(exc.reason).replace(key,"[REDACTED]") if key else str(exc.reason)) from None


def preflight(key: str, model: str) -> None:
    models=request_json(key,"/models",timeout=15)
    available={x.get("id") for x in models.get("data",[]) if isinstance(x,dict)}
    print("[PASS] Groq model-list API reachable and authenticated.",flush=True)
    if available and model not in available:
        raise GroqAPIError(403,f"Configured judge model {model!r} is not in the available model list. Check your project's model permissions.")
    payload={"model":model,"messages":[{"role":"user","content":"Return the JSON object {\"ready\": true} and nothing else."}],"response_format":{"type":"json_object"},"temperature":0,"max_completion_tokens":200}
    if model in {"openai/gpt-oss-20b","openai/gpt-oss-120b"}: payload["reasoning_effort"]="low"
    result=request_json(key,"/chat/completions",payload,timeout=30)
    try: ready=json.loads(result["choices"][0]["message"]["content"]).get("ready") is True
    except (TypeError,KeyError,IndexError,ValueError,AttributeError): ready=False
    if not ready: raise GroqAPIError(None,"The completion endpoint responded, but did not produce the expected preflight JSON.")
    print(f"[PASS] Groq judge completion succeeded: {model}",flush=True)
