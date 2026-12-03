from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from template_extraction_eval.contracts import (
    InputContractError,
    InputErrorCode,
    load_fill_contract,
)

SYNTHETIC_CONTRACT = (
    Path(__file__).resolve().parents[2] / "fixtures/S00-minimal-pass/actual-contract.yaml"
)


@pytest.fixture
def published_contract() -> dict[str, Any]:
    value: dict[str, Any] = yaml.safe_load(SYNTHETIC_CONTRACT.read_text(encoding="utf-8"))
    slot = value["slots"][0]
    slot_ref = slot["slot_ref"]
    span_ref, field_id = slot_ref.split(";field_id=")
    source_entry_id = span_ref.split(";", 1)[0].removeprefix("source_entry_id=")
    source_sha256 = span_ref.rsplit("=", 1)[1]
    role_id = slot["style_contract_ref"]["style_contract_id"]
    profile_ref = {
        "profile_id": "docfit.style-profile.paragraph",
        "profile_version": "1",
        "profile_digest": "1" * 64,
    }
    slot.update(
        handling="styled",
        span_ref=span_ref,
        style_role_id=role_id,
        style_role_type="paragraph",
        property_profile_ref=profile_ref,
        provenance={
            "field_id": field_id,
            "span_ref": span_ref,
            "slot_ref": slot_ref,
            "source_entry_id": source_entry_id,
            "source_snapshot_sha256": source_sha256,
            "source_inventory_digest": "2" * 64,
            "expected_source_content": "姓名",
            "word_fragments": [{"text": "姓名", "extent": {"kind": "whole_entry"}}],
            "accepted_span": {"span_ref": span_ref, "extent": {"kind": "whole_entry"}},
            "accepted_result": {
                "source_judgment_ref": "semantic_judgments[0]",
                "part_index": 0,
                "semantic_judgments_sha256": "3" * 64,
                "field_vocabulary_digest": "4" * 64,
            },
            "actual_result": {
                "outcome": "applied",
                "candidate_before_sha256": source_sha256,
                "candidate_after_sha256": value["template_sha256"],
                "operation_sha256": "5" * 64,
                "mutation_receipt_sha256": "6" * 64,
            },
        },
    )
    observation_set_digest = "7" * 64
    value.update(
        profile_registry_digest="8" * 64,
        school_observation_set_digest=observation_set_digest,
        school_style_candidates=[
            {
                "schema_version": "docfit-school-style-role-candidate/v1",
                "style_role_id": role_id,
                "style_role_type": "paragraph",
                "property_profile_ref": profile_ref,
                "properties": [
                    {"property_path": "run.bold", "effective_state": "VALUE", "value": False},
                    {"property_path": "tab_stops", "effective_state": "NONE"},
                ],
                "candidate_digest": "9" * 64,
                "applies_to": [field_id],
                "evidence_refs": [
                    {
                        "type": "school_field_style_observation",
                        "slot_ref": slot_ref,
                        "observation_digest": "a" * 64,
                        "school_observation_set_digest": observation_set_digest,
                    }
                ],
            }
        ],
        known_school_style_gaps=[
            {
                "slot_ref": slot_ref,
                "field_id": field_id,
                "style_role_id": role_id,
                "property_profile_ref": profile_ref,
                "property_paths": ["run.east_asia"],
                "unresolved_properties": ["run.east_asia"],
                "reason": "incomplete_school_role_known_gaps",
            },
            {
                "style_role_id": role_id,
                "reason": "current_style_contract_seam_cannot_encode_complete_observation",
                "slot_refs": [slot_ref],
            },
        ],
    )
    return value


def _write_contract(path: Path, value: dict[str, Any]) -> Path:
    path.write_text(yaml.safe_dump(value, sort_keys=False), encoding="utf-8")
    return path


def test_v2_loads_published_extensions(
    tmp_path: Path, published_contract: dict[str, Any]
) -> None:
    contract = load_fill_contract(
        _write_contract(tmp_path / "fill-contract.yaml", published_contract)
    )

    assert contract == load_fill_contract(SYNTHETIC_CONTRACT)


@pytest.mark.parametrize(
    ("parent_path", "key", "invalid_value"),
    [
        ((), "unrecognized_extension", True),
        ((), "profile_registry_digest", "invalid"),
        ((), "school_observation_set_digest", 123),
        ((), "school_style_candidates", {}),
        (("known_school_style_gaps", 0), "unrecognized_extension", True),
        (("known_school_style_gaps", 1), "slot_refs", []),
        (("school_style_candidates", 0, "properties", 1), "value", True),
        (("school_style_candidates", 0, "evidence_refs", 0), "observation_digest", "invalid"),
        (("slots", 0), "unrecognized_extension", True),
        (("slots", 0), "handling", "unknown"),
        (("slots", 0), "span_ref", "source-entry-synthetic"),
        (("slots", 0, "property_profile_ref"), "unrecognized_extension", True),
        (("slots", 0, "provenance"), "word_fragments", ["fragment"]),
        (("slots", 0, "provenance", "accepted_result"), "part_index", -1),
    ],
)
def test_v2_rejects_malformed_extensions(
    tmp_path: Path,
    published_contract: dict[str, Any],
    parent_path: tuple[str | int, ...],
    key: str,
    invalid_value: Any,
) -> None:
    parent: Any = published_contract
    for step in parent_path:
        parent = parent[step]
    parent[key] = invalid_value

    with pytest.raises(InputContractError) as captured:
        load_fill_contract(_write_contract(tmp_path / "invalid.yaml", published_contract))

    assert captured.value.code is InputErrorCode.SCHEMA_INVALID
