from copy import deepcopy

import pytest

from omi.replay import replay
from omi.types import Event, OMIError, Record, RuleSet


def make_record(*actions: tuple[str, dict]) -> Record:
    hands = [
        ["1m", "2m", "3m", "4m", "5m", "6m", "7m", "8m", "9m", "E", "S", "W", "N"],
        ["1p", "2p", "3p", "4p", "5p", "6p", "7p", "8p", "9p", "E", "S", "W", "N"],
        ["1s", "2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "E", "S", "W", "N"],
        ["1m", "2m", "3m", "1p", "2p", "3p", "1s", "2s", "3s", "P", "P", "F", "C"],
    ]
    prefix = [
        ("start_game", {}),
        (
            "start_hand",
            {
                "hand_id": "synthetic-hand",
                "round_wind": "E",
                "hand_number": 1,
                "honba": 0,
                "riichi_sticks": 0,
                "dealer": 0,
                "scores": [25000] * 4,
                "hands": hands,
                "dora_indicator": "F",
            },
        ),
    ]
    events = [Event(f"e{i}", i, kind, data) for i, (kind, data) in enumerate([*prefix, *actions])]
    return Record("synthetic", RuleSet.default(), [], events, {"synthetic": True})


def test_snapshots_and_draw_discard_turn() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "C"}),
        ("discard", {"actor": 0, "tile": "C", "tsumogiri": True}),
        ("draw", {"actor": 1, "tile": "F"}),
    )
    frames = list(replay(record))
    assert len(frames) == len(record.events)
    assert frames[2].hands[0][-1] == "C"
    assert frames[3].current_actor == 1
    assert frames[3].hands[0] is not None and len(frames[3].hands[0]) == 13
    frames[2].hands[0].clear()
    assert frames[3].hands[0] is not None and len(frames[3].hands[0]) == 13


@pytest.mark.parametrize(
    "actions,code",
    [
        ([("draw", {"actor": 1, "tile": "C"})], "turn_conflict"),
        (
            [
                ("draw", {"actor": 0, "tile": "C"}),
                ("discard", {"actor": 0, "tile": "9p", "tsumogiri": False}),
            ],
            "tile_not_held",
        ),
        (
            [
                ("draw", {"actor": 0, "tile": "C"}),
                ("discard", {"actor": 0, "tile": "1m", "tsumogiri": True}),
            ],
            "draw_discard_conflict",
        ),
        ([("opaque", {"source_type": "novel"})], "unsupported_event"),
        ([("end_hand", {})], "phase_conflict"),
    ],
)
def test_impossible_transitions_fail(actions: list[tuple[str, dict]], code: str) -> None:
    with pytest.raises(OMIError) as error:
        list(replay(make_record(*actions)))
    assert error.value.code == code


def test_missing_hands_remain_missing_while_unknown_slots_are_consumed() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "?"}),
        ("discard", {"actor": 0, "tile": "C", "tsumogiri": False}),
    )
    record.events[1].data.pop("hands")
    frames = list(replay(record))
    assert frames[-1].hands[0] is None
    assert frames[-1].unknown_hand_counts[0] == 13


@pytest.mark.parametrize("explicit", [False, True])
def test_riichi_deposit_exactly_once(explicit: bool) -> None:
    acceptance = {"actor": 0}
    if explicit:
        acceptance.update(scores=[24000, 25000, 25000, 25000], deltas=[-1000, 0, 0, 0])
    record = make_record(
        ("draw", {"actor": 0, "tile": "C"}),
        ("riichi_declared", {"actor": 0}),
        ("discard", {"actor": 0, "tile": "C", "tsumogiri": True}),
        ("riichi_accepted", acceptance),
    )
    frame = list(replay(record))[-1]
    assert frame.scores == [24000, 25000, 25000, 25000]
    assert frame.riichi_sticks == 1
    assert sum(frame.scores) + frame.pool * 1000 == 100000
    record.events.append(Event("duplicate", 6, "riichi_accepted", {"actor": 0}))
    with pytest.raises(OMIError, match="already accepted"):
        list(replay(record))


def test_conflicting_source_settlement_is_rejected() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "C"}),
        (
            "win",
            {
                "actor": 0,
                "target": 0,
                "deltas": [3000, -1000, -1000, -1000],
                "scores": [30000, 24000, 24000, 24000],
            },
        ),
    )
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "score_conflict"


