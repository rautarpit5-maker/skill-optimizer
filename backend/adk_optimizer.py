"""Multi-agent skill optimizer built on Google ADK.

Agents
  Executor  - runs the skill against a scenario, scores the output, drafts scenarios
  Analyst   - diagnoses failures and picks ONE mutation strategy (structured output)
  Mutator   - applies ONE targeted edit to the skill prompt (structured output)

ADK imports are lazy so the API layer and tests work without ADK installed.
"""
from __future__ import annotations

import asyncio
import os
import re
import uuid
from typing import AsyncIterator, Callable, Literal

from pydantic import BaseModel, Field

DEFAULT_MODEL = "gemini-3.8-flash"
SUGGESTED_MODELS = ["gemini-3.8-flash", "gemini-3.1-pro-preview"]
APP_NAME = "skill_optimizer"
MODEL_RE = re.compile(r"^(models/)?gemini[\w.\-]*$")
MAX_OUTPUT_CHARS = 6000

Strategy = Literal["add_example", "add_constraint", "restructure", "add_edge_case"]


# --------------------------------------------------------------------------- #
# Schemas
# --------------------------------------------------------------------------- #
class Scenario(BaseModel):
    id: str
    name: str
    prompt: str


class Criterion(BaseModel):
    id: str
    question: str = Field(description="A yes/no question about the output")


class AnalysisOutput(BaseModel):
    scenarios: list[Scenario]
    evals: list[Criterion]


class CriterionScore(BaseModel):
    criterion_id: str
    passed: bool
    reason: str


class ScoreOutput(BaseModel):
    results: list[CriterionScore]


class Diagnosis(BaseModel):
    root_cause: str
    strategy: Strategy
    recommendation: str


class Mutation(BaseModel):
    change_summary: str
    new_skill_md: str


# --------------------------------------------------------------------------- #
# Model helpers
# --------------------------------------------------------------------------- #
def get_default_model() -> str:
    return os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL


def validate_model(model: str | None) -> str:
    """Return a usable model id; raise ValueError if it doesn't look like Gemini."""
    if not model or not model.strip():
        return get_default_model()
    model = model.strip()
    if not MODEL_RE.match(model):
        raise ValueError(f"'{model}' is not a Gemini model id")
    return model


# --------------------------------------------------------------------------- #
# Run result
# --------------------------------------------------------------------------- #
class RunResult(BaseModel):
    score: float
    passed: int
    total: int
    failures: list[dict]


