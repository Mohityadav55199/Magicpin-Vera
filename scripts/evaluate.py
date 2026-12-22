"""Start an isolated local bot and run a real free-tier Groq judge evaluation."""
import argparse
import os
from pathlib import Path
import sys
import threading

from vera.config import load_env
from vera.engine import Engine
from serve import create_server
from scripts import run_judge


def main():
    load_env()
    ap=argparse.ArgumentParser(description="Evaluate against the supplied judge, using Groq free-tier configuration in .env.")
    ap.add_argument("--quick",action="store_true",help="Quick 2–3-message smoke score before the full run.")
    ap.add_argument("--bot-offline",action="store_true",help="Disable Groq selection in the bot while retaining a real Groq judge.")
    args=ap.parse_args()
    if not os.getenv("GROQ_API_KEY"): ap.error("Add your private free-plan GROQ_API_KEY to the local .env file first.")
    if args.bot_offline: os.environ["VERA_GROQ_ENABLED"]="0"
    # Fresh local state for each independent scored run; never touch a deployed service.
    os.environ["VERA_DB_PATH"]=":memory:"
    engine=Engine(); server=create_server("127.0.0.1",0,engine)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    os.environ["BOT_URL"]=f"http://127.0.0.1:{server.server_port}"
    sys.argv=["run_judge.py","--scenario","phase2_short" if args.quick else "full_evaluation","--fixture-clock","--include-customers","--max-requests","5" if args.quick else "30","--report",str(Path(__file__).resolve().parents[1]/"reports"/"judge_scores.json"),"--target-percent","85"]
    print("Local Groq-scored evaluation started. No key is printed. Free-tier throttling may take several minutes.",flush=True)
    try: run_judge.main()
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5); engine.db.close()


if __name__=="__main__": main()
