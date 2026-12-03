#!/usr/bin/env python3
"""Check local Eval assets without running an Agent, scoring, or writing a report."""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import yaml

from docfit.evals.final_generation import (
    DEFAULT_FINAL_GENERATION_BASE_ROOT,
    DEFAULT_FINAL_GENERATION_SCHOOL_IDS,
    DEFAULT_FINAL_GENERATION_STUDENT_IDS,
    FINAL_GENERATION_QUALITY_GOLD_FOLDERS,
    FinalGenerationEvalInputError,
    _check_input_package,
    _CheckFailure,
)
from docfit.evals.student_content import GOLD_FILENAME
from docfit.template.source_entries import CanonicalSourceInventory
from docfit.template.source_order import SOURCE_ORDER_VERSION
from docfit.template.source_spans import (
    ResolvedSourceSpan,
    parse_source_span_ref,
    resolve_source_span,
)
from docfit.template.unit_source import INITIAL_INVENTORY_SCHEMA
from docfit.tools.package import validate_docx_package
from docfit.tools.runtime import ToolFailure, sha256_file, sha256_json

REPOSITORY = Path(__file__).resolve().parents[1]
DEFAULT_PILOT = Path(".tmp/inspect-ai-phase0-njau-cover-evidence/pilot.yaml")
PILOT_VERSION = "docfit-template-extraction-pilot/v1"
SOURCE_PROOF_VERSION = "docfit-template-extraction-source-equivalence/v1"
REPORT_VERSION = "docfit-eval-asset-preflight/v1"
SCHOOL_SOURCES = {
    "01-hunau-undergraduate": "30290bad5ff0b0843ee752ce3371da7d4ce615c4b24f2a1e8f07ab9c362760c5",
    "02-njau-undergraduate": "d87b1a4b17f7162590cde28f8871c210f11f3476a8ebcf3b0bd3767a4bd34b6e",
    "03-pku-graduate": "e27cabb7771f15526488536dc4d06251e0efcd827cad6faeb400b7a017b84375",
}

Entry = dict[str, Any]
Status = Literal["READY", "BLOCKED", "NOT_APPLICABLE"]


class PreflightError(ValueError):
    def __init__(self, code: str, asset: str) -> None:
        super().__init__(f"{asset}: {code}")
        self.code = code
        self.asset = asset


def _row(asset: str, *, status: Status = "READY", code: str | None = None) -> Entry:
    return {"asset": asset, "status": status, **({"code": code} if code else {})}


