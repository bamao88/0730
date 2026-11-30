"""Show a DocFit prepare-template CLI trace in Inspect View."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from inspect_ai import Task, task
from inspect_ai.dataset import Sample
from inspect_ai.log import transcript
from inspect_ai.solver import Generate, Solver, TaskState, solver
from inspect_ai.util import span
from inspect_ai.viewer import ViewerConfig
from pydantic import JsonValue

REPOSITORY = Path(__file__).resolve().parents[2]

_RUN_FIELDS = (
    "backend",
    "status",
    "num_turns",
    "duration_ms",
    "duration_api_ms",
    "wall_duration_ms",
    "sdk_query_count",
    "harness_feedback_attempts",
    "semantic_feedback_attempts",
)
_CHECKPOINT_FIELDS = (
    "checkpoint",
    "status",
    "source_hash",
    "source_inventory_digest",
    "unit_projection_digest",
    "unit_count",
)
_TIMING_FIELDS = (
    "stage",
    "operation",
    "status",
    "started_elapsed_ms",
    "ended_elapsed_ms",
    "started_unix_ms",
    "ended_unix_ms",
    "duration_ms",
    "query_index",
    "stage_query_index",
    "query_sent_elapsed_ms",
    "prompt_kind",
    "batch_id",
    "check_name",
    "message_count",
    "tool_use_count",
    "result_num_turns",
    "result_duration_ms",
    "result_api_duration_ms",
    "result_is_error",
    "structured_status",
    "error_code",
    "error_type",
)
_SDK_FIELDS = (
    "stage",
    "query_index",
    "stage_query_index",
    "message_type",
    "elapsed_ms",
    "subtype",
    "status",
    "task_type",
    "last_tool_name",
    "stream_event_type",
    "delta_type",
    "terminal_reason",
    "stop_reason",
    "is_error",
    "has_structured_output",
    "structured_status",
    "result_text_length",
    "error_count",
    "api_error_status",
)
_PERMISSION_FIELDS = (
    "tool_name",
    "decision",
    "reason_code",
    "subagent_type",
    "duration_ms",
    "question_count",
    "option_count",
    "answered",
)
_USAGE_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
    "max_output_tokens",
)


def _read_trace(path: Path) -> dict[str, Any]:
    trace = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(trace, dict)
        or type(trace.get("schema_version")) is not int
        or trace["schema_version"] != 1
        or trace.get("architecture") != "main_agent_full_context/v1"
        or trace.get("status") not in ("complete", "failed")
    ):
        raise ValueError(f"Unsupported DocFit prepare-template trace: {path}")
    return trace


def _fields(record: object, names: tuple[str, ...]) -> dict[str, JsonValue]:
    if not isinstance(record, dict):
        return {}
    return {key: record[key] for key in names if isinstance(record.get(key), (str, int, bool))}


def _names(record: dict[str, Any], key: str) -> list[JsonValue]:
    values = record.get(key)
    return [value for value in values if isinstance(value, str)] if isinstance(values, list) else []


def _rows(trace: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = trace.get(key, [])
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"Invalid DocFit trace field: {key}")
    return rows


def _event(
    row: dict[str, Any], fields: tuple[str, ...], name_lists: tuple[str, ...] = ()
) -> dict[str, JsonValue]:
    event = _fields(row, fields)
    for key in name_lists:
        if values := _names(row, key):
            event[key] = values
    for key in ("usage", "model_usage"):
        if usage := _fields(row.get(key), _USAGE_FIELDS):
            event[key] = usage
    return event


async def record_cli_trace(path: Path) -> None:
    """Record the operational evidence in a CLI trace in the current Inspect sample."""
    trace = _read_trace(path)
    timing = _rows(trace, "timing_events")
    sdk = _rows(trace, "sdk_events")
    permissions = _rows(trace, "permission_events")
    stages: dict[str | None, None] = {}
    for row in (*timing, *sdk):
        stage = row.get("stage")
        if stage is not None and not isinstance(stage, str):
            raise ValueError("Invalid stage in DocFit trace")
        stages[stage] = None
    summary = _fields(trace, _RUN_FIELDS)
    summary["tool_uses"] = _names(trace, "tool_uses")
    summary["skills_loaded"] = _names(trace, "skills_loaded")

    async with span("DocFit CLI trace", type="docfit"):
        transcript().info({"trace": path.name, "execution": summary})
        if boundary := _fields(trace.get("unit_boundary_checkpoint"), _CHECKPOINT_FIELDS):
            transcript().info({"unit_boundary_checkpoint": boundary})
        if completion := _fields(trace.get("agent_completion"), ("checkpoint", "status")):
            transcript().info({"agent_completion": completion})
        if failure := _fields(trace.get("failure"), ("status", "origin", "code", "retryable")):
            transcript().info({"failure": failure})

        for stage in stages:
            async with span(stage or "Unscoped trace events", type="docfit"):
                for row in timing:
                    if row.get("stage") == stage:
                        transcript().info({"timing_event": _event(row, _TIMING_FIELDS)})
                messages: list[JsonValue] = [
                    _event(row, _SDK_FIELDS, ("tool_uses", "content_block_types"))
                    for row in sdk
                    if row.get("stage") == stage
                ]
                if messages:
                    transcript().info({"sdk_events": messages})
        if permissions:
            summaries: list[JsonValue] = [_fields(row, _PERMISSION_FIELDS) for row in permissions]
            transcript().info({"permission_events": summaries})


@solver
def import_cli_trace(trace: str) -> Solver:
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        await record_cli_trace(Path(trace))
        return state

    return solve


@task
def template_cli_trace(trace: str) -> Task:
    """Import a saved DocFit prepare-template trace without rerunning the Agent."""
    path = REPOSITORY / Path(trace).expanduser()
    return Task(
        dataset=[Sample(id=path.stem, input=f"Import DocFit CLI trace {path.name}")],
        solver=import_cli_trace(str(path.resolve())),
        model="none",
        viewer=ViewerConfig(trust_content=False),
    )
