from __future__ import annotations

import json
from importlib import import_module
from pathlib import Path

import pytest
from inspect_ai import eval as inspect_eval
from inspect_ai.event import InfoEvent, SpanBeginEvent
from inspect_ai.log import EvalLog, read_eval_log
from inspect_ai.scorer import INCORRECT
from inspect_ai.util import ExecResult

EXPORTER = Path(__file__).resolve().parents[2] / "evals/template-extraction/inspect_trace.py"


def _export(tmp_path: Path, trace: dict[str, object]) -> EvalLog:
    trace_path = tmp_path / "template-agent-execution.json"
    trace_path.write_text(json.dumps(trace), encoding="utf-8")
    [log] = inspect_eval(
        str(EXPORTER),
        task_args={"trace": str(trace_path)},
        log_dir=str(tmp_path / "logs"),
        model=None,
        display="none",
    )
    return read_eval_log(log.location)


def test_trace_export_records_both_stage_spans_and_failure_metadata(tmp_path: Path) -> None:
    raw_content = "private-source-content-for-redaction-test"
    log = _export(
        tmp_path,
        {
            "schema_version": 1,
            "architecture": "main_agent_full_context/v1",
            "status": "failed",
            "timing_events": [
                {
                    "stage": "unit-boundary",
                    "operation": "harness_feedback_check",
                    "status": "ok",
                    "duration_ms": 60,
                },
                {
                    "stage": "post-unit",
                    "operation": "sdk_query",
                    "status": "response_invalid",
                    "duration_ms": 90,
                },
            ],
            "sdk_events": [
                {
                    "stage": "post-unit",
                    "message_type": "AssistantMessage",
                    "tool_uses": ["docfit_evidence"],
                    "text": raw_content,
                },
            ],
            "permission_events": [
                {
                    "tool_name": "docfit_evidence",
                    "decision": "allow",
                    "input_summary": {"content": raw_content},
                },
            ],
            "unit_boundary_checkpoint": {
                "checkpoint": "unit-boundary",
                "status": "ok",
                "unit_count": 1,
                "resolved_units": [{"text": raw_content}],
            },
            "agent_completion": {"status": "needs_input", "needs_input": [raw_content]},
            "failure": {
                "status": "error",
                "origin": "agent",
                "code": "semantic_batch_result_invalid",
                "message": raw_content,
            },
        },
    )
    assert log.status == "success"
    assert log.eval.model == "none/none"
    assert log.samples
    [sample] = log.samples
    stages = [event.name for event in sample.events if isinstance(event, SpanBeginEvent)]
    assert {"DocFit CLI trace", "unit-boundary", "post-unit"} <= set(stages)
    details = [event.data for event in sample.events if isinstance(event, InfoEvent)]
    assert {
        "timing_event": {
            "stage": "post-unit",
            "operation": "sdk_query",
            "status": "response_invalid",
            "duration_ms": 90,
        },
    } in details
    assert {
        "sdk_events": [
            {
                "stage": "post-unit",
                "message_type": "AssistantMessage",
                "tool_uses": ["docfit_evidence"],
            },
        ],
    } in details
    assert {"permission_events": [{"tool_name": "docfit_evidence", "decision": "allow"}]} in details
    assert {
        "failure": {"status": "error", "origin": "agent", "code": "semantic_batch_result_invalid"},
    } in details
    assert raw_content not in log.model_dump_json()


def test_trace_export_reports_an_unrelated_log_as_an_inspect_error(tmp_path: Path) -> None:
    log = _export(tmp_path, {"schema_version": 1, "status": "complete"})
    assert log.status == "error"
    assert log.error is not None
    assert "Unsupported DocFit prepare-template trace" in log.error.message


def test_failed_post_unit_scores_cli_result_without_importing_stale_boundary_trace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(EXPORTER.parent))
    stages = import_module("inspect_stages")
    task_root = tmp_path / "task"
    old_trace = task_root / stages.TRACE
    old_trace.parent.mkdir(parents=True)
    old_trace.write_text("Stale boundary trace must not be opened.", encoding="utf-8")

    async def failed_prepare(command: list[str], *, cwd: Path) -> ExecResult[str]:
        assert command[1:4] == ["-m", "docfit", "prepare-template"]
        assert command[-4:] == ["--until", "post-unit", "--from", "unit-boundary"]
        assert cwd == EXPORTER.parents[2]
        return ExecResult(
            success=False,
            returncode=2,
            stdout="",
            stderr=json.dumps(
                {
                    "status": "error",
                    "failure": {"origin": "environment", "code": "agent_backend_not_configured"},
                }
            ),
        )

    monkeypatch.setattr(stages, "subprocess", failed_prepare)
    [log] = inspect_eval(
        stages.post_unit(school_template="school-template.docx", task_root=str(task_root)),
        model=None,
        log_dir=str(tmp_path / "logs"),
        display="none",
    )
    assert log.status == "success"
    assert log.samples
    [sample] = log.samples
    assert sample.scores
    score = sample.scores["checkpoint_outcome"]
    assert score.answer == "agent_backend_not_configured"
    assert score.value == INCORRECT
    assert {"exit_code": 2, "trace_updated": False} in [
        event.data for event in sample.events if isinstance(event, InfoEvent)
    ]
