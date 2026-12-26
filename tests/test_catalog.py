import json
from importlib.resources import files
from pathlib import Path

import pytest

from omi.catalog import (
    award_concept,
    award_definition,
    fu_definition,
    fu_reason,
    label,
    load_catalog,
    resolve_native_award,
    resolve_native_fu,
)
from omi.types import OMIError


def test_finite_local_catalogs_have_detached_exact_revisions() -> None:
    for kind in ("awards", "labels", "units", "provider_bindings", "fu_reasons"):
        loaded = load_catalog(kind)
        assert loaded["revision"] == "1"
        root = Path(__file__).resolve().parents[1] / "registry" / "catalogs" / f"{kind}.json"
        assert loaded == json.loads(root.read_text())
        assert loaded == json.loads(
            files("omi.resources").joinpath("catalogs", root.name).read_text()
        )
        loaded["revision"] = "changed"
        assert load_catalog(kind)["revision"] == "1"


def test_native_numbers_require_the_exact_provider_dictionary() -> None:
    pinfu = resolve_native_award("mahjong-python", "2.0.0", 12)
    assert pinfu is not None
    assert pinfu["concept_id"] == "omi.riichi.award.pinfu"
    assert resolve_native_award("tenhou", "2.0.0", 12) is None
    assert resolve_native_award("mahjong-python", "1.0.0", 12) is None
    assert resolve_native_award("mahjong-python", "2.0.0", 999) is None
    pinfu["native"]["name"] = "changed"
    assert resolve_native_award("mahjong-python", "2.0.0", 12)["native"]["name"] == "Pinfu"


def test_labels_do_not_change_award_identity_or_rule_definition() -> None:
    concept_id = "omi.riichi.award.pinfu"
    binding = resolve_native_award("mahjong-python", "2.0.0", 12)
    before = award_definition(binding["definition_ref"])
    assert label(concept_id, "zh-Hans") == "平和"
    assert label(concept_id, "ja") == "平和"
    assert label(concept_id, "en") == "Pinfu"
    assert label(concept_id, "fr") == "Pinfu"
    assert award_definition(binding["definition_ref"]) == before
    assert award_concept(concept_id)["id"] == concept_id
    with pytest.raises(OMIError):
        award_concept("平和")


def test_shared_renhou_concept_does_not_equate_definition_or_unit() -> None:
    ordinary = resolve_native_award("mahjong-python", "2.0.0", 11)
    yakuman = resolve_native_award("mahjong-python", "2.0.0", 117)
    assert ordinary["concept_id"] == yakuman["concept_id"]
    assert ordinary["definition_ref"] != yakuman["definition_ref"]
    assert ordinary["unit"] == "omi.unit.riichi.han"
    assert yakuman["unit"] == "omi.unit.riichi.yakuman"
    assert ordinary["coverage"]["relation"] == "concept"
    assert yakuman["coverage"]["relation"] == "concept"
    assert award_definition(ordinary["definition_ref"])["execution"]["status"] == "not_implemented"


def test_catalog_presence_does_not_claim_optional_yaku_execution() -> None:
    binding = resolve_native_award("mahjong-python", "2.0.0", 109)
    definition = award_definition(binding["definition_ref"])
    assert definition["execution"]["status"] == "not_implemented"
    assert binding["coverage"]["relation"] == "concept"
    assert "other_suits" in binding["coverage"]["note"]


def test_replacement_stacking_and_alternative_interpretations_are_separate() -> None:
    definitions = load_catalog("awards")["definitions"]
    by_concept = {entry["concept_id"]: entry for entry in definitions}
    prefix = "omi.riichi.award."
    assert by_concept[prefix + "iipeikou"]["interactions"]["superseded_by"] == [
        prefix + "ryanpeikou"
    ]
    assert by_concept[prefix + "chanta"]["interactions"]["superseded_by"] == []
    assert (
        prefix + "junchan"
        in by_concept[prefix + "chanta"]["interactions"]["incompatible_in_same_interpretation"]
    )
    assert (
        prefix + "chiitoitsu" in by_concept[prefix + "honroutou"]["interactions"]["may_stack_with"]
    )
    assert prefix + "sanankou" in by_concept[prefix + "toitoi"]["interactions"]["may_stack_with"]
    assert (
        "selected interpretation"
        in by_concept[prefix + "ryanpeikou"]["interactions"]["candidate_interpretation_policy"]
    )


def test_scoped_fu_reason_lookup_does_not_guess_base_or_subjects() -> None:
    assert resolve_native_fu("unknown_reason") is None
    assert resolve_native_fu("base", provider_version="3.0.0") is None
    base = resolve_native_fu("base")
    assert "definition_ref" not in base
    assert base["subject_inference"] == "not_provided"
    pair = resolve_native_fu("double_valued_pair")
    definition = fu_definition(pair["definition_ref"])
    assert definition["amount"] == {"parameter": "double_wind_pair_fu", "allowed": [2, 4]}
    assert definition["subject_scope"] == "pair_group"
    assert fu_reason(definition["reason_id"])["id"] == definition["reason_id"]
    pair["definition_ref"]["id"] = "changed"
    assert resolve_native_fu("double_valued_pair")["definition_ref"] == {
        "id": "omi.riichi.fu_definition.double_wind_pair",
        "revision": "1",
    }


