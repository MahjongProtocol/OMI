"""Synthetic scoring proofs; these assert calculation, not game legality."""

import copy

import pytest

from omi.scoring import CONDITIONS, ScoreRequest, enrich_scores, score
from omi.types import Event, Record, RuleSet


def request(**changes):
    values = {
        "rules": RuleSet.default(),
        "tiles": ["1m", "2m", "3m", "4m", "5m", "6m", "1p", "2p", "3p", "7s", "8s", "9s", "P", "P"],
        "win_tile": "6m",
        "melds": [],
        "win_method": "ron",
        "player_wind": "S",
        "round_wind": "E",
        "conditions": dict.fromkeys(CONDITIONS, False) | {"riichi": True},
        "dora_indicators": ["N"],
        "ura_indicators": ["N"],
        "honba": 0,
        "riichi_sticks": 0,
    }
    values.update(changes)
    return ScoreRequest(**values)


def test_unknown_ura_is_not_silently_zero():
    result = score(request(ura_indicators=None))
    assert result.status == "insufficient_information"
    assert result.han is None
    assert result.payments is None


def test_missing_condition_is_not_silently_false():
    context = dict.fromkeys(CONDITIONS, False) | {"riichi": True}
    del context["ippatsu"]
    assert score(request(conditions=context)).status == "insufficient_information"


def test_rinshan_cannot_be_claimed_without_own_kan():
    conditions = dict.fromkeys(CONDITIONS, False) | {"rinshan": True}
    assert (
        score(request(conditions=conditions, win_method="tsumo", ura_indicators=None)).status
        == "invalid_hand"
    )


@pytest.mark.parametrize(
    "first,wind,extra",
    [
        ("tenhou", "E", "riichi"),
        ("chiihou", "S", "riichi"),
        ("tenhou", "E", "haitei"),
        ("chiihou", "S", "haitei"),
    ],
)
def test_first_draw_flags_cannot_conflict(first, wind, extra):
    conditions = dict.fromkeys(CONDITIONS, False) | {first: True, extra: True}
    result = score(
        request(
            conditions=conditions,
            player_wind=wind,
            win_method="tsumo",
            ura_indicators=["N"] if extra == "riichi" else None,
        )
    )
    assert result.status == "invalid_hand"


def test_rinshan_cancels_ippatsu():
    result = score(
        request(
            tiles=["1m"] * 4 + ["4m", "5m", "6m", "1p", "2p", "3p", "7s", "8s", "9s", "P", "P"],
            melds=[{"type": "closed_kan", "tiles": ["1m"] * 4}],
            win_method="tsumo",
            conditions=dict.fromkeys(CONDITIONS, False)
            | {"riichi": True, "rinshan": True, "ippatsu": True},
        )
    )
    assert result.status == "invalid_hand"


def test_exact_ron_and_bonus_are_separate():
    result = score(request(ura_indicators=["1m"]))
    assert result.status == "success"
    assert (result.han, result.fu) == (2, 40)
    assert result.payments["main"] == 2600
    assert [item["name"] for item in result.yaku] == ["Riichi"]
    assert [(item["name"], item["han"]) for item in result.bonuses] == [("Ura Dora", 1)]
    assert result.provider == {"id": "mahjong-python", "version": "2.0.0"}
    assert result.decomposition == {"state": "missing"}


def test_dora_without_yaku_is_no_yaku():
    result = score(
        request(
            conditions=dict.fromkeys(CONDITIONS, False), dora_indicators=["2m"], ura_indicators=None
        )
    )
    assert result.status == "no_yaku"
    assert result.payments is None


@pytest.mark.parametrize(
    "changes",
    [
        {"honba": -1},
        {"riichi_sticks": -1},
        {"win_tile": "9p"},
        {"ura_indicators": []},
        {"dora_indicators": []},
    ],
)
def test_invalid_input_is_distinct_from_missing(changes):
    assert score(request(**changes)).status == "invalid_hand"


def test_hidden_tiles_are_insufficient():
    req = request()
    req.tiles[0] = "?"
    assert score(req).status == "insufficient_information"


def test_false_or_non_bool_flags_are_not_equivalent():
    conditions = dict.fromkeys(CONDITIONS, False)
    conditions["riichi"] = 1
    assert score(request(conditions=conditions)).status == "invalid_hand"


