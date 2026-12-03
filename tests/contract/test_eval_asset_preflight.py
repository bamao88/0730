from __future__ import annotations

import shutil
from os.path import relpath
from pathlib import Path
from typing import Any

import pytest
import yaml

from docfit.tools.runtime import sha256_file, sha256_json
from evals import preflight_assets as preflight

PROJECT = preflight.REPOSITORY
EVAL = PROJECT / "evals/template-extraction"
FIXTURES = EVAL / "fixtures"
SYNTHETIC_SCOPE = "synthetic-cover"
SYNTHETIC_REVIEWER = "Fixture only"
SYNTHETIC_REVIEW_TIME = "2026-01-01T00:00:00+00:00"


def _read(path: Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text())
    assert isinstance(value, dict)
    return value


def _write(path: Path, value: dict[str, Any]) -> None:
    path.write_text(yaml.safe_dump(value, allow_unicode=True), encoding="utf-8")


def _ref(path: Path) -> dict[str, str]:
    return {"path": str(path), "sha256": sha256_file(path)}


def _replace_ref(path: Path, value: dict[str, Any], reference: dict[str, str]) -> None:
    _write(path, value)
    reference.update(_ref(path))


@pytest.fixture
def signed_pilot(tmp_path: Path) -> Path:
    # Only this synthetic contract fixture exercises the signed branch automatically.
    fixture = FIXTURES / "S00-minimal-pass"
    source = shutil.copyfile(fixture / "gold-template.docx", tmp_path / "source.docx")
    source_sha = sha256_file(source)
    actual_docx, gold_docx = fixture / "actual-template.docx", fixture / "gold-template.docx"
    actual = _read(fixture / "actual-contract.yaml")
    gold = _read(fixture / "gold-contract.yaml")
    slot = actual["slots"][0]
    slot_ref = slot["slot_ref"]
    slot_id, extent, _, field = slot_ref.split(";")
    span_ref = f"{slot_id};{extent};source_snapshot_sha256={source_sha}"
    actual["slots"][0]["slot_ref"] = f"{span_ref};{field}"
    gold["slots"][0]["slot_ref"] = actual["slots"][0]["slot_ref"]
    fragment = {"object_id": "object-1", "locator": "/body/p[1]", "extent": {"kind": "whole_entry"}}
    canonical = {
        "schema_version": "docfit-canonical-source-inventory/v1",
        "source_snapshot_sha256": source_sha,
        "source_entries": [
            {
                "source_entry_id": slot_id.split("=", 1)[1],
                "text": "",
                "entry_type": "text",
                "source_order": {"block": 1, "inline": 0},
                "extent": {"kind": "whole_entry"},
                "provenance": [fragment],
            }
        ],
    }
    inventory_sha = sha256_json(canonical)
    canonical.update(entry_count=1, inventory_digest=inventory_sha)
    inventory_path = tmp_path / "inventory.yaml"
    _write(
        inventory_path,
        {
            "schema_version": "docfit-initial-source-inventory/v1",
            "source_order_version": preflight.SOURCE_ORDER_VERSION,
            "canonical_source_inventory": canonical,
            "objects": [],
            "mapping_digest": sha256_json([]),
        },
    )

    fragments = [dict(fragment, text="")]
    slot["provenance"] = {
        "field_id": slot["field_id"],
        "span_ref": span_ref,
        "slot_ref": slot["slot_ref"],
        "source_entry_id": slot_id.split("=", 1)[1],
        "source_snapshot_sha256": source_sha,
        "source_inventory_digest": inventory_sha,
        "expected_source_content": "",
        "word_fragments": fragments,
        "accepted_span": {"word_fragments": fragments},
        "accepted_result": {
            "source_judgment_ref": "synthetic-judgment",
            "part_index": 0,
            "semantic_judgments_sha256": source_sha,
            "field_vocabulary_digest": source_sha,
        },
        "actual_result": {
            "outcome": "applied",
            "candidate_before_sha256": source_sha,
            "candidate_after_sha256": source_sha,
            "operation_sha256": source_sha,
            "mutation_receipt_sha256": source_sha,
        },
    }
    materialization = {
        "source_sha256": source_sha,
        "template_sha256": sha256_file(actual_docx),
        "source_inventory_digest": inventory_sha,
        "source_partition": {
            "document_sha256": source_sha,
            "canonical_source_inventory": canonical,
        },
    }
    actual["provenance"] = {
        "source_sha256": source_sha,
        "materialization": materialization,
        "materialization_digest": sha256_json(materialization),
    }
    actual_path = tmp_path / "actual.yaml"
    _write(actual_path, actual)
    proof_path = tmp_path / "proof.yaml"
    _write(
        proof_path,
        {
            "schema_version": preflight.SOURCE_PROOF_VERSION,
            "scope": SYNTHETIC_SCOPE,
            "source_sha256": source_sha,
            "source_order_version": preflight.SOURCE_ORDER_VERSION,
            "current_inventory_digest": inventory_sha,
            "actual_inventory_digest": inventory_sha,
            "actual_template_sha256": sha256_file(actual_docx),
            "actual_contract_sha256": sha256_file(actual_path),
            "actual_materialization_digest": sha256_json(materialization),
            "slots": [
                {
                    "slot_ref": slot["slot_ref"],
                    "span_ref": span_ref,
                    "equivalent": True,
                    "source_content_sha256": sha256_json(""),
                    "word_fragments": [
                        {
                            "object_id": fragment["object_id"],
                            "locator": fragment["locator"],
                            "stable_facts_sha256": sha256_json(fragments[0]),
                            "fingerprint_changed": False,
                        }
                    ],
                }
            ],
        },
    )

    gold.update(
        {
            "status": "accepted",
            "revision": "r1",
            "provenance": {
                "scope_id": SYNTHETIC_SCOPE,
                "source_sha256": source_sha,
                "source_order_version": preflight.SOURCE_ORDER_VERSION,
                "source_inventory_digest": inventory_sha,
            },
            "review": {
                "status": "human_accepted",
                "conclusion": "accepted",
                "blockers": [],
                "reviewer": SYNTHETIC_REVIEWER,
                "reviewed_at": SYNTHETIC_REVIEW_TIME,
            },
        }
    )
    gold_path = tmp_path / "gold.yaml"
    _write(gold_path, gold)
    case = _read(fixture / "case.yaml")
    registry = FIXTURES / "field-registry.yaml"
    case["field_registry_ref"]["path"] = relpath(registry, tmp_path)
    case["eval_config"]["path"] = relpath(FIXTURES / "eval-config.yaml", tmp_path)
    case.update(
        {
            "case_status": "accepted",
            "gold": {
                "template": relpath(gold_docx, tmp_path),
                "template_sha256": sha256_file(gold_docx),
                "contract": gold_path.name,
                "contract_sha256": sha256_file(gold_path),
            },
            "gold_review": {
                "status": "accepted",
                "reviewer": SYNTHETIC_REVIEWER,
                "reviewed_at": SYNTHETIC_REVIEW_TIME,
                "blockers": [],
                "source_sha256": sha256_file(gold_docx),
                "source_path": relpath(gold_docx, tmp_path),
            },
        }
    )
    case_path = tmp_path / "case.yaml"
    _write(case_path, case)
    approval_path = tmp_path / "approval.yaml"
    _write(
        approval_path,
        {
            "schema_version": "docfit-template-extraction-gold-approval/v1",
            "case_id": case["case_id"],
            "gold_revision": "r1",
            "approved_by": SYNTHETIC_REVIEWER,
            "approved_at": SYNTHETIC_REVIEW_TIME,
            "gold_pair": {"template": _ref(gold_docx), "contract": _ref(gold_path)},
        },
    )
    manifest = tmp_path / "pilot.yaml"
    _write(
        manifest,
        {
            "schema_version": preflight.PILOT_VERSION,
            "case_id": case["case_id"],
            "scope": SYNTHETIC_SCOPE,
            "source": {"template": _ref(source), "inventory": _ref(inventory_path)},
            "registry": _ref(registry),
            "actual": {"template": _ref(actual_docx), "contract": _ref(actual_path)},
            "gold": {
                "revision": "r1",
                "template": _ref(gold_docx),
                "contract": _ref(gold_path),
                "case": _ref(case_path),
                "approval": _ref(approval_path),
            },
            "source_proof": _ref(proof_path),
        },
    )
    return manifest


