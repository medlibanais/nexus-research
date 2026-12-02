from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import ContainerDep, PrincipalDep
from app.core.config import REPO_ROOT
from app.core.errors import FeatureUnavailable
from app.evaluation.rubric import RubricConfig
from app.orchestration.budget import DEPTH_PRESETS

router = APIRouter(tags=["system"])
RESULTS_DIR = REPO_ROOT / "evaluations" / "results"


@router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
async def ready(container: ContainerDep) -> dict[str, str]:
    try:
        async with container.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        raise FeatureUnavailable("Database is not reachable.") from exc
    return {"status": "ready"}


@router.get("/config/research")
async def research_config(_: PrincipalDep) -> dict[str, Any]:
    """Depth presets and rubric so the UI shows the limits each mode actually applies."""
    return {
        "depth_presets": {k: v.model_dump() for k, v in DEPTH_PRESETS.items()},
        "rubric": RubricConfig().model_dump(),
    }


@router.get("/benchmarks")
async def benchmarks(_: PrincipalDep) -> dict[str, Any]:
    """Committed benchmark results produced by evaluations/runners (never generated on request)."""
    latest = RESULTS_DIR / "latest.json"
    if not latest.exists():
        return {"available": False, "message": "No benchmark results have been generated yet."}
    return {"available": True, **json.loads(latest.read_text(encoding="utf-8"))}