# --------------------------------------------------------------------------- #
# Optimizer
# --------------------------------------------------------------------------- #
class SkillOptimizer:
    def __init__(self, model: str | None = None):
        self.model = validate_model(model)

    # ---- low-level ADK call ------------------------------------------------
    async def _call(self, name: str, instruction: str, prompt: str, schema=None):
        from google.adk.agents import LlmAgent
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types

        kwargs = {"output_schema": schema} if schema else {}
        agent = LlmAgent(name=name, model=self.model, instruction=instruction, **kwargs)
        service = InMemorySessionService()
        runner = Runner(agent=agent, app_name=APP_NAME, session_service=service)
        sid = uuid.uuid4().hex
        await service.create_session(app_name=APP_NAME, user_id="u", session_id=sid)
        message = types.Content(role="user", parts=[types.Part(text=prompt)])

        text = ""
        async for event in runner.run_async(user_id="u", session_id=sid, new_message=message):
            if event.is_final_response() and event.content and event.content.parts:
                text = "".join(p.text or "" for p in event.content.parts)
        if schema:
            return schema.model_validate_json(_strip_fences(text))
        return text

    # ---- Executor ----------------------------------------------------------
    async def analyze(self, skill_md: str) -> AnalysisOutput:
        out = await self._call(
            "executor",
            "You design evaluations for agent skills. Given a SKILL.md, produce 3-4 diverse, "
            "realistic test scenarios (ids s1, s2...) a user might send, and 4-6 binary yes/no "
            "evaluation criteria (ids e1, e2...) that a good output must satisfy. Each criterion "
            "must be objectively checkable from the output alone.",
            f"SKILL.md:\n\n{skill_md}",
            AnalysisOutput,
        )
        return out

    async def _execute(self, skill_md: str, scenario: Scenario) -> str:
        return await self._call(
            "executor_run",
            f"Follow this skill exactly when answering the user.\n\n{skill_md}",
            scenario.prompt,
        )

    async def _score(self, output: str, scenario: Scenario, evals: list[Criterion]) -> ScoreOutput:
        criteria = "\n".join(f"- {c.id}: {c.question}" for c in evals)
        return await self._call(
            "executor_scorer",
            "You are a strict grader. For each criterion answer passed=true only if the output "
            "clearly satisfies it. Give a one-sentence reason. Return one result per criterion id.",
            f"Scenario: {scenario.prompt}\n\nOutput:\n{output[:MAX_OUTPUT_CHARS]}\n\nCriteria:\n{criteria}",
            ScoreOutput,
        )

    async def _run_scenario(self, skill_md, scenario, evals):
        output = await self._execute(skill_md, scenario)
        scored = await self._score(output, scenario, evals)
        by_id = {r.criterion_id: r for r in scored.results}
        rows = []
        for c in evals:
            r = by_id.get(c.id)
            rows.append(
                {
                    "scenario_id": scenario.id,
                    "scenario_name": scenario.name,
                    "criterion_id": c.id,
                    "question": c.question,
                    "passed": bool(r and r.passed),
                    "reason": r.reason if r else "No score returned",
                    "output_excerpt": output[:800],
                }
            )
        return rows

    async def run_and_score(self, skill_md, scenarios, evals) -> RunResult:
        groups = await asyncio.gather(*(self._run_scenario(skill_md, s, evals) for s in scenarios))
        rows = [r for g in groups for r in g]
        passed = sum(r["passed"] for r in rows)
        total = len(rows) or 1
        return RunResult(
            score=passed / total,
            passed=passed,
            total=len(rows),
            failures=[r for r in rows if not r["passed"]],
        )

    # ---- Analyst / Mutator -------------------------------------------------
    async def diagnose(self, skill_md: str, result: RunResult) -> Diagnosis:
        failures = "\n\n".join(
            f"[{f['scenario_name']}] {f['question']}\nReason: {f['reason']}\nOutput: {f['output_excerpt']}"
            for f in result.failures[:12]
        )
        return await self._call(
            "analyst",
            "You diagnose why a skill prompt fails its evaluations. Find the single most common "
            "root cause and pick ONE strategy: add_example, add_constraint, restructure, or "
            "add_edge_case. Recommend one concrete change.",
            f"Current SKILL.md:\n{skill_md}\n\nFailures:\n{failures}",
            Diagnosis,
        )

    async def mutate(self, skill_md: str, diagnosis: Diagnosis) -> Mutation:
        return await self._call(
            "mutator",
            "You edit skill prompts. Make EXACTLY ONE targeted change following the diagnosis. "
            "Keep the YAML frontmatter and everything unrelated unchanged. Return the full new "
            "SKILL.md and a one-line summary of the change.",
            f"Current SKILL.md:\n{skill_md}\n\nStrategy: {diagnosis.strategy}\n"
            f"Root cause: {diagnosis.root_cause}\nRecommendation: {diagnosis.recommendation}",
            Mutation,
        )

    # ---- Loop --------------------------------------------------------------
    async def optimize(
        self,
        skill_md: str,
        scenarios: list[Scenario],
        evals: list[Criterion],
        max_rounds: int = 20,
        target: float = 0.95,
        should_stop: Callable[[], bool] = lambda: False,
    ) -> AsyncIterator[dict]:
        yield {"type": "status", "message": "Running baseline"}
        baseline = await self.run_and_score(skill_md, scenarios, evals)
        yield {"type": "baseline", "score": baseline.score, "passed": baseline.passed, "total": baseline.total}

        best_md, best = skill_md, baseline
        changelog: list[dict] = []
        history = [{"round": 0, "score": baseline.score, "best": baseline.score, "kept": True}]
        stopped = False

        for rnd in range(1, max_rounds + 1):
            if should_stop():
                stopped = True
                break
            if best.score >= target or not best.failures:
                break
            yield {"type": "round_start", "round": rnd}

            diagnosis = await self.diagnose(best_md, best)
            yield {"type": "analysis", "round": rnd, "strategy": diagnosis.strategy, "root_cause": diagnosis.root_cause}

            mutation = await self.mutate(best_md, diagnosis)
            candidate = mutation.new_skill_md.strip() + "\n"
            valid = bool(candidate.strip()) and candidate != best_md and (
                not best_md.startswith("---") or candidate.startswith("---")
            )
            yield {"type": "mutation", "round": rnd, "summary": mutation.change_summary, "valid": valid}

            kept, score = False, best.score
            if valid:
                result = await self.run_and_score(candidate, scenarios, evals)
                score = result.score
                if result.score > best.score:
                    kept, best_md, best = True, candidate, result
            changelog.append(
                {
                    "round": rnd,
                    "strategy": diagnosis.strategy,
                    "change": mutation.change_summary,
                    "root_cause": diagnosis.root_cause,
                    "score": score,
                    "kept": kept,
                }
            )
            history.append({"round": rnd, "score": score, "best": best.score, "kept": kept})
            yield {"type": "round_result", "round": rnd, "score": score, "best_score": best.score, "kept": kept}

        yield {
            "type": "done",
            "stopped": stopped,
            "baseline_score": baseline.score,
            "final_score": best.score,
            "final_skill_md": best_md,
            "changelog": changelog,
            "history": history,
        }


def _strip_fences(text: str) -> str:
    text = text.strip()
    return re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