def _path(base: Path, value: Any, asset: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise PreflightError("invalid_manifest", asset)
    return (base / value).resolve()


def _object(value: Any, asset: str) -> Entry:
    if not isinstance(value, dict):
        raise PreflightError("invalid_manifest", asset)
    return value


def _read(path: Path, asset: str) -> Entry:
    if not path.is_file():
        raise PreflightError("missing_local_assets", asset)
    try:
        return _object(yaml.safe_load(path.read_text(encoding="utf-8")), asset)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise PreflightError("invalid_manifest", asset) from exc


def _digest(path: Path, asset: str, expected: Any = None) -> str:
    if not path.is_file():
        raise PreflightError("missing_local_assets", asset)
    if expected is not None and (
        not isinstance(expected, str) or re.fullmatch(r"[0-9a-f]{64}", expected) is None
    ):
        raise PreflightError("invalid_manifest", asset)
    actual = sha256_file(path)
    if expected is not None and actual != expected:
        raise PreflightError("hash_mismatch", asset)
    return actual


def _pinned_file(base: Path, value: Any, asset: str) -> tuple[Path, str]:
    reference = _object(value, asset)
    path = _path(base, reference.get("path"), asset)
    if reference.get("sha256") is None:
        raise PreflightError("invalid_manifest", asset)
    return path, _digest(path, asset, reference["sha256"])


def _report(mode: str, rows: list[Entry]) -> Entry:
    blocked = any(row["status"] == "BLOCKED" for row in rows)
    return {
        "schema_version": REPORT_VERSION,
        "mode": mode,
        "status": "BLOCKED" if blocked else "READY",
        "checks": rows,
    }


def _checkpoint_rows(repository: Path) -> list[Entry]:
    root = repository / "evals/fixtures/template-extraction/minimal-units-0820"
    manifest_asset = "0820.manifest"
    try:
        manifest = _read(root / "manifest.yaml", manifest_asset)
        units = manifest.get("units")
        if (
            manifest.get("schema_version") != "docfit-template-extraction-minimal-units/v1"
            or not isinstance(units, list)
            or len(units) != 6
        ):
            raise PreflightError("invalid_manifest", manifest_asset)
        unit_rows = [_object(unit, manifest_asset) for unit in units]
        selectors = [unit.get("selector") for unit in unit_rows]
        if any(not isinstance(selector, str) or not selector for selector in selectors):
            raise PreflightError("invalid_manifest", manifest_asset)
        if len(set(selectors)) != len(selectors):
            raise PreflightError("invalid_manifest", manifest_asset)
    except PreflightError as exc:
        return [_row(exc.asset, status="BLOCKED", code=exc.code)]

    refs: list[tuple[str, Any, Path]] = [
        ("0820.registry", manifest.get("field_registry"), repository),
    ]
    for unit in unit_rows:
        for extension in ("docx", "pdf"):
            asset = f"0820.{unit['selector']}.{extension}"
            reference = {
                "path": unit.get(f"source_{extension}"),
                "sha256": unit.get(f"{extension}_sha256"),
            }
            refs.append((asset, reference, root))

    rows = []
    for asset, reference, allowed_root in refs:
        try:
            value = _object(reference, asset)
            if not _path(root, value.get("path"), asset).is_relative_to(allowed_root):
                raise PreflightError("invalid_manifest", asset)
            _pinned_file(root, value, asset)
        except (OSError, PreflightError) as exc:
            code = exc.code if isinstance(exc, PreflightError) else "unreadable_local_assets"
            rows.append(_row(asset, status="BLOCKED", code=code))
        else:
            rows.append(_row(asset))
    return rows


def _resolve_slots(
    contract: Entry,
    inventory: CanonicalSourceInventory,
    asset: str,
) -> dict[str, ResolvedSourceSpan]:
    slots = contract.get("slots")
    if not isinstance(slots, list):
        raise PreflightError("schema_invalid", asset)
    refs: dict[str, ResolvedSourceSpan] = {}
    current = inventory.to_json()
    for slot in slots:
        ref = _object(slot, asset).get("slot_ref")
        if not isinstance(ref, str):
            raise PreflightError("source_reference_invalid", asset)
        span_ref, separator, field_id = ref.rpartition(";field_id=")
        parsed = parse_source_span_ref(span_ref)
        if (
            not separator
            or field_id != slot.get("field_id")
            or not parsed
            or parsed[0] != inventory.source_snapshot_sha256
            or slot.get("span_ref", span_ref) != span_ref
            or ref in refs
        ):
            raise PreflightError("source_reference_invalid", asset)
        try:
            refs[ref] = resolve_source_span(
                inventory=current,
                source_span=parsed[1],
                source_snapshot_sha256=inventory.source_snapshot_sha256,
                inventory_digest=inventory.inventory_digest,
            )
        except ValueError as exc:
            raise PreflightError("source_reference_invalid", asset) from exc
    return refs


def _stable_fragment(fragment: Entry) -> Entry:
    stable = {key: value for key, value in fragment.items() if key != "fingerprint"}
    if isinstance(stable.get("object_ref"), dict):
        stable["object_ref"] = {
            key: value
            for key, value in stable["object_ref"].items()
            if key != "expected_fingerprint"
        }
    return stable


def _verify_source_proof(
    proof: Entry,
    *,
    scope: str,
    inventory: CanonicalSourceInventory,
    actual: Entry,
    actual_template_sha: str,
    actual_contract_sha: str,
    requirements_sha: str | None,
) -> None:
    asset = "pilot.source-proof"
    evidence = _object(actual.get("provenance"), "pilot.actual.contract")
    materialization = _object(evidence.get("materialization"), "pilot.actual.contract")
    history = materialization.get("source_inventory_digest")
    if not isinstance(history, str) or re.fullmatch(r"[0-9a-f]{64}", history) is None:
        raise PreflightError("source_binding_mismatch", "pilot.actual.contract")
    if (
        proof.get("schema_version") != SOURCE_PROOF_VERSION
        or proof.get("scope") != scope
        or proof.get("source_sha256") != inventory.source_snapshot_sha256
        or proof.get("actual_contract_sha256") != actual_contract_sha
        or proof.get("actual_template_sha256") != actual_template_sha
        or proof.get("actual_materialization_digest") != evidence.get("materialization_digest")
        or proof.get("source_order_version") != SOURCE_ORDER_VERSION
        or proof.get("requirements_sha256") != requirements_sha
        or proof.get("actual_inventory_digest") != history
        or proof.get("current_inventory_digest") != inventory.inventory_digest
    ):
        raise PreflightError("source_binding_mismatch", asset)

    slots = proof.get("slots")
    if not isinstance(slots, list):
        raise PreflightError("source_reference_unproven", asset)
    witnessed = {}
    for slot in slots:
        slot = _object(slot, asset)
        ref = slot.get("slot_ref")
        if not isinstance(ref, str) or ref in witnessed or slot.get("equivalent") is not True:
            raise PreflightError("source_reference_unproven", asset)
        witnessed[ref] = slot
    refs = _resolve_slots(actual, inventory, "pilot.actual.contract")
    if set(witnessed) != set(refs):
        raise PreflightError("source_reference_unproven", asset)

    partition = _object(materialization.get("source_partition"), asset)
    historic = _object(partition.get("canonical_source_inventory"), asset)
    try:
        historic_inventory = CanonicalSourceInventory.from_json(historic)
    except ValueError as exc:
        raise PreflightError("source_binding_mismatch", asset) from exc
    if (
        historic_inventory.inventory_digest != history
        or historic_inventory.source_snapshot_sha256 != inventory.source_snapshot_sha256
        or partition.get("document_sha256") != inventory.source_snapshot_sha256
    ):
        raise PreflightError("source_binding_mismatch", asset)
    for slot in actual["slots"]:
        ref = slot["slot_ref"]
        current = refs[ref]
        try:
            old = resolve_source_span(
                inventory=historic,
                source_span=current.source_span,
                source_snapshot_sha256=inventory.source_snapshot_sha256,
                inventory_digest=history,
            )
        except ValueError as exc:
            raise PreflightError("source_reference_unproven", asset) from exc
        old_facts = [fragment.to_json() for fragment in old.word_fragments]
        current_facts = [fragment.to_json() for fragment in current.word_fragments]
        provenance = _object(slot.get("provenance"), asset)
        accepted = _object(provenance.get("accepted_span"), asset)
        stamp = witnessed[ref]
        span_ref = ref.rsplit(";field_id=", 1)[0]
        if (
            provenance.get("source_entry_id") != current.source_span.source_entry_id
            or provenance.get("source_snapshot_sha256") != inventory.source_snapshot_sha256
            or provenance.get("source_inventory_digest") != history
            or provenance.get("field_id") != slot.get("field_id")
            or provenance.get("slot_ref") != ref
            or provenance.get("span_ref") != span_ref
            or old.expected_source_content != current.expected_source_content
            or old.expected_source_content != provenance.get("expected_source_content")
            or old_facts != provenance.get("word_fragments")
            or old_facts != accepted.get("word_fragments")
            or [_stable_fragment(item) for item in old_facts]
            != [_stable_fragment(item) for item in current_facts]
            or stamp.get("span_ref") != span_ref
            or stamp.get("source_content_sha256") != sha256_json(current.expected_source_content)
        ):
            raise PreflightError("source_reference_unproven", asset)
        fragments = [
            {
                "object_id": current_item["object_id"],
                "locator": current_item["locator"],
                "stable_facts_sha256": sha256_json(_stable_fragment(current_item)),
                "fingerprint_changed": current_item.get("fingerprint")
                != old_item.get("fingerprint"),
            }
            for current_item, old_item in zip(current_facts, old_facts, strict=True)
        ]
        if stamp.get("word_fragments") != fragments:
            raise PreflightError("source_reference_unproven", asset)


def _verify_case_pair(
    case: Entry,
    case_path: Path,
    *,
    template: tuple[Path, str],
    contract: tuple[Path, str],
) -> None:
    asset = "pilot.gold.case"
    gold = _object(case.get("gold"), asset)
    if any(
        _path(case_path.parent, gold.get(name), asset) != path
        or gold.get(f"{name}_sha256") != digest
        for name, (path, digest) in (("template", template), ("contract", contract))
    ):
        raise PreflightError("case_gold_binding_mismatch", asset)


def _verify_approval(
    approval: Entry,
    *,
    case: Entry,
    case_path: Path,
    gold_contract: Entry,
    case_id: str,
    revision: str,
    template: tuple[Path, str],
    contract: tuple[Path, str],
) -> None:
    asset = "pilot.gold.approval"
    review = _object(case.get("gold_review"), "pilot.gold.case")
    contract_review = _object(gold_contract.get("review"), "pilot.gold.contract")
    if (
        approval.get("schema_version") != "docfit-template-extraction-gold-approval/v1"
        or approval.get("case_id") != case_id
        or approval.get("gold_revision") != revision
        or not isinstance(approval.get("approved_by"), str)
        or not approval["approved_by"].strip()
        or approval["approved_by"] != review.get("reviewer")
        or approval["approved_by"] != contract_review.get("reviewer")
        or not isinstance(approval.get("approved_at"), str)
        or not approval["approved_at"].strip()
        or approval["approved_at"] != review.get("reviewed_at")
        or approval["approved_at"] != contract_review.get("reviewed_at")
        or review.get("blockers") != []
        or contract_review.get("blockers") != []
        or review.get("source_sha256") != template[1]
    ):
        raise PreflightError("approval_binding_mismatch", asset)
    reviewed_path = _path(case_path.parent, review.get("source_path"), asset)
    if _digest(reviewed_path, asset) != template[1]:
        raise PreflightError("approval_binding_mismatch", asset)
    pair = _object(approval.get("gold_pair"), asset)
    for name, (path, digest) in (("template", template), ("contract", contract)):
        reference = _object(pair.get(name), asset)
        if (
            _path(case_path.parent, reference.get("path"), asset) != path
            or reference.get("sha256") != digest
        ):
            raise PreflightError("approval_binding_mismatch", asset)


def _eval_module(part: str) -> Any:
    evaluator = str(REPOSITORY / "evals/template-extraction")
    if evaluator not in sys.path:
        sys.path.insert(0, evaluator)
    return importlib.import_module(f"template_extraction_eval.{part}")


def _eval_error_code(error: Any) -> str:
    code = str(error.code.value)
    return {
        "FILE_NOT_FOUND": "missing_local_assets",
        "GOLD_NOT_ACCEPTED": "gold_not_ready",
    }.get(code, code.lower())


def _validate_pair(
    *,
    asset: str,
    template: Path,
    contract: Path,
    registry: Any,
    marker_protocol: str | None,
) -> Any:
    contracts = _eval_module("contracts")
    facts = _eval_module("facts")
    markers = _eval_module("markers")
    try:
        model = contracts.load_fill_contract(contract)
        contracts._assert_contract_bindings(
            model,
            contract_path=contract,
            template_path=template,
            registry=registry,
            marker_protocol=marker_protocol or model.marker_protocol,
        )
        markers.validate_markers(model, facts.analyze_docx(template), label=asset, path=contract)
    except contracts.InputContractError as exc:
        raise PreflightError(_eval_error_code(exc), asset) from exc
    except facts.PackageValidationError as exc:
        raise PreflightError("docx_invalid", asset) from exc
    return model


def _pilot_rows(manifest_path: Path) -> list[Entry]:
    rows: list[Entry] = []
    asset = "pilot.manifest"
    try:
        contracts = _eval_module("contracts")
        manifest = _read(manifest_path, asset)
        scope = manifest.get("scope")
        case_id = manifest.get("case_id")
        if (
            manifest.get("schema_version") != PILOT_VERSION
            or not isinstance(scope, str)
            or not scope.strip()
            or not isinstance(case_id, str)
            or not case_id.strip()
        ):
            raise PreflightError("invalid_manifest", asset)

        base = manifest_path.parent
        source = _object(manifest.get("source"), "pilot.source")
        asset = "pilot.source.template"
        source_path, source_sha = _pinned_file(base, source.get("template"), asset)
        try:
            validate_docx_package(source_path)
        except ToolFailure as exc:
            raise PreflightError("docx_invalid", asset) from exc
        requirements_sha = None
        if source.get("requirements") is not None:
            _, requirements_sha = _pinned_file(
                base,
                source["requirements"],
                "pilot.source.requirements",
            )
        asset = "pilot.source.inventory"
        inventory_path, _ = _pinned_file(base, source.get("inventory"), asset)
        envelope = _read(inventory_path, asset)
        inventory = CanonicalSourceInventory.from_json(envelope.get("canonical_source_inventory"))
        source_order = envelope.get("source_order_version")
        if (
            envelope.get("schema_version") != INITIAL_INVENTORY_SCHEMA
            or source_order != SOURCE_ORDER_VERSION
            or inventory.source_snapshot_sha256 != source_sha
            or not isinstance(envelope.get("objects"), list)
            or envelope.get("mapping_digest") != sha256_json(envelope["objects"])
        ):
            raise PreflightError("source_binding_mismatch", asset)
        rows.append(_row("pilot.source"))

        asset = "pilot.registry"
        registry_path, registry_sha = _pinned_file(base, manifest.get("registry"), asset)
        registry = contracts.load_field_registry(registry_path)
        rows.append(_row(asset))

        asset = "pilot.actual.contract"
        actual = _object(manifest.get("actual"), "pilot.actual")
        actual_docx, actual_docx_sha = _pinned_file(
            base,
            actual.get("template"),
            "pilot.actual.template",
        )
        actual_path, actual_sha = _pinned_file(base, actual.get("contract"), asset)
        actual_contract = _read(actual_path, asset)
        actual_source = _object(actual_contract.get("provenance"), asset)
        materials = _object(actual_source.get("materialization"), asset)
        if (
            actual_contract.get("template_sha256") != actual_docx_sha
            or materials.get("template_sha256") != actual_docx_sha
            or actual_source.get("source_sha256") != source_sha
            or materials.get("source_sha256") != source_sha
            or actual_source.get("materialization_digest") != sha256_json(materials)
            or materials.get("requirements_sha256") != requirements_sha
        ):
            raise PreflightError("source_binding_mismatch", asset)
        actual_model = _validate_pair(
            asset="pilot.actual",
            template=actual_docx,
            contract=actual_path,
            registry=registry,
            marker_protocol=None,
        )
        asset = "pilot.source-proof"
        proof_path, _ = _pinned_file(base, manifest.get("source_proof"), asset)
        _verify_source_proof(
            _read(proof_path, asset),
            scope=scope,
            inventory=inventory,
            actual=actual_contract,
            actual_template_sha=actual_docx_sha,
            actual_contract_sha=actual_sha,
            requirements_sha=requirements_sha,
        )
        rows.append(_row("pilot.actual"))
        rows.append(_row("pilot.source-proof"))

        asset = "pilot.gold.case"
        gold = _object(manifest.get("gold"), "pilot.gold")
        case_path, _ = _pinned_file(base, gold.get("case"), asset)
        case = _read(case_path, asset)
        case_model = contracts.load_case(case_path)
        revision = gold.get("revision")
        if (
            case_model.case_id != case_id
            or case_model.registry_ref.path != registry_path
            or case_model.registry_ref.sha256 != registry_sha
            or not isinstance(revision, str)
            or not revision.strip()
        ):
            raise PreflightError("case_binding_mismatch", asset)
        template = _pinned_file(base, gold.get("template"), "pilot.gold.template")
        contract = _pinned_file(base, gold.get("contract"), "pilot.gold.contract")
        _verify_case_pair(case, case_path, template=template, contract=contract)
        asset = "pilot.gold.contract"
        gold_contract = _read(contract[0], asset)
        gold_source = _object(gold_contract.get("provenance"), asset)
        if (
            gold_contract.get("revision") != revision
            or gold_source.get("scope_id") != scope
            or gold_source.get("source_sha256") != source_sha
            or gold_source.get("source_inventory_digest") != inventory.inventory_digest
            or gold_source.get("source_order_version") != source_order
            or gold_source.get("source_requirements_sha256") != requirements_sha
        ):
            raise PreflightError("source_binding_mismatch", asset)
        gold_model = _validate_pair(
            asset="pilot.gold",
            template=template[0],
            contract=contract[0],
            registry=registry,
            marker_protocol=actual_model.marker_protocol,
        )
        _resolve_slots(gold_contract, inventory, asset)
        rows.append(_row("pilot.gold"))

        asset = "pilot.gold.approval"
        if (
            case_model.case_status != "accepted"
            or case_model.gold_review_status != "accepted"
            or gold_model.status != "accepted"
            or gold.get("approval") is None
        ):
            raise PreflightError("pending_human_review", asset)
        approval_path, _ = _pinned_file(base, gold["approval"], asset)
        _verify_approval(
            _read(approval_path, asset),
            case=case,
            case_path=case_path,
            gold_contract=gold_contract,
            case_id=case_id,
            revision=revision,
            template=template,
            contract=contract,
        )
        rows.append(_row(asset))

        # Reuse the scorer's final input gate, including its Eval/score config hash checks.
        asset = "pilot.scoring-inputs"
        contracts.load_eval_inputs(case_path, actual_docx, actual_path)
        rows.append(_row(asset))
    except PreflightError as exc:
        rows.append(_row(exc.asset, status="BLOCKED", code=exc.code))
    except ImportError:
        rows.append(_row("pilot.scoring-inputs", status="BLOCKED", code="eval_checker_unavailable"))
    except OSError:
        rows.append(_row(asset, status="BLOCKED", code="unreadable_local_assets"))
    except ValueError as exc:
        code = (
            _eval_error_code(exc)
            if isinstance(exc, contracts.InputContractError)
            else "invalid_manifest"
        )
        rows.append(_row(asset, status="BLOCKED", code=code))
    return rows


def _check[**P](asset: str, run: Callable[P, Any], *args: P.args, **kwargs: P.kwargs) -> Entry:
    try:
        run(*args, **kwargs)
    except PreflightError as exc:
        return _row(asset, status="BLOCKED", code=exc.code)
    except ImportError:
        return _row(asset, status="BLOCKED", code="eval_checker_unavailable")
    except OSError:
        return _row(asset, status="BLOCKED", code="unreadable_local_assets")
    return _row(asset)


def _scope_rows(rows: list[Entry], module: str, case_id: str, gate: str) -> list[Entry]:
    return [dict(row, module=module, case_id=case_id, gate=gate) for row in rows]


def _check_legacy_gold(case_path: Path) -> None:
    asset = "whole_school_gold"
    case = _read(case_path, asset)
    gold = _object(case.get("gold"), asset)
    for name in ("template", "contract"):
        _pinned_file(
            case_path.parent,
            {"path": gold.get(name), "sha256": gold.get(f"{name}_sha256")},
            asset,
        )
    contract_path = _path(case_path.parent, gold.get("contract"), asset)
    if _read(contract_path, asset).get("schema_version") == "docfit-template-fill-contract/v1":
        raise PreflightError("legacy_v1_pending", asset)
    checker = _eval_module("contracts")
    try:
        inputs = checker.load_case(case_path)
        checker.load_eval_inputs(case_path, inputs.gold_template_path, inputs.gold_contract_path)
    except checker.InputContractError as exc:
        raise PreflightError(_eval_error_code(exc), asset) from exc


def _template_rows(repository: Path) -> list[Entry]:
    module = "template-extraction"
    rows = _scope_rows(_checkpoint_rows(repository), module, "minimal-units-0820", "checkpoint")
    for case_id, sha in SCHOOL_SOURCES.items():
        school_id = case_id[3:]
        source = (
            repository
            / "temp/manual-gold-preparation/gold/00-inputs/schools"
            / f"{school_id}__source-template.docx"
        )
        case_path = repository / "evals/template-extraction/cases" / case_id / "case.yaml"
        checks = [
            _check("whole_school_source", _digest, source, "whole_school_source", sha),
            _check("whole_school_gold", _check_legacy_gold, case_path),
        ]
        rows.extend(_scope_rows(checks, module, case_id, "whole-school"))
    return rows


def _checked_case_file(repository: Path, case: Entry, asset: str) -> None:
    path = _path(repository, case.get(asset), asset)
    if asset == "gold" and (not path.exists() or path.is_dir()):
        path /= GOLD_FILENAME
    expected = case.get(f"{asset}_sha256")
    if expected is None and asset in ("source", "gold"):
        raise PreflightError("invalid_manifest", asset)
    _digest(path, asset, expected)


def _student_rows(repository: Path) -> list[Entry]:
    module = "user-content-extraction"
    asset = "student_case_inventory"
    try:
        path = repository / "evals/student-content-extraction/case-inventory.yaml"
        inventory = _read(path, asset)
        cases = inventory.get("cases")
        if (
            inventory.get("schema_version") != "docfit-student-content-extraction-case-inventory/v1"
            or not isinstance(cases, list)
            or not cases
        ):
            raise PreflightError("invalid_manifest", asset)
        rows = []
        ids = set()
        for case in cases:
            case = _object(case, asset)
            case_id, gate = case.get("id"), case.get("gate")
            if (
                not isinstance(case_id, str)
                or not case_id
                or case_id in ids
                or gate not in ("required", "trend_only")
            ):
                raise PreflightError("invalid_manifest", asset)
            ids.add(case_id)
            checks = [
                _check(name, _checked_case_file, repository, case, name)
                for name in ("source", "registry", "gold")
            ]
            rows.extend(_scope_rows(checks, module, case_id, gate))
    except PreflightError as exc:
        return _scope_rows(
            [_row(asset, status="BLOCKED", code=exc.code)],
            module,
            "inventory",
            "required",
        )
    return rows


def _check_base_package(root: Path, case_id: str, kind: str) -> None:
    asset = "matrix_base_package"
    manifest = _read(root / "manifest.json", asset)
    names = (
        ("student.docx", "student-content.json")
        if kind == "student_content"
        else ("final-template.docx", "fill-contract.yaml")
    )
    files = _object(manifest.get("files"), asset)
    if (
        manifest.get("schema_version") != "docfit-final-generation-base-package/v1"
        or manifest.get("package_id") != case_id
        or manifest.get("package_type") != kind
        or not {*names, "content-fields.yaml"} <= files.keys()
    ):
        raise PreflightError("invalid_manifest", asset)
    for name, raw in files.items():
        entry = _object(raw, asset)
        if not _path(root, name, asset).is_relative_to(root):
            raise PreflightError("invalid_manifest", asset)
        path, _ = _pinned_file(root, {"path": name, "sha256": entry.get("sha256")}, asset)
        if path.stat().st_size != entry.get("bytes"):
            raise PreflightError("hash_mismatch", asset)


def _named_final_rows(repository: Path) -> list[Entry]:
    case_root = repository / "evals/final-generation/cases"
    rows = []
    for path in sorted(case_root.glob("*/case.json")):
        checks = []
        try:
            case = _read(path, "named_case")
        except PreflightError as exc:
            checks.append(_row(exc.asset, status="BLOCKED", code=exc.code))
        else:
            checks.append(_check("named_input_package", _check_named_input, repository, case))
            expected = case.get("expected", {})
            quality = expected.get("quality", {}) if isinstance(expected, dict) else {}
            gold = quality.get("gold_docx") if isinstance(quality, dict) else None
            checks.append(
                _check(
                    "named_quality_gold", _digest_reference, repository, gold, "named_quality_gold"
                )
                if gold is not None
                else _row("named_quality_gold", status="NOT_APPLICABLE")
            )
        rows.extend(_scope_rows(checks, "final-word-generation", path.parent.name, "named-case"))
    return rows


def _check_named_input(repository: Path, case: Entry) -> None:
    asset = "named_input_package"
    try:
        _check_input_package(repository=repository, case=case)
    except (ValueError, yaml.YAMLError) as exc:
        raise PreflightError("input_package_invalid", asset) from exc
    except (FileNotFoundError, FinalGenerationEvalInputError, _CheckFailure) as exc:
        code = getattr(exc, "code", "")
        if isinstance(exc, FileNotFoundError) or "missing" in code or code.endswith("not_found"):
            result = "missing_local_assets"
        elif "_sha_mismatch" in code or "_size_mismatch" in code:
            result = "hash_mismatch"
        else:
            result = "input_package_invalid"
        raise PreflightError(result, asset) from exc


def _digest_reference(base: Path, path: Any, asset: str) -> None:
    _digest(_path(base, path, asset), asset)


def _final_rows(repository: Path) -> list[Entry]:
    module = "final-word-generation"
    base = repository / DEFAULT_FINAL_GENERATION_BASE_ROOT
    packages = [
        (item, "students", "student_content") for item in DEFAULT_FINAL_GENERATION_STUDENT_IDS
    ] + [(item, "schools", "school_template") for item in DEFAULT_FINAL_GENERATION_SCHOOL_IDS]
    rows = []
    for case_id, folder, kind in packages:
        check = _check(
            "matrix_base_package", _check_base_package, base / folder / case_id, case_id, kind
        )
        rows.extend(_scope_rows([check], module, case_id, "matrix"))

    gold_root = repository / "temp/manual-gold-preparation/gold/30-cross-conversions"
    for student_id in DEFAULT_FINAL_GENERATION_STUDENT_IDS:
        for school_id in DEFAULT_FINAL_GENERATION_SCHOOL_IDS:
            folder = FINAL_GENERATION_QUALITY_GOLD_FOLDERS[school_id]
            path = gold_root / folder / f"{school_id}__{student_id}__converted.docx"
            # Phase 0's declared release cohort is NJAU.
            required = school_id == "njau-undergraduate"
            check = (
                _check("matrix_quality_gold", _digest, path, "matrix_quality_gold")
                if required or path.is_file()
                else _row("matrix_quality_gold", status="NOT_APPLICABLE")
            )
            rows.extend(
                _scope_rows(
                    [check],
                    module,
                    f"{student_id}__{school_id}",
                    ("release" if required else "generation"),
                )
            )
    return rows + _named_final_rows(repository)


def run_preflight(mode: str, repository: Path, pilot: Path | None = None) -> Entry:
    if mode == "checkpoint":
        return _report(mode, _checkpoint_rows(repository))
    manifest = pilot if pilot is not None else repository / DEFAULT_PILOT
    if mode == "offline-score":
        return _report(mode, _pilot_rows(manifest))
    if mode != "all":
        raise ValueError(f"Unsupported preflight mode: {mode}")
    pilot_rows = _pilot_rows(manifest)
    return _report(
        mode,
        [
            *_scope_rows(pilot_rows, "template-extraction", "pilot", "offline-score"),
            *_template_rows(repository),
            *_student_rows(repository),
            *_final_rows(repository),
        ],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("checkpoint", "offline-score", "all"), default="all")
    parser.add_argument("--pilot", type=Path, help="private Phase 0 pilot manifest")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args(argv)
    report = run_preflight(args.mode, REPOSITORY, args.pilot)
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"{report['mode']} {report['status']}")
        for row in report["checks"]:
            target = "/".join(row[key] for key in ("module", "case_id", "asset") if key in row)
            print(f"{row['status']:<15} {target} {row.get('code', '')}".rstrip())
    # The cross-module mode inventories assets. Only a selected run mode can gate a run.
    return 2 if args.mode != "all" and report["status"] == "BLOCKED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
