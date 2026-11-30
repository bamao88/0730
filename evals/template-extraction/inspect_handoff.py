"""Inspect AI stage outcomes for the DocFit template-extraction handoff."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

from docfit.app.prepare_template import (
    _SEMANTIC_BATCH_MANIFEST,
    _UNIT_BOUNDARY_CHECKPOINT,
    PreparedTemplateTask,
    PrepareTemplateRequest,
    _ensure_post_unit_inventory,
    _ensure_semantic_batch_state,
    _load_unit_boundary_checkpoint,
    _unit_boundary_checkpoint_payload,
    _unit_boundary_feedback,
    prepare_template_task,
    run_prepare_template,
)
from docfit.tools.runtime import JsonObject, ToolFailure, atomic_write_json, read_json
from docfit.tools.service import DocFitToolService
from inspect_ai import Task, task
from inspect_ai.dataset import json_dataset
from inspect_ai.log import transcript
from inspect_ai.model import ModelOutput
from inspect_ai.scorer import match
from inspect_ai.solver import Generate, Solver, TaskState, solver
from inspect_ai.util import span

REPOSITORY = Path(__file__).resolve().parents[2]
CASES = Path(__file__).with_name("stage-replay") / "inspect-handoff-cases.json"


def _request(metadata: JsonObject, cases_dir: Path, task_root: Path) -> PrepareTemplateRequest:
    return PrepareTemplateRequest(
        school_template=cases_dir / metadata["school_template"],
        output_directory=task_root,
        school_requirements=cases_dir / metadata["school_requirements"]
        if metadata.get("school_requirements")
        else None,
        field_registry=cases_dir / metadata["field_registry"]
        if metadata.get("field_registry")
        else None,
    )


def _replay_unit_boundary(prepared: PreparedTemplateTask, proposal_path: Path) -> JsonObject | None:
    record = read_json(proposal_path)
    if record["source_sha256"] != prepared.template_sha256:
        raise ValueError("The recorded boundary proposal belongs to another source version.")
    proposal = record["proposal"]
    feedback = _unit_boundary_feedback(prepared, proposal)
    if feedback is not None:
        return feedback
    proof = _unit_boundary_checkpoint_payload(
        prepared=prepared,
        backend_name="replay",
        structured_output=proposal,
        tool_uses=(),
        skills_loaded=(),
        permission_events=(),
        session_id="",
        sdk_query_count=0,
        harness_feedback_attempts=0,
        wall_duration_ms=0,
    )
    atomic_write_json(prepared.task_root / _UNIT_BOUNDARY_CHECKPOINT, proof)
    return None


def _replay_post_unit(prepared: PreparedTemplateTask) -> JsonObject:
    checkpoint = _load_unit_boundary_checkpoint(prepared)
    inventory = _ensure_post_unit_inventory(prepared, checkpoint)
    state = _ensure_semantic_batch_state(prepared, checkpoint, inventory)
    service = DocFitToolService(task_root=prepared.task_root)
    units = []
    for unit_id in dict.fromkeys(batch.unit_id for batch in state.manifest.batches):
        evidence = service.evidence({"focus": "unit_evidence_packet", "unit_id": unit_id})
        units.append(
            {
                "unit_id": unit_id,
                "status": evidence["status"],
                "source_entry_count": evidence["summary"]["source_entry_count"],
            }
        )
    return {
        "batch_count": len(state.manifest.batches),
        "source_entry_count": len(state.manifest.required_source_entry_ids),
        "manifest_digest": state.manifest.manifest_digest,
        "tool": "docfit_evidence",
        "focus": "unit_evidence_packet",
        "units": units,
    }


@solver
def run_handoff(cases_dir: str, output_dir: str) -> Solver:
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        metadata = state.metadata
        mode = metadata.get("mode", "replay")
        if mode not in ("replay", "live"):
            raise ValueError("Sample metadata mode must be replay or live.")
        actual = await _run_sample(metadata, Path(cases_dir), Path(output_dir), mode)
        state.output = ModelOutput.from_content("docfit", actual)
        return state

    return solve


async def _run_sample(metadata: JsonObject, cases_dir: Path, output_dir: Path, mode: str) -> str:
    output_dir.mkdir(parents=True, exist_ok=True)
    if mode == "live":
        run_root = Path(mkdtemp(prefix="live-", dir=output_dir))
        return await _run_stages(metadata, cases_dir, run_root / "task", mode)
    with TemporaryDirectory(prefix="replay-", dir=output_dir) as directory:
        return await _run_stages(metadata, cases_dir, Path(directory) / "task", mode)


async def _run_stages(metadata: JsonObject, cases_dir: Path, task_root: Path, mode: str) -> str:
    request = _request(metadata, cases_dir, task_root)
    transcript().info({"mode": mode, "proposal_basis": metadata.get("proposal_basis")})
    stage = "prepare"
    try:
        async with span(stage, type="docfit"):
            prepared = await asyncio.to_thread(prepare_template_task, request)
            transcript().info({"source_sha256": prepared.template_sha256})

        stage = "unit-boundary"
        async with span(stage, type="docfit"):
            if mode == "live":
                boundary = await run_prepare_template(replace(request, until_stage="unit-boundary"))
                transcript().info(
                    {
                        "status": boundary.status,
                        "counts": boundary.counts,
                        "attempted_tools": list(boundary.tool_uses),
                        "observed_skill_calls": list(boundary.skills_loaded),
                        "proof": str(task_root / _UNIT_BOUNDARY_CHECKPOINT),
                    }
                )
            else:
                service = DocFitToolService(task_root=task_root)
                evidence = await asyncio.to_thread(service.evidence, {"focus": "document_map"})
                transcript().info(
                    {
                        "tool": "docfit_evidence",
                        "focus": "document_map",
                        "status": evidence["status"],
                        "source_entry_count": evidence["summary"]["source_entry_count"],
                    }
                )
                feedback = await asyncio.to_thread(
                    _replay_unit_boundary, prepared, cases_dir / metadata["boundary_proposal"]
                )
                if feedback is not None:
                    blockers = feedback["blockers"]
                    transcript().info(
                        {
                            "tool": "docfit_check",
                            "check": "unit_coverage",
                            "status": feedback["status"],
                            "blocker_codes": [blocker["code"] for blocker in blockers],
                        }
                    )
                    return str(feedback["failure"]["code"])
                transcript().info(
                    {
                        "tool": "docfit_check",
                        "check": "unit_coverage",
                        "status": "ok",
                    }
                )

        stage = "post-unit"
        async with span(stage, type="docfit"):
            if mode == "live":
                report = await run_prepare_template(
                    replace(request, from_stage="unit-boundary", until_stage="post-unit")
                )
                transcript().info(
                    {
                        "status": report.status,
                        "counts": report.counts,
                        "attempted_tools_through_post_unit": list(report.tool_uses),
                        "observed_skill_calls_through_post_unit": list(report.skills_loaded),
                        "manifest": str(task_root / _SEMANTIC_BATCH_MANIFEST),
                        "task_root": str(task_root),
                    }
                )
                return report.status
            result = await asyncio.to_thread(_replay_post_unit, prepared)
            transcript().info(result)
            return "handoff_ready"
    except ToolFailure as error:
        transcript().info({"stage": stage, **error.result()})
        return error.code


@task
def template_extraction_handoff(
    cases: str = str(CASES), output_dir: str = ".tmp/inspect-template-handoff"
) -> Task:
    """Check host outcomes for real Word inputs and a supplied proposal or live DocFit run."""
    cases_path = REPOSITORY / Path(cases).expanduser()
    return Task(
        dataset=json_dataset(str(cases_path)),
        solver=run_handoff(str(cases_path.parent), str(REPOSITORY / Path(output_dir).expanduser())),
        scorer=match(location="exact"),
        model="mockllm/model",
    )
