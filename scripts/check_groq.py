"""Check the private Groq configuration with one model list and one tiny completion."""
import os
from vera.config import load_env
from vera.groq_transport import preflight,GroqAPIError


def main():
    load_env(); key=os.getenv("GROQ_API_KEY")
    if not key: raise SystemExit("GROQ_API_KEY is missing; edit your private .env file.")
    try: preflight(key,os.getenv("GROQ_JUDGE_MODEL","openai/gpt-oss-120b"))
    except (GroqAPIError,TimeoutError,ValueError) as exc: raise SystemExit(f"[ERROR] {exc}")
    print("Connection verified. You can now run python -B -m scripts.evaluate.")


if __name__=="__main__": main()
