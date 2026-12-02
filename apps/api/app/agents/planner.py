"""Planner agent: objective -> validated research plan (task DAG)."""

from __future__ import annotations

from typing import Any

from app.agents.prompts import PLANNER_SYSTEM, envelope
from app.agents.schemas import ResearchPlan
from app.orchestration.budget import RunLimits
from app.orchestration.task_graph import PlanValidationError, validate_plan
from app.providers.client import LLMClient


class PlannerAgent:
    """Input: objective, instructions, preferences, limits. Output: validated :class:`ResearchPlan`.

    Failure handling: an invalid plan (cycle, duplicate ids, unknown tools, too many tasks) is sent
    back once with the validation errors; a second invalid plan fails the run.
    """

    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    async def run(
        self, *, objective: str, instructions: str, preferences: dict[str, Any], limits: RunLimits
    ) -> tuple[ResearchPlan, list[str]]:
        data = {
            "objective": objective,
            "additional_instructions": instructions,
            "source_preferences": preferences.get("source_preferences", []),
            "date_constraints": preferences.get("date_constraints"),
            "max_tasks": limits.max_tasks,
            "available_tools": ["web_search", "fetch_page", "calculator"],
        }
        task = f"Create a research plan with at most {limits.max_tasks} subtasks."
        rejected: list[str] = []
        for _ in range(2):
            prompt = envelope(task, data)
            plan = await self.llm.structured(
                system=PLANNER_SYSTEM, user=prompt, schema=ResearchPlan, purpose="planner"
            )
            try:
                validate_plan(plan, max_tasks=limits.max_tasks)
                return plan, rejected
            except PlanValidationError as exc:
                rejected.extend(exc.problems)
                data["previous_plan_problems"] = exc.problems
                task = (
                    "Your previous plan was invalid. Fix these problems and return a corrected plan: "
                    + "; ".join(exc.problems)
                )
        raise PlanValidationError(rejected)
