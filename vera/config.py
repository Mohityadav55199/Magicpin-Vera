"""Load only the project's supported settings from a local, ignored .env file."""
import os
from pathlib import Path

SETTINGS={"GROQ_API_KEY","GROQ_MODEL","GROQ_JUDGE_MODEL","VERA_GROQ_ENABLED","VERA_DB_PATH","VERA_HOST",
          "PORT","BOT_URL","VERA_TEAM_NAME","VERA_MEMBER_NAME","VERA_CONTACT_EMAIL","VERA_SUBMITTED_AT"}


def load_env(path: Path|None=None) -> None:
    file=path if path is not None else Path(__file__).resolve().parents[1]/".env"
    if not file.is_file(): return
    for raw in file.read_text(encoding="utf-8-sig").splitlines():
        line=raw.strip()
        if not line or line.startswith("#") or "=" not in line: continue
        name,value=(x.strip() for x in line.split("=",1))
        if name not in SETTINGS: continue
        if len(value)>=2 and value[0]==value[-1] and value[0] in "\"'": value=value[1:-1]
        # Shell environment takes precedence, even when intentionally set to empty.
        os.environ.setdefault(name,value)
