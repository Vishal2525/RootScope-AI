"""Local development-only endpoints. Do not expose to untrusted clients."""
from fastapi import APIRouter, FastAPI, HTTPException
from day5_evaluation import EvalRequest, evaluate_case
from day5_observability import span, metrics

router = APIRouter(prefix="/day5", tags=["Day 5"])

@router.post("/evaluate")
def evaluate(request: EvalRequest):
    with span("offline_evaluation"):
        try:
            return evaluate_case(request)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

@router.get("/metrics")
def get_metrics():
    return metrics()

def install_day5(app: FastAPI):
    # Explicitly local/dev only. Add real auth before exposing publicly.
    app.include_router(router)