def test_unsupported_rule_changes_are_not_ignored():
    req = request()
    req.rules.scoring["kiriage"] = True
    assert score(req).status == "unsupported"


def test_rule_boolean_and_integer_are_not_interchangeable():
    req = request()
    req.rules.scoring["has_aka_dora"] = 1
    assert score(req).status == "unsupported"


def test_unsafe_result_integers_are_not_emitted():
    result = score(request(honba=9007199254740991))
    assert result.status == "invalid_hand"
    assert result.payments is None


def test_unsupported_replay_has_consistent_per_win_results():
    record = record_with_win()
    record.extensions.append(
        {
            "id": "example:unknown",
            "version": "1",
            "scope": "semantic",
            "critical": False,
            "data": {},
        }
    )
    enriched = enrich_scores(record)
    assert enriched.analyses[-1]["event_ref"] == "win"
    assert enriched.analyses[-1]["score"]["status"] == "unsupported"


def test_duplicate_red_and_fifth_tile_fail_before_backend():
    req = request()
    req.tiles[3:5] = ["5mr", "5mr"]
    assert score(req).status == "invalid_hand"
    req = request()
    req.tiles[:5] = ["1m"] * 5
    assert score(req).status == "invalid_hand"


def test_closed_kan_counts_once_and_preserves_menzen():
    req = request(
        tiles=["1m"] * 4 + ["4m", "5m", "6m", "1p", "2p", "3p", "7s", "8s", "9s", "P", "P"],
        melds=[{"type": "closed_kan", "tiles": ["1m"] * 4}],
        win_method="tsumo",
        conditions=dict.fromkeys(CONDITIONS, False) | {"rinshan": True},
        dora_indicators=["N", "N"],
        ura_indicators=None,
    )
    result = score(req)
    assert result.status == "success"
    assert (result.han, result.fu) == (2, 60)
    assert result.payments["total"] == 4000


def test_meld_must_be_disjoint_subset_with_winning_tile_concealed():
    req = request(melds=[{"type": "pon", "tiles": ["C"] * 3}])
    assert score(req).status == "invalid_hand"
    req = request(
        melds=[{"type": "chi", "tiles": ["4m", "5m", "6m"]}],
        conditions=dict.fromkeys(CONDITIONS, False),
    )
    assert score(req).status == "invalid_hand"


def test_kokushi_yakuman_is_not_ordinary_han_or_fu():
    req = request(
        tiles=["1m", "1m", "9m", "1p", "9p", "1s", "9s", "E", "S", "W", "N", "P", "F", "C"],
        win_tile="1s",
        conditions=dict.fromkeys(CONDITIONS, False),
        dora_indicators=["2m"],
        ura_indicators=None,
    )
    result = score(req)
    assert result.status == "success"
    assert result.yakuman_multiplier == 1
    assert result.han is None and result.fu is None
    assert result.knowledge["han"] == {"state": "not_applicable"}
    assert result.knowledge["fu"] == {"state": "not_applicable"}
    assert result.backend_result["han"] == 13
    assert result.payments["total"] == 32000


def test_double_kokushi_has_two_yakuman_units():
    req = request(
        tiles=["1m", "1m", "9m", "1p", "9p", "1s", "9s", "E", "S", "W", "N", "P", "F", "C"],
        win_tile="1m",
        conditions=dict.fromkeys(CONDITIONS, False),
        dora_indicators=["2m"],
        ura_indicators=None,
    )
    result = score(req)
    assert result.yakuman_multiplier == 2
    assert result.payments["total"] == 64000


def test_red_bonus_is_preserved_and_honba_deposits_stay_separate():
    req = request(
        tiles=["2m", "3m", "4m", "2p", "3p", "4p", "5pr", "5p", "2s", "3s", "4s", "5s", "6s", "7s"],
        win_tile="7s",
        win_method="tsumo",
        honba=2,
        riichi_sticks=3,
    )
    result = score(req)
    assert result.status == "success"
    assert (result.han, result.fu) == (7, 20)
    assert result.bonuses[0]["name"] == "Aka Dora"
    assert result.bonuses[0]["han"] == 1
    assert result.payments == {
        "main": 6000,
        "additional": 3000,
        "main_bonus": 200,
        "additional_bonus": 200,
        "kyoutaku_bonus": 3000,
        "total": 15600,
        "yaku_level": "haneman",
    }


