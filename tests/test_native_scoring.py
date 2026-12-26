"""Native semantics and actual cross-policy scoring, not display-label aliases."""

import copy
from concurrent.futures import ThreadPoolExecutor

from omi.rules import RuleProfile
from omi.scoring import CONDITIONS, ScoreRequest, enrich_scores, score
from omi.types import NativeRecord, Record


def native_request(profile="riichi4-reference", **changes):
    values = {
        "rules": RuleProfile.builtin(profile),
        "tiles": ["2m"] * 3 + ["4p"] * 3 + ["1s", "2s", "3s", "5s", "6s", "7s", "E", "E"],
        "win_tile": "7s",
        "melds": [],
        "win_method": "ron",
        "player_wind": "E",
        "round_wind": "E",
        "conditions": dict.fromkeys(CONDITIONS, False) | {"riichi": True},
        "dora_indicators": ["8p"],
        "ura_indicators": ["8p"],
        "honba": 0,
        "riichi_sticks": 0,
    }
    values.update(changes)
    return ScoreRequest(**values)


def test_actual_fu2_and_fu4_interpretations_and_payments():
    four = score(native_request())
    two = score(native_request("riichi4-fu2"))
    assert (four.status, four.fu, four.payments["main"]) == ("success", 50, 2400)
    assert (two.status, two.fu, two.payments["main"]) == ("success", 40, 2000)
    assert two.to_dict()["totals"]["base_points"] == {"state": "known", "value": 320}
    assert four.to_dict()["totals"]["base_points"] == {"state": "known", "value": 400}
    assert two.to_dict()["profile_evidence"]["substitution"] is False
    assert two.to_dict()["fu_trace"]["trace_completeness"] == "complete"


def test_awards_are_canonical_and_native_evidence_is_preserved():
    result = score(native_request()).to_dict()
    entry = result["awards"][0]
    assert entry["concept_id"] == "omi.riichi.award.riichi"
    assert entry["amount"] == 1
    assert entry["unit"] == "omi.unit.riichi.han"
    assert entry["native"]["id"] == 1
    assert result["provider"]["adapter_revision"] == "1"
    assert result["units_ref"] == {"id": "omi.riichi.units", "revision": "1"}


def test_hand_value_only_does_not_invent_unknown_payment_counters():
    req = native_request(operations=["hand_value"], honba=None, riichi_sticks=None)
    profile = req.rules.to_dict()
    del profile["modules"]["settlement"]
    profile["id"] = "example.hand-only"
    req.rules = RuleProfile.from_dict(profile)
    result = score(req)
    assert result.status == "success"
    assert result.fu == 50
    assert result.payments is None
    assert "settlement" not in result.to_dict()["module_refs"]
    assert result.to_dict()["profile_evidence"]["requested"] == req.rules.to_dict()


def test_default_requested_payment_module_is_not_guessed():
    req = native_request()
    profile = req.rules.to_dict()
    profile["id"] = "example.missing-payments"
    del profile["modules"]["settlement"]
    req.rules = RuleProfile.from_dict(profile)
    result = score(req)
    assert result.status == "unsupported"
    assert result.payments is None


def test_three_player_record_profile_does_not_gain_hand_module():
    result = score(native_request("riichi3-reference"))
    assert result.status == "unsupported"
    assert result.han is None and result.fu is None and result.payments is None


def test_semantic_unknown_module_has_no_nearest_fallback():
    req = native_request()
    profile = req.rules.to_dict()
    profile["id"] = "example.custom"
    profile["modules"]["hand_value"]["revision"] = "999"
    req.rules = RuleProfile.from_dict(profile)
    result = score(req)
    assert result.status == "unsupported"
    assert result.to_dict()["profile_evidence"]["substitution"] is False


def test_bad_conditions_and_missing_ura_are_still_distinct():
    assert score(native_request(ura_indicators=None)).status == "insufficient_information"
    conditions = dict.fromkeys(CONDITIONS, False) | {"tenhou": True, "riichi": True}
    assert score(native_request(conditions=conditions, win_method="tsumo")).status == "invalid_hand"


def test_parallel_profiles_keep_native_backend_globals_untouched():
    from mahjong.hand_calculating.hand import HandCalculator

    native_globals = dict(HandCalculator.estimate_hand_value.__globals__)
    policies = ["riichi4-reference", "riichi4-fu2"] * 24
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda profile: score(native_request(profile)), policies))
    assert [result.fu for result in results] == [50, 40] * 24
    assert all(
        HandCalculator.estimate_hand_value.__globals__[k] is v for k, v in native_globals.items()
    )