def test_signed_pilot_is_ready_and_preflight_writes_no_files(signed_pilot: Path) -> None:
    before = {path.name: sha256_file(path) for path in signed_pilot.parent.iterdir()}
    report = preflight.run_preflight("offline-score", PROJECT, signed_pilot)
    assert report["status"] == "READY", report
    assert report["checks"][-1]["asset"] == "pilot.scoring-inputs"
    assert {path.name: sha256_file(path) for path in signed_pilot.parent.iterdir()} == before


def test_candidate_inputs_are_checked_and_report_pending_review(signed_pilot: Path) -> None:
    manifest = _read(signed_pilot)
    gold_ref, case_ref = manifest["gold"]["contract"], manifest["gold"]["case"]
    gold_path, case_path = Path(gold_ref["path"]), Path(case_ref["path"])
    gold, case = _read(gold_path), _read(case_path)
    gold["status"] = "candidate_pending_human_acceptance"
    gold["review"].update(
        {
            "status": "machine_checked_pending_human_signoff",
            "conclusion": "pending",
            "reviewer": None,
            "reviewed_at": None,
        }
    )
    _replace_ref(gold_path, gold, gold_ref)
    case.update(case_status="candidate", expected_verdict="INPUT_ERROR")
    case["gold_review"].update(status="candidate", reviewer=None, reviewed_at=None)
    case["gold"]["contract_sha256"] = gold_ref["sha256"]
    _replace_ref(case_path, case, case_ref)
    manifest["gold"]["approval"] = None
    _write(signed_pilot, manifest)

    report = preflight.run_preflight("offline-score", PROJECT, signed_pilot)
    assert report["checks"][-2:] == [
        {"asset": "pilot.gold", "status": "READY"},
        {"asset": "pilot.gold.approval", "status": "BLOCKED", "code": "pending_human_review"},
    ]