def test_optional_dependency_missing_returns_explicit_unsupported(monkeypatch):
    from importlib.metadata import PackageNotFoundError

    import omi.scoring

    def missing(_name):
        raise PackageNotFoundError("mahjong")

    monkeypatch.setattr(omi.scoring, "version", missing)
    result = score(request())
    assert result.status == "unsupported"
    assert result.issues[0]["code"] == "dependency_missing"


def test_unknown_optional_settings_and_unknown_conditions_are_rejected():
    req = request()
    req.rules.scoring["is_three_player"] = True
    assert score(req).status == "unsupported"
    req = request()
    req.conditions["nuki"] = False
    assert score(req).status == "unsupported"


def test_request_roundtrip_and_score_snapshots_do_not_alias():
    req = request()
    restored = ScoreRequest.from_dict(req.to_dict())
    before = copy.deepcopy(restored.to_dict())
    a = score(restored)
    score(request(ura_indicators=["1m"]))
    assert a.han == 1
    assert restored.to_dict() == before
    data = a.to_dict()
    data["yaku"].clear()
    assert a.yaku


def record_with_win(*, include_conditions=False):
    hand = ["1m", "2m", "3m", "4m", "5m", "1p", "2p", "3p", "7s", "8s", "9s", "P", "P"]
    win = {
        "actor": 0,
        "target": 0,
        "tile": "6m",
        "ura_indicators": ["N"],
        "source_result": {
            "han": {"state": "known", "value": 99},
            "fu": {"state": "missing"},
            "yaku": {"state": "missing"},
        },
    }
    if include_conditions:
        win["scoring_conditions"] = dict.fromkeys(CONDITIONS, False) | {"riichi": True}
    return Record(
        "synthetic-scoring",
        RuleSet.default(),
        [{"seat": i} for i in range(4)],
        [
            Event("game", 0, "start_game", {}),
            Event(
                "start",
                1,
                "start_hand",
                {
                    "hand_id": "h1",
                    "round_wind": "E",
                    "hand_number": 1,
                    "honba": 0,
                    "riichi_sticks": 0,
                    "dealer": 0,
                    "scores": [25000] * 4,
                    "hands": [hand] + [["?"] * 13 for _ in range(3)],
                    "dora_indicator": "N",
                },
            ),
            Event("draw", 2, "draw", {"actor": 0, "tile": "6m"}),
            Event("win", 3, "win", win),
        ],
        {"kind": "synthetic", "license": "CC0-1.0"},
    )


def test_enrichment_missing_context_preserves_source_and_input():
    record = record_with_win()
    before = record.to_dict()
    enriched = enrich_scores(record)
    assert record.to_dict() == before
    assert enriched.events[-1].data == record.events[-1].data
    assert enriched.analyses[-1]["score"]["status"] == "insufficient_information"


def test_enrichment_stores_conflict_separately():
    record = record_with_win(include_conditions=True)
    enriched = enrich_scores(record)
    assert enriched.events[-1].data["source_result"]["han"]["value"] == 99
    assert enriched.analyses[-1]["score"]["status"] == "success"
    assert enriched.analyses[-1]["conflicts"][0]["field"] == "han"


def test_multiple_winners_do_not_each_receive_single_winner_payments():
    record = record_with_win()
    start = record.events[1]
    ready = list(start.data["hands"][0])
    start.data["hands"] = [["?"] * 13, ready, ready, ["?"] * 13]
    record.events = record.events[:2] + [
        Event("draw", 2, "draw", {"actor": 0, "tile": "6m"}),
        Event("discard", 3, "discard", {"actor": 0, "tile": "6m", "tsumogiri": True}),
        Event("win1", 4, "win", {"actor": 1, "target": 0, "tile": "6m"}),
        Event("win2", 5, "win", {"actor": 2, "target": 0, "tile": "6m"}),
    ]
    enriched = enrich_scores(record)
    assert [a["score"]["status"] for a in enriched.analyses] == ["unsupported"] * 2
    assert all(a["score"]["issues"][0]["code"] == "multi_win_settlement" for a in enriched.analyses)