def test_lookup_nested_results_do_not_mutate_the_builtins() -> None:
    concepts = load_catalog("awards")
    concepts["definitions"][0]["recognition"]["closed_only"] = False
    assert load_catalog("awards")["definitions"][0]["recognition"]["closed_only"] is True
    narrow = award_concept("omi.riichi.award.kokushi_thirteen_wait")
    narrow["broader"].clear()
    assert award_concept("omi.riichi.award.kokushi_thirteen_wait")["broader"] == [
        "omi.riichi.award.kokushi_musou"
    ]


def test_pinned_provider_metadata_matches_installed_optional_dictionary() -> None:
    config = pytest.importorskip("mahjong.hand_calculating.yaku_config").YakuConfig()
    by_id = {entry.yaku_id: entry for entry in vars(config).values()}
    for binding in load_catalog("provider_bindings")["bindings"]:
        native = binding["native"]
        actual = by_id[native["id"]]
        assert native["class"] == type(actual).__name__
        assert native["name"] == actual.name
        assert native["han_open"] == actual.han_open
        assert native["han_closed"] == actual.han_closed
        assert native["is_yakuman"] == actual.is_yakuman


def test_standard_definitions_include_recognition_and_parameter_valuation() -> None:
    pinfu = award_definition(resolve_native_award("mahjong-python", "2.0.0", 12)["definition_ref"])
    assert pinfu["recognition"]["closed_only"] is True
    assert pinfu["valuation"]["closed"] == {"kind": "fixed", "amount": 1}
    assert pinfu["valuation"]["open"] == {"kind": "ineligible"}
    assert "two-sided" in pinfu["recognition"]["description"]
    tanyao = award_definition(resolve_native_award("mahjong-python", "2.0.0", 13)["definition_ref"])
    assert tanyao["valuation"]["open"]["parameter"] == "open_tanyao"
    big_winds = award_definition(
        resolve_native_award("mahjong-python", "2.0.0", 111)["definition_ref"]
    )
    assert big_winds["valuation"]["closed"]["parameter"] == "double_yakuman"
    assert big_winds["valuation"]["closed"]["when_false"] == 1
    assert big_winds["valuation"]["closed"]["when_true"] == 2


def test_native_metadata_and_reason_coverage_remain_auditable() -> None:
    bindings = load_catalog("provider_bindings")["bindings"]
    assert len(bindings) == 63
    assert {entry["native"]["id"] for entry in bindings} == set(range(40)) | set(range(100, 123))
    assert len(load_catalog("awards")["concepts"]) == 62
    assert len(load_catalog("awards")["definitions"]) == 63
    assert sum(entry["role"] == "bonus" for entry in bindings) == 3
    for entry in bindings:
        assert award_concept(entry["concept_id"])["id"] == entry["concept_id"]
        assert award_definition(entry["definition_ref"])["concept_id"] == entry["concept_id"]
    reasons = load_catalog("fu_reasons")["native_bindings"]
    assert len(reasons) == 16
    base = next(entry for entry in reasons if entry["native_reason"] == "base")
    assert base["relation"] == "context_dependent"
    assert len(base["candidate_definition_refs"]) >= 3
    assert base["subject_inference"] == "not_provided"


def test_units_do_not_conflate_han_bazoro_yakuman_or_points() -> None:
    units = {unit["id"]: unit for unit in load_catalog("units")["units"]}
    assert set(units) == {
        "omi.unit.riichi.han",
        "omi.unit.riichi.fu",
        "omi.unit.riichi.yakuman",
        "omi.unit.game.point",
    }
    assert units["omi.unit.riichi.han"]["counting"]["excludes_bazoro"] is True
    assert units["omi.unit.riichi.han"]["counting"]["includes_bonus"] is True
    assert units["omi.unit.riichi.yakuman"]["quantity"] != units["omi.unit.riichi.han"]["quantity"]


@pytest.mark.parametrize("bad", [True, 1, 1.0, None, "2", "https://private.invalid/secret"])
def test_unsupported_catalog_revisions_never_resolve_or_disclose_input(bad: object) -> None:
    with pytest.raises(OMIError) as caught:
        load_catalog("awards", bad)
    assert "private.invalid" not in caught.value.message


@pytest.mark.parametrize("bad", [True, 12.0, "12", None, -1, 2**53])
def test_native_code_types_and_range_are_strict(bad: object) -> None:
    with pytest.raises(OMIError):
        resolve_native_award("mahjong-python", "2.0.0", bad)


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "omi.riichi.definition.pinfu", "revision": "1", "extra": "private"},
        {"id": "omi.riichi.definition.pinfu", "revision": True},
        {"id": "omi.riichi.definition.pinfu", "revision": "2"},
        {"id": "https://private.invalid/secret", "revision": "1"},
    ],
)
def test_definition_refs_require_exact_local_identity(bad: object) -> None:
    with pytest.raises(OMIError) as caught:
        award_definition(bad)
    assert "private" not in caught.value.message