def test_native_request_roundtrip_and_legacy_json_stability():
    req = native_request(operations=["hand_value"])
    assert ScoreRequest.from_dict(req.to_dict()).to_dict() == req.to_dict()
    import json
    from pathlib import Path

    original = json.loads(Path("fixtures/scoring/riichi-ron.json").read_text())
    legacy = ScoreRequest.from_dict(original)
    assert "operations" not in legacy.to_dict()
    assert legacy.to_dict() == original


def test_native_json_mathematical_integer_counters_are_normalized():
    raw = native_request().to_dict()
    raw["honba"] = 1.0
    raw["riichi_sticks"] = 2.0
    req = ScoreRequest.from_dict(raw)
    assert type(req.honba) is int and req.honba == 1
    assert type(req.riichi_sticks) is int and req.riichi_sticks == 2
    assert score(req).payments["total"] == 4700
    assert score(native_request(honba=1.0)).status == "invalid_hand"


def test_profile_parameters_really_control_open_tanyao_and_trace_adjustment():
    fields = {
        "tiles": [
            "2m",
            "3m",
            "4m",
            "2p",
            "3p",
            "4p",
            "5p",
            "5p",
            "4s",
            "5s",
            "6s",
            "6s",
            "7s",
            "8s",
        ],
        "win_tile": "8s",
        "melds": [{"type": "chi", "tiles": ["2m", "3m", "4m"]}],
        "conditions": dict.fromkeys(CONDITIONS, False),
        "ura_indicators": None,
    }
    yes = score(native_request(**fields))
    no = score(native_request("riichi4-no-open-tanyao", **fields))
    assert yes.status == "success" and yes.han == 1 and yes.fu == 30
    assert no.status == "no_yaku"
    req = native_request(**fields)
    data = req.rules.to_dict()
    data["id"] = "example.open-adjustment10"
    data["modules"]["hand_value"]["parameters"]["open_no_fu_adjustment"] = 10
    req.rules = RuleProfile.from_dict(data)
    ten = score(req)
    assert ten.fu == yes.fu == 30
    assert yes.fu_trace["subtotal_before_rounding"] == 22
    assert ten.fu_trace["subtotal_before_rounding"] == 30


def test_red_inventory_does_not_disappear_when_bonus_policy_is_disabled():
    req = native_request(
        tiles=["2m", "3m", "4m", "2p", "3p", "4p", "5pr", "5p", "2s", "3s", "4s", "5s", "6s", "7s"],
        win_tile="7s",
        win_method="tsumo",
    )
    enabled = score(req)
    data = req.rules.to_dict()
    data["id"] = "example.no-red-bonus"
    data["modules"]["hand_value"]["parameters"]["aka_dora"] = False
    req.rules = RuleProfile.from_dict(data)
    disabled = score(req)
    assert enabled.status == disabled.status == "success"
    assert enabled.han == disabled.han + 1
    assert not any(award["concept_id"].endswith("aka_dora") for award in disabled.awards)


def test_chiitoitsu_fixed_fu_and_kokushi_applicability():
    req = native_request(
        tiles=["1m", "1m", "2m", "2m", "3p", "3p", "4p", "4p", "5s", "5s", "6s", "6s", "C", "C"],
        win_tile="C",
        conditions=dict.fromkeys(CONDITIONS, False),
        ura_indicators=None,
    )
    result = score(req)
    assert result.status == "success" and result.fu == 25
    assert result.to_dict()["fu_trace"]["trace_completeness"] == "complete"
    req = native_request(
        tiles=["1m", "1m", "9m", "1p", "9p", "1s", "9s", "E", "S", "W", "N", "P", "F", "C"],
        win_tile="1s",
        conditions=dict.fromkeys(CONDITIONS, False),
        ura_indicators=None,
    )
    result = score(req)
    assert result.status == "success" and result.fu is None
    assert result.to_dict()["totals"]["fu"] == {"state": "not_applicable"}


def test_native_enrichment_preserves_legacy_analyses_and_source():
    from omi.io import read_record

    old = read_record(__import__("pathlib").Path("fixtures/scoring/explicit-context-record.json"))
    assert isinstance(old, Record)
    old.analyses.append({"type": "scoring", "example": "legacy-opaque"})
    record = NativeRecord(
        old.record_id,
        RuleProfile.builtin("riichi4-reference"),
        old.participants,
        old.events,
        old.source,
        analyses=copy.deepcopy(old.analyses),
    )
    before = record.to_dict()
    enriched = enrich_scores(record)
    assert record.to_dict() == before
    assert enriched.events[-1].data == record.events[-1].data
    assert enriched.analyses[0] == old.analyses[0]
    assert enriched.analyses[-1]["format_version"] == "0.2.0-draft.1"
    assert enriched.analyses[-1]["score"]["status"] == "success"
    assert enriched.analyses[-1]["conflicts"][0]["field"] == "han"
