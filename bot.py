"""Optional FastAPI adapter; dependency-free server available via serve.py."""
from vera.engine import Engine
from vera.planner import plan_message
from vera.store import Store
from vera.groq_client import GroqSelector
from vera.config import load_env


def compose(category: dict, merchant: dict, trigger: dict, customer: dict | None = None) -> dict:
    """Repeatable, no-network composition contract for canonical file submissions."""
    return plan_message(category, merchant, trigger, customer).output()


def create_app(store: Store | None = None, selector: GroqSelector | None = None):
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse

    engine = Engine(store, selector)
    app = FastAPI(title="Merchant Engagement Bot", version="0.2.0")
    app.state.store, app.state.groq = engine.db, engine.groq

    # Separate sync handlers keep CPU / network work away from an async event loop.
    def healthz():
        status, body = engine.healthz(); return JSONResponse(status_code=status, content=body)
    def metadata():
        status, body = engine.metadata(); return JSONResponse(status_code=status, content=body)
    def context(body: dict):
        status, result = engine.push_context(body); return JSONResponse(status_code=status, content=result)
    def tick(body: dict):
        status, result = engine.tick(body); return JSONResponse(status_code=status, content=result)
    def reply(body: dict):
        status, result = engine.reply(body); return JSONResponse(status_code=status, content=result)
    def teardown():
        status, body = engine.teardown(); return JSONResponse(status_code=status, content=body)

    from fastapi.exceptions import RequestValidationError
    @app.exception_handler(RequestValidationError)
    async def bad_request(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=400, content={"accepted":False,"reason":"invalid_request"})

    app.add_api_route("/v1/healthz", healthz, methods=["GET"])
    app.add_api_route("/v1/metadata", metadata, methods=["GET"])
    app.add_api_route("/v1/context", context, methods=["POST"])
    app.add_api_route("/v1/tick", tick, methods=["POST"])
    app.add_api_route("/v1/reply", reply, methods=["POST"])
    app.add_api_route("/v1/teardown", teardown, methods=["POST"])
    return app


try:
    import fastapi
except ModuleNotFoundError:
    app = None  # use serve.py; no dependency installation is necessary
else:
    load_env()
    app = create_app()
