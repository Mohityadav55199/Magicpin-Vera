"""Run the supplied judge's unscored 'all' scenario against a local server.

The source judge is unchanged. Scoring is intentionally unavailable here.
"""
import os
import threading
from unittest.mock import patch
import judge_simulator as judge
from serve import create_server
from vera.engine import Engine
from vera.groq_client import GroqSelector
from vera.store import Store


class NoNetworkJudge(judge.LLMProvider):
    def name(self): return "offline protocol verification only"
    def complete(self,*args,**kwargs):
        raise RuntimeError("Live LLM scoring requires an explicitly configured free Groq key")


def main():
    with patch.dict(os.environ,{"VERA_GROQ_ENABLED":"0"}): engine=Engine(Store(),GroqSelector(""))
    server=create_server("127.0.0.1",0,engine); thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    judge.BOT_URL=f"http://127.0.0.1:{server.server_port}"
    try:
        sim=judge.JudgeSimulator(NoNetworkJudge())
        success=sim.run("all")
        assert not sim.all_scores, "No score should be produced during protocol-only smoke testing"
        assert engine.groq.calls==0
        print("PROTOCOL ONLY: no judge LLM score and no network API calls.")
        raise SystemExit(0 if success else 1)
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5); engine.db.close()


if __name__=="__main__": main()