def test_multiple_wins_settle_before_end_hand() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "C"}),
        ("discard", {"actor": 0, "tile": "C", "tsumogiri": True}),
        ("win", {"actor": 1, "target": 0, "deltas": [-1000, 1000, 0, 0]}),
        ("win", {"actor": 2, "target": 0, "deltas": [-2000, 0, 2000, 0]}),
        ("end_hand", {}),
        ("end_game", {}),
    )
    frames = list(replay(record))
    assert frames[4].phase == "settlement"
    assert frames[5].scores == [22000, 26000, 27000, 25000]
    assert frames[-1].phase == "game_ended"


def test_tile_counts_include_hands_and_indicator() -> None:
    record = make_record()
    record.events[1].data["hands"][0] = ["1m"] * 13
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "tile_count_conflict"


def test_red_variant_is_not_interchangeable_for_known_removal() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "C"}),
        ("discard", {"actor": 0, "tile": "5mr", "tsumogiri": False}),
    )
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "tile_not_held"


def test_added_kan_removes_only_fourth_tile() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "P"}),
        ("discard", {"actor": 0, "tile": "P", "tsumogiri": True}),
        ("pon", {"actor": 3, "target": 0, "tile": "P", "consumed": ["P", "P"]}),
        ("discard", {"actor": 3, "tile": "C", "tsumogiri": False}),
        ("draw", {"actor": 0, "tile": "C"}),
        ("discard", {"actor": 0, "tile": "C", "tsumogiri": True}),
        ("draw", {"actor": 1, "tile": "C"}),
        ("discard", {"actor": 1, "tile": "C", "tsumogiri": True}),
        ("draw", {"actor": 2, "tile": "C"}),
        ("discard", {"actor": 2, "tile": "C", "tsumogiri": True}),
        ("draw", {"actor": 3, "tile": "P"}),
        ("added_kan", {"actor": 3, "tile": "P", "consumed": ["P", "P", "P"]}),
        ("draw", {"actor": 3, "tile": "F"}),
    )
    # Keep the synthetic wall sequence physically possible.
    record.events[1].data["hands"][3][-1] = "9s"
    record.events[5].data["tile"] = "9s"
    for i in [6, 7, 8, 9, 10, 11]:
        record.events[i].data["tile"] = "7p" if i < 8 else ("7s" if i < 10 else "7m")
    frames = list(replay(record))
    assert frames[-2].melds[3][0]["type"] == "added_kan"
    assert frames[-2].melds[3][0]["tiles"] == ["P"] * 4
    assert frames[-2].melds[3][0]["consumed"] == ["P"] * 3
    assert frames[-2].hands[3] is not None and len(frames[-2].hands[3]) == 10
    assert len(frames[-1].hands[3]) == 11


def test_unsupported_rules_and_extensions_do_not_pass() -> None:
    record = make_record()
    record.extensions.append({"id": "unknown", "critical": False})
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "unsupported_extension"
    record.extensions.clear()
    record.rules = deepcopy(record.rules)
    record.rules.id = "custom"
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "unsupported_rules"


def test_missing_settlement_invalidates_current_balances_and_later_deltas() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "C"}),
        ("discard", {"actor": 0, "tile": "C", "tsumogiri": True}),
        ("win", {"actor": 1, "target": 0}),
        ("win", {"actor": 2, "target": 0, "deltas": [-2000, 0, 2000, 0]}),
    )
    frames = list(replay(record))
    assert frames[-2].scores is None and frames[-2].pool is None
    assert frames[-1].scores is None and frames[-1].pool is None
    assert frames[-1].source_scores == [25000] * 4
    record.events[-1].data["scores"] = [22000, 26000, 27000, 25000]
    recovered = list(replay(record))[-1]
    assert recovered.scores == [22000, 26000, 27000, 25000]
    assert recovered.pool == 0


def test_score_conservation_extends_between_hands() -> None:
    record = make_record(("draw_end", {"deltas": [0, 0, 0, 0]}), ("end_hand", {}))
    data = deepcopy(record.events[1].data)
    data["hand_id"] = "second-hand"
    data["scores"] = [35000] * 4
    record.events.append(Event("next-hand", len(record.events), "start_hand", data))
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "score_conservation"


