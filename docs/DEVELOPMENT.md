# Development and submission checklist

## 1. Prerequisites

Python 3.12+ (verified on Windows Python 3.14). The default server and tests use only the standard library. No pip install, paid API, Redis, database server or GPU is required. The optional FastAPI adapter requires `requirements.txt`; it is not the verified deployment runtime.

## 2. Start server locally

From the project directory, PowerShell:

```powershell
$env:PYTHONUTF8='1'
$env:VERA_GROQ_ENABLED='0'
python -B serve.py
```

In a separate terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8080/v1/healthz
Invoke-RestMethod http://127.0.0.1:8080/v1/metadata
```

## 3. Checks that need no key and no installs

```powershell
$env:PYTHONUTF8='1'
$env:VERA_GROQ_ENABLED='0'
python -B -m unittest discover -s tests -p "test_[cghm]*.py"
python -B -m scripts.api_check
python -B -m scripts.protocol_smoke
python -B -m scripts.offline_evaluate
python -B -m scripts.generate_submission
```

| Command | What it covers |
|---|---|
| `tests/` | Storage, consent, dedup, grounding, conversation flow, malformed contexts, HTTP |
| `scripts.api_check` | All six endpoints over HTTP: warmup volume, concurrency, bad input, latency, teardown |
| `scripts.protocol_smoke` | The supplied judge's four protocol scenarios, without an LLM |
| `scripts.offline_evaluate` | 100 expanded triggers; writes `reports/evaluation_report.json` |
| `scripts.generate_submission` | Writes the 30 records in `submission.jsonl` |

`tests/test_bot.py` covers the optional FastAPI adapter and needs `requirements-dev.txt`.

## 4. Scoring with a real judge (Groq free plan)

Copy `.env.example` to `.env` and set `GROQ_API_KEY`. Never commit or paste the key. Then:

```powershell
python -B -m scripts.check_groq                       # verify the key
python -B -m scripts.round_eval --dry trg_010         # preview messages, no quota used
python -B -m scripts.round_eval trg_010 unseen_01     # score a chosen subset
python -B -m scripts.evaluate --bot-offline           # all 25 seed triggers over HTTP
```

- Results go to `reports/judge_scores.json`. A subset round is for development only; never report it as a final score.
- Requests are at least 35 seconds apart, so 25 messages take about 15 minutes.
- Scores are cached by judge model, scoring prompt, message and contexts together, so any changed message is judged again. Use `python -B -m scripts.run_judge --no-cache` with a running server to ignore the cache.
- The runner stops on a judge failure instead of using the simulator's heuristic fallback.
- The supplied simulator offers each trigger once, but the bot sends one message per recipient per tick. The runner offers held-back triggers again so all 25 are judged. The scorer and rubric are unchanged.
- The fixture clock is set to 26 April 2026 because the seed triggers have expired since.
- The local judge is not shown digest items, review themes, history or customer aggregates, so it can mark true facts as unverified.

Leave `VERA_GROQ_ENABLED=0`. In three test rewrites, `gpt-oss-20b` made messages worse, and free per-minute limits cannot cover a full tick.

## 5. Deployment

### Render (use this one)

1. Sign in at https://render.com with GitHub.
2. Choose **New > Blueprint** and select the `Magicpin-Vera` repository. Render reads `render.yaml`, which selects the free plan.
3. Enter `VERA_CONTACT_EMAIL` when asked, then choose **Deploy Blueprint**. No Groq key is needed.
4. When the service is live, copy its address and open `https://YOUR-URL/v1/healthz`. It should show `"status": "ok"`.
5. Test it: `python -B -m scripts.api_check https://YOUR-URL --yes`. This wipes the bot's stored data, so never run it during judging.
6. Free services sleep when idle. Set a free uptime monitor to open `/v1/healthz` every 5 minutes.

Contexts and conversations are held in memory, so a restart or redeploy clears them. Endpoints have no authentication, because the judge sends none; do not load real merchant data.

### Vercel (not suitable for this bot)

Vercel runs code as short-lived functions that do not reliably share memory. The judge sends the facts first and asks for messages later, and the second request may reach a copy that never saw those facts. Using Vercel would need an external database and a different server entry point.

## 6. Submission

Follow [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md).

## Design limitations

- Messages come from written composers, so a new trigger kind gets the general composer: grounded, but less specific.
- Regional languages beyond Hindi-English get a short local closing phrase, not a full translation.
- The local judge is shown only part of each context. It cannot see digests, review themes or customer totals, so it sometimes marks true figures as unsupported. Those figures are kept only where they drive the advice.
- Local scores are estimates from one free model, not official scores.
