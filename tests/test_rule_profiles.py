import json
from copy import deepcopy
from importlib.resources import files
from pathlib import Path

import pytest

from omi.rules import (
    RuleProfile,
    legacy_profile,
    load_inventory,
    operation_issues,
    public_rule_context,
    resolve_module,
)
from omi.types import OMIError


def test_semantic_profiles_do_not_serialize_provider_switches_and_are_detached() -> None:
    profile = RuleProfile.builtin("riichi4-reference")
    encoded = profile.to_dict()
    assert encoded["id"] == "omi.riichi4.reference"
    assert set(encoded["modules"]) == {"record", "hand_value", "settlement"}
    assert "has_aka_dora" not in str(encoded)
    encoded["modules"]["hand_value"]["parameters"]["open_tanyao"] = False
    assert profile.modules["hand_value"]["parameters"]["open_tanyao"] is True
    assert RuleProfile.from_dict(profile.to_dict()).to_dict() == profile.to_dict()
    assert legacy_profile().to_dict() == profile.to_dict()


def test_actor_context_is_semantic_and_ignores_caller_naming_and_provenance() -> None:
    first = RuleProfile.builtin("riichi4-reference")
    data = first.to_dict()
    data.update(id="local.example.renamed", provenance={"PRIVATE_SENTINEL": "secret"})
    second = RuleProfile.from_dict(data)
    assert not operation_issues(second, "record")
    assert public_rule_context(first) == public_rule_context(second)
    assert "PRIVATE_SENTINEL" not in str(public_rule_context(second))
    assert "local.example.renamed" not in str(public_rule_context(second))


def test_builtin_identity_cannot_be_redefined_or_scalar_coerced() -> None:
    data = RuleProfile.builtin("riichi4-reference").to_dict()
    data["modules"]["hand_value"]["parameters"]["double_wind_pair_fu"] = 2
    assert {
        issue.code for issue in operation_issues(RuleProfile.from_dict(data), "hand_value")
    } == {"rules.identity_conflict"}
    data = RuleProfile.builtin("riichi4-reference").to_dict()
    data["id"] = "local.example"
    data["modules"]["hand_value"]["parameters"]["open_tanyao"] = 1
    assert operation_issues(RuleProfile.from_dict(data), "hand_value")


def test_missing_settlement_does_not_block_complete_hand_value() -> None:
    data = RuleProfile.builtin("riichi4-reference").to_dict()
    data["id"] = "local.hand-only"
    del data["modules"]["settlement"]
    profile = RuleProfile.from_dict(data)
    assert not operation_issues(profile, "hand_value")
    assert {issue.code for issue in operation_issues(profile, "settlement")} == {
        "rules.missing_module"
    }
    assert resolve_module(profile, "hand_value")["parameters"]["double_wind_pair_fu"] == 4
    del data["modules"]["record"]
    assert not operation_issues(RuleProfile.from_dict(data), "hand_value")


def test_sanma_has_exact_108_inventory_and_only_record_capability() -> None:
    profile = RuleProfile.builtin("riichi3-reference")
    inventory = load_inventory(profile.tile_inventory_ref)
    counts = inventory["symbol_counts"]
    assert sum(counts.values()) == inventory["total"] == 108
    assert counts["1m"] == counts["9m"] == 4
    assert "2m" not in counts and "5mr" not in counts
    assert counts["5p"] == 3 and counts["5pr"] == 1
    assert not operation_issues(profile, "record")
    assert operation_issues(profile, "hand_value")
    counts["1m"] = 9
    assert load_inventory(profile.tile_inventory_ref)["symbol_counts"]["1m"] == 4


def test_unknown_modules_and_inventory_references_never_authorize_resolution() -> None:
    data = RuleProfile.builtin("riichi4-reference").to_dict()
    data["id"] = "local.unknown"
    data["modules"]["custom"] = {"id": "unknown", "revision": "1", "parameters": {}}
    profile = RuleProfile.from_dict(data)
    assert operation_issues(profile, "record")
    with pytest.raises(OMIError):
        public_rule_context(profile)
    with pytest.raises(OMIError):
        load_inventory({"id": "../../private", "revision": "1"})
    with pytest.raises(OMIError):
        load_inventory({"id": "https://invalid.example/schema", "revision": "1"})
    copy = deepcopy(data)
    copy["modules"]["record"]["revision"] = "latest"
    assert operation_issues(RuleProfile.from_dict(copy), "record")


def test_native_resource_mirrors_and_semantic_variants_are_real() -> None:
    root = Path(__file__).parents[1]
    bundled = files("omi.resources")
    for folder in ("inventories", "rules/native"):
        resources = list((root / "registry" / folder).glob("*.json"))
        assert resources
        for resource in resources:
            assert json.loads(resource.read_text()) == json.loads(
                bundled.joinpath(folder, resource.name).read_text("utf-8")
            )
    standard = RuleProfile.builtin("riichi4-reference")
    fu2 = RuleProfile.builtin("riichi4-fu2")
    no_tanyao = RuleProfile.builtin("riichi4-no-open-tanyao")
    assert fu2.modules["hand_value"]["parameters"]["double_wind_pair_fu"] == 2
    assert no_tanyao.modules["hand_value"]["parameters"]["open_tanyao"] is False
    assert public_rule_context(fu2) != public_rule_context(standard)
    assert public_rule_context(no_tanyao) != public_rule_context(standard)


def test_native_known_integer_semantics_are_mathematical_across_json_encodings() -> None:
    data = RuleProfile.builtin("riichi4-reference").to_dict()
    data["players"] = 4.0
    data["modules"]["record"]["parameters"]["riichi_deposit"] = 1e3
    data["modules"]["hand_value"]["parameters"]["double_wind_pair_fu"] = 4.0
    data["provenance"] = {"opaque_number": 4.0}
    profile = RuleProfile.from_dict(data)
    assert not operation_issues(profile, "record")
    assert type(profile.players) is int
    assert type(profile.modules["hand_value"]["parameters"]["double_wind_pair_fu"]) is int
    assert type(profile.provenance["opaque_number"]) is float
    assert public_rule_context(profile) == public_rule_context(
        RuleProfile.builtin("riichi4-reference")
    )
    data["id"] = "opaque.example"
    data["modules"]["hand_value"]["id"] = "unknown.module"
    opaque = RuleProfile.from_dict(data)
    assert type(opaque.modules["hand_value"]["parameters"]["double_wind_pair_fu"]) is float