def test_closed_kan_and_replacement_draw_preserve_physical_counts() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "C"}),
        ("closed_kan", {"actor": 0, "consumed": ["5m", "5m", "5m", "5mr"]}),
        ("dora", {"tile": "P"}),
        ("draw", {"actor": 0, "tile": "F"}),
        ("discard", {"actor": 0, "tile": "F", "tsumogiri": True}),
    )
    record.events[1].data["hands"][0][:4] = ["5m", "5m", "5m", "5mr"]
    record.events[1].data["hands"][0][4] = "4m"
    frames = list(replay(record))
    assert frames[3].melds[0][0]["tiles"] == ["5m", "5m", "5m", "5mr"]
    assert frames[3].phase == "awaiting_draw"
    assert len(frames[-1].hands[0]) == 10
    assert frames[-1].indicators == ["F", "P"]


def test_chi_references_discard_and_marks_it_called() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "C"}),
        ("discard", {"actor": 0, "tile": "1m", "tsumogiri": False}),
        ("chi", {"actor": 1, "target": 0, "tile": "1m", "consumed": ["2m", "3m"]}),
        ("discard", {"actor": 1, "tile": "9p", "tsumogiri": False}),
    )
    record.events[1].data["hands"][1][:2] = ["2m", "3m"]
    frames = list(replay(record))
    assert frames[4].rivers[0][-1]["called"]
    assert frames[4].melds[1][0]["tiles"] == ["2m", "3m", "1m"]
    assert frames[-1].current_actor == 2


def test_open_kan_requires_replacement_draw() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "C"}),
        ("discard", {"actor": 0, "tile": "C", "tsumogiri": True}),
        ("open_kan", {"actor": 1, "target": 0, "tile": "C", "consumed": ["C"] * 3}),
        ("draw", {"actor": 1, "tile": "F"}),
        ("discard", {"actor": 1, "tile": "F", "tsumogiri": True}),
    )
    record.events[1].data["hands"][1][:3] = ["C"] * 3
    record.events[1].data["hands"][3][-1] = "9s"
    frames = list(replay(record))
    assert frames[4].phase == "awaiting_draw"
    assert frames[4].current_actor == 1
    assert frames[-1].current_actor == 2


@pytest.mark.parametrize("tiles", [["5mr", "5mr"], ["5m"] * 4])
def test_five_variant_conflicts_fail(tiles: list[str]) -> None:
    record = make_record()
    record.events[1].data["hands"][0][: len(tiles)] = tiles
    record.events[1].data["hands"][0][4] = "4m"
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "tile_count_conflict"


def test_known_draw_into_missing_hand_is_counted_physically() -> None:
    record = make_record(("draw", {"actor": 0, "tile": "C"}))
    record.events[1].data["hands"][0] = None
    record.events[1].data["hands"][1][:4] = ["C"] * 4
    record.events[1].data["hands"][3][-1] = "9s"
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "tile_count_conflict"


def test_unknown_draw_revealed_by_tsumogiri_retains_old_known_copy() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "?"}),
        ("discard", {"actor": 0, "tile": "E", "tsumogiri": True}),
    )
    frame = list(replay(record))[-1]
    assert frame.hands[0] == record.events[1].data["hands"][0]
    assert "?" not in frame.hands[0]


def test_robbed_kan_reports_unsupported_transition_not_illegal_source() -> None:
    record = make_record(
        ("draw", {"actor": 0, "tile": "C"}),
        ("closed_kan", {"actor": 0, "consumed": ["5m", "5m", "5m", "5mr"]}),
        ("win", {"actor": 1, "target": 0, "tile": "5m"}),
    )
    record.events[1].data["hands"][0][:4] = ["5m", "5m", "5m", "5mr"]
    record.events[1].data["hands"][0][4] = "4m"
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "unsupported_transition"


def test_rules_do_not_match_by_python_boolean_number_coercion() -> None:
    record = make_record()
    record.rules.scoring["has_aka_dora"] = 1
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "unsupported_rules"


def test_multi_hand_prefix_has_bounded_visible_history() -> None:
    record = make_record()
    hand = deepcopy(record.events[1].data)
    record.events = [record.events[0]]
    for number in range(100):
        data = deepcopy(hand)
        data["hand_id"] = f"synthetic-bounded-history-{number}"
        for kind, payload in [
            ("start_hand", data),
            ("draw_end", {"deltas": [0, 0, 0, 0]}),
            ("end_hand", {}),
        ]:
            seq = len(record.events)
            record.events.append(Event(f"event-{seq}", seq, kind, payload))
    frames = list(replay(record))
    assert len(frames) == 301
    assert all(len(history) <= 128 for frame in frames for history in frame.visible_history)
    assert frames[-1].visible_revisions == [301] * 4
    assert len(record.events) == 301