@pytest.mark.parametrize(
    ("tamper", "code"),
    [
        ("scope", "source_binding_mismatch"),
        ("source", "source_binding_mismatch"),
        ("fragment", "source_reference_unproven"),
        ("source_reference", "source_reference_invalid"),
        ("approval_pair", "approval_binding_mismatch"),
        ("approval_revision", "approval_binding_mismatch"),
        ("approval_time", "approval_binding_mismatch"),
        ("approval_missing", "pending_human_review"),
        ("schema", "schema_invalid"),
        ("hash", "hash_mismatch"),
        ("missing", "missing_local_assets"),
    ],
)
def test_offline_preflight_fails_closed(signed_pilot: Path, tamper: str, code: str) -> None:
    manifest = _read(signed_pilot)
    if tamper == "scope":
        manifest["scope"] = "whole-school"
    elif tamper == "source":
        manifest["source"]["template"] = _ref(
            FIXTURES / "S02-protected-style-changed/actual-template.docx"
        )
    elif tamper == "fragment":
        proof_ref = manifest["source_proof"]
        path = Path(proof_ref["path"])
        proof = _read(path)
        proof["slots"][0]["word_fragments"][0]["stable_facts_sha256"] = "0" * 64
        _replace_ref(path, proof, proof_ref)
    elif tamper == "source_reference":
        gold_ref, case_ref = manifest["gold"]["contract"], manifest["gold"]["case"]
        gold_path, case_path = Path(gold_ref["path"]), Path(case_ref["path"])
        gold, case = _read(gold_path), _read(case_path)
        ref_tail = gold["slots"][0]["slot_ref"].partition(";")[2]
        gold["slots"][0]["slot_ref"] = f"source_entry_id=source-entry-unknown;{ref_tail}"
        _replace_ref(gold_path, gold, gold_ref)
        case["gold"]["contract_sha256"] = gold_ref["sha256"]
        _replace_ref(case_path, case, case_ref)
    elif tamper.startswith("approval_"):
        approval_ref = manifest["gold"]["approval"]
        path = Path(approval_ref["path"])
        approval = _read(path)
        if tamper == "approval_missing":
            manifest["gold"]["approval"] = None
        else:
            if tamper == "approval_revision":
                approval.pop("gold_revision")
            elif tamper == "approval_time":
                approval["approved_at"] = "2026-01-02T00:00:00+00:00"
            else:
                approval["gold_pair"]["contract"]["sha256"] = "0" * 64
            _replace_ref(path, approval, approval_ref)
    elif tamper == "schema":
        actual_ref = manifest["actual"]["contract"]
        path = Path(actual_ref["path"])
        actual = _read(path)
        actual["unexpected_extension"] = True
        _replace_ref(path, actual, actual_ref)
    elif tamper == "hash":
        manifest["actual"]["contract"]["sha256"] = "0" * 64
    else:
        manifest["actual"]["template"]["path"] = "missing.docx"
    _write(signed_pilot, manifest)
    report = preflight.run_preflight("offline-score", PROJECT, signed_pilot)
    assert report["status"] == "BLOCKED"
    assert report["checks"][-1]["code"] == code, report


def test_checkpoint_ignores_gold_and_reports_a_bad_unit_hash(tmp_path: Path) -> None:
    fixture = Path("evals/fixtures/template-extraction/minimal-units-0820")
    shutil.copytree(PROJECT / fixture, tmp_path / fixture)
    registry = Path("docs/plans/docfit-content-field-registry/content-fields-v0.5.yaml")
    (tmp_path / registry).parent.mkdir(parents=True)
    shutil.copyfile(PROJECT / registry, tmp_path / registry)
    assert preflight.run_preflight("checkpoint", tmp_path)["status"] == "READY"
    assert preflight.run_preflight("offline-score", tmp_path)["status"] == "BLOCKED"
    (tmp_path / fixture / "units/01-cover/school-template.docx").write_bytes(b"wrong bytes")
    report = preflight.run_preflight("checkpoint", tmp_path)
    assert report["checks"][1] == {
        "asset": "0820.01-cover.docx",
        "status": "BLOCKED",
        "code": "hash_mismatch",
    }


def test_inventory_keeps_gate_and_gold_availability_separate(tmp_path: Path) -> None:
    inventory = Path("evals/student-content-extraction/case-inventory.yaml")
    (tmp_path / inventory).parent.mkdir(parents=True)
    shutil.copyfile(PROJECT / inventory, tmp_path / inventory)
    report = preflight.run_preflight("all", tmp_path)
    rows = {(row["case_id"], row["asset"]): row for row in report["checks"]}
    assert rows["student-002", "source"]["gate"] == "required"
    assert rows["student-001", "source"]["gate"] == "trend_only"
    assert rows["student-001", "matrix_base_package"]["code"] == "missing_local_assets"
    assert rows["student-001__njau-undergraduate", "matrix_quality_gold"]["status"] == "BLOCKED"
    assert rows["student-001__pku-graduate", "matrix_quality_gold"]["status"] == "NOT_APPLICABLE"
