"""RootScope AI — integrated Day 1–6 backend."""
from fastapi import FastAPI
from auth_api import router as auth_router
from day6_api import router as core_router
from accounts import router as accounts_router
from uploads import router as uploads_router
from day6_agent_api import create_agent_router


def create_app(data_dir=None, tool_reader=None):
    app = FastAPI(title="RootScope AI", version="6.0.0")

    @app.get("/health")
    def health():
        # Liveness only; no credentials or internal infrastructure details.
        return {"status": "ok"}

    app.include_router(auth_router)
    app.include_router(accounts_router)
    app.include_router(core_router)
    app.include_router(uploads_router)
    app.include_router(create_agent_router(data_dir, tool_reader))
    return app


app = create_app()
