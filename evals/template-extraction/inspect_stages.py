"""Run native DocFit checkpoints as independent Inspect AI tasks."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Literal

from inspect_ai import Task, task
from inspect_ai.dataset import Sample
from inspect_ai.log import transcript
from inspect_ai.model import ModelOutput
from inspect_ai.scorer import CORRECT, INCORRECT, Score, Scorer, Target, accuracy, scorer
from inspect_ai.solver import Generate, Solver, TaskState, solver
from inspect_ai.util import span, subprocess
from inspect_ai.viewer import ViewerConfig

from inspect_trace import record_cli_trace

REPOSITORY = Path(__file__).resolve().parents[2]
TRACE = Path("work/.docfit/template-agent-execution.json")
type Stage = Literal["unit-boundary", "post-unit"]


def _trace_version(path: Path) -> tuple[int, int, int] | None:
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_ino, stat.st_mtime_ns, stat.st_size


def _cli_json(output: str) -> dict[str, Any]:
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as error:
        raise ValueError("DocFit prepare-template did not return its JSON receipt.") from error
    if not isinstance(payload, dict):
        raise ValueError("DocFit prepare-template returned an invalid JSON receipt.")
    return payload


@solver
def run_checkpoint(
    stage: Stage,
    school_template: str,
    task_root: str,
    school_requirements: str | None,
    field_registry: str | None,
) -> Solver:
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        root = (REPOSITORY / Path(task_root).expanduser()).resolve()
        command = [
            sys.executable,
            "-m",
            "docfit",
            "prepare-template",
            "--school-template",
            str(Path(school_template).expanduser()),
            "--output",
            str(root),
            "--until",
            stage,
        ]
        if stage == "post-unit":
            command.extend(["--from", "unit-boundary"])
        for option, path in (
            ("--school-requirements", school_requirements),
            ("--field-registry", field_registry),
        ):
            if path is not None:
                command.extend([option, str(Path(path).expanduser())])

        async with span(stage, type="docfit"):
            trace_path = root / TRACE
            before = _trace_version(trace_path)
            result = await subprocess(command, cwd=REPOSITORY)
            after = _trace_version(trace_path)
            trace_updated = after is not None and after != before
            transcript().info({"exit_code": result.returncode, "trace_updated": trace_updated})
            if trace_updated:
                await record_cli_trace(trace_path)

            receipt = _cli_json(result.stdout if result.success else result.stderr)
            if result.success:
                counts = receipt.get("counts", {})
                observed = receipt.get("status", "unknown")
                checkpoint = counts.get("checkpoint")
                outcome = f"{observed}:{checkpoint}" if checkpoint else observed
                transcript().info(
                    {
                        "status": observed,
                        "counts": counts,
                        "source_sha256": receipt.get("template_sha256"),
                        "task_root": str(root),
                    }
                )
            else:
                failure = receipt.get("failure", {})
                outcome = failure.get("code", "unknown_cli_failure")
                transcript().info(
                    {
                        "status": receipt.get("status"),
                        "code": outcome,
                        "origin": failure.get("origin"),
                    }
                )
            state.output = ModelOutput.from_content("none", str(outcome))
        return state

    return solve


@scorer(metrics=[accuracy()])
def checkpoint_outcome() -> Scorer:
    async def score(state: TaskState, target: Target) -> Score:
        observed = state.output.completion
        return Score(
            value=CORRECT if observed == target.text else INCORRECT,
            answer=observed,
            explanation=f"Expected DocFit CLI outcome: {target.text}",
        )

    return score


def _stage_task(
    stage: Stage,
    school_template: str,
    task_root: str,
    school_requirements: str | None,
    field_registry: str | None,
    expected: str | None,
) -> Task:
    return Task(
        dataset=[
            Sample(
                id=stage,
                input=f"Run DocFit's {stage} checkpoint on {Path(school_template).name}.",
                target=expected if expected is not None else f"checkpointed:{stage}",
            )
        ],
        solver=run_checkpoint(
            stage, school_template, task_root, school_requirements, field_registry
        ),
        scorer=checkpoint_outcome(),
        model="none",
        viewer=ViewerConfig(trust_content=False),
    )


@task
def unit_boundary(
    school_template: str,
    task_root: str,
    school_requirements: str | None = None,
    field_registry: str | None = None,
    expected: str | None = None,
) -> Task:
    """Run prepare-template through the unit-boundary checkpoint."""
    return _stage_task(
        "unit-boundary", school_template, task_root, school_requirements, field_registry, expected
    )


@task
def post_unit(
    school_template: str,
    task_root: str,
    school_requirements: str | None = None,
    field_registry: str | None = None,
    expected: str | None = None,
) -> Task:
    """Resume a DocFit task from unit-boundary through post-unit."""
    return _stage_task(
        "post-unit", school_template, task_root, school_requirements, field_registry, expected
    )
