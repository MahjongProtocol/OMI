from __future__ import annotations

from copy import deepcopy

import pytest

from omi.observation import observe
from omi.replay import replay
from omi.rules import RuleProfile
from omi.types import Event, NativeRecord, OMIError


def make_native(*actions: tuple[str, dict]) -> NativeRecord:
    hands = [
        ["1m", "9m", "1p", "2p", "3p", "4p", "5pr", "6p", "7p", "8p", "9p", "E", "N"],
        ["1s", "2s", "3s", "4s", "5sr", "6s", "7s", "8s", "9s", "E", "S", "W", "N"],
        ["1m", "9m", "1p", "2p", "3p", "1s", "2s", "3s", "E", "S", "W", "P", "C"],
    ]
    prefix = [
        ("start_game", {}),
        (
            "start_hand",
            {
                "hand_id": "synthetic-native-hand",
                "round_wind": "E",
                "hand_number": 1,
                "honba": 0,
                "riichi_sticks": 0,
                "dealer": 0,
                "scores": [35000] * 3,
                "hands": hands,
                "dora_indicator": "F",
            },
        ),
    ]
    events = [Event(f"e{i}", i, kind, data) for i, (kind, data) in enumerate([*prefix, *actions])]
    return NativeRecord(
        "synthetic-native",
        RuleProfile.builtin("riichi3-reference"),
        [{"seat": seat} for seat in range(3)],
        events,
        {"synthetic": True, "provenance": "Original synthetic finite riichi3 test"},
    )


def test_native_sanma_frames_have_exactly_three_seats_and_nuki_transition() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "F"}),
        ("nuki", {"actor": 0, "tile": "N"}),
        ("draw", {"actor": 0, "tile": "P"}),
        ("discard", {"actor": 0, "tile": "P", "tsumogiri": True}),
        ("draw", {"actor": 1, "tile": "C"}),
    )
    frames = list(replay(record))
    for frame in frames:
        assert frame.players == 3
        for vector in (
            frame.hands,
            frame.rivers,
            frame.melds,
            frame.nuki,
            frame.riichi_declared,
            frame.riichi_accepted,
            frame.visible_history,
        ):
            assert len(vector) == 3
    assert frames[3].nuki == [[{"actor": 0, "tile": "N"}], [], []]
    assert "N" not in frames[3].hands[0]
    assert "F" in frames[3].hands[0]
    assert len(frames[3].hands[0]) == 13
    assert frames[3].current_actor == 0 and frames[3].phase == "awaiting_draw"
    assert len(frames[4].hands[0]) == 14
    assert frames[-1].current_actor == 1
    assert observe(frames[3], 1).to_dict()["profile"] == "riichi3.conservative-player-view.v1"


@pytest.mark.parametrize("tile", ["2m", "5m", "8m", "5mr"])
def test_removed_inventory_symbols_do_not_execute(tile: str) -> None:
    with pytest.raises(OMIError) as error:
        list(replay(make_native(("draw", {"actor": 0, "tile": tile}))))
    assert error.value.code == "reference.payload"
    assert error.value.path.startswith("/events/2/")


def test_sanma_wraps_turns_without_a_fourth_seat() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "F"}),
        ("discard", {"actor": 0, "tile": "F", "tsumogiri": True}),
        ("draw", {"actor": 1, "tile": "F"}),
        ("discard", {"actor": 1, "tile": "F", "tsumogiri": True}),
        ("draw", {"actor": 2, "tile": "F"}),
        ("discard", {"actor": 2, "tile": "F", "tsumogiri": True}),
    )
    assert list(replay(record))[-1].current_actor == 0
    record.events.append(Event("wrong-seat", len(record.events), "draw", {"actor": 3, "tile": "P"}))
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "reference.payload"


def test_chi_is_not_enabled_for_sanma_record_module() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "F"}),
        ("discard", {"actor": 0, "tile": "1p", "tsumogiri": False}),
        ("chi", {"actor": 1, "target": 0, "tile": "1p", "consumed": ["2p", "3p"]}),
    )
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code in {"unsupported_event", "rule_event_conflict"}


def test_nuki_requires_own_draw_and_a_held_north() -> None:
    record = make_native(("nuki", {"actor": 0, "tile": "N"}))
    with pytest.raises(OMIError):
        list(replay(record))
    record = make_native(
        ("draw", {"actor": 0, "tile": "F"}),
        ("nuki", {"actor": 0, "tile": "N"}),
    )
    record.events[1].data["hands"][0][-1] = "P"
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "tile_not_held"


def test_nuki_public_tiles_remain_in_the_physical_ledger() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "N"}),
        ("nuki", {"actor": 0, "tile": "N"}),
        ("draw", {"actor": 0, "tile": "N"}),
        ("nuki", {"actor": 0, "tile": "N"}),
        ("draw", {"actor": 0, "tile": "N"}),
    )
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "tile_count_conflict"


def test_nuki_into_missing_hand_consumes_one_unknown_slot_without_fabrication() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "?"}),
        ("nuki", {"actor": 0, "tile": "N"}),
        ("draw", {"actor": 0, "tile": "P"}),
    )
    record.events[1].data.pop("hands")
    frames = list(replay(record))
    assert frames[3].hands[0] is None
    assert frames[3].unknown_hand_counts[0] == 13
    assert observe(frames[3], 0).to_dict()["hands"][0] == {"state": "missing"}


def test_robbed_north_is_explicitly_unsupported() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "F"}),
        ("nuki", {"actor": 0, "tile": "N"}),
        ("win", {"actor": 1, "target": 0, "tile": "N"}),
    )
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "unsupported_transition"


def test_three_player_riichi_deposit_and_source_settlement_are_not_payment_inference() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "F"}),
        ("riichi_declared", {"actor": 0}),
        ("discard", {"actor": 0, "tile": "F", "tsumogiri": True}),
        ("riichi_accepted", {"actor": 0, "deltas": [-1000, 0, 0]}),
        (
            "win",
            {"actor": 1, "target": 0, "deltas": [-2000, 3000, 0], "scores": [32000, 38000, 35000]},
        ),
        ("end_hand", {}),
    )
    frames = list(replay(record))
    assert frames[5].scores == [34000, 35000, 35000] and frames[5].pool == 1
    assert frames[-1].scores == [32000, 38000, 35000] and frames[-1].pool == 0
    assert sum(frames[-1].scores) == 105000


def test_nuki_state_does_not_survive_the_next_hand() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "F"}),
        ("nuki", {"actor": 0, "tile": "N"}),
        ("draw_end", {"deltas": [0, 0, 0]}),
        ("end_hand", {}),
    )
    next_hand = deepcopy(record.events[1].data)
    next_hand["hand_id"] = "second-synthetic-native-hand"
    next_hand["hand_number"] = 3
    next_hand["dealer"] = 2
    record.events.append(Event("next", len(record.events), "start_hand", next_hand))
    frame = list(replay(record))[-1]
    assert frame.nuki == [[], [], []]
    assert frame.current_actor == 2


def test_unknown_record_module_cannot_execute_by_custom_profile_name() -> None:
    record = make_native()
    data = record.rules.to_dict()
    data["id"] = "caller-custom-name"
    data["modules"]["record"]["id"] = "unreviewed.record"
    record.rules = RuleProfile.from_dict(data)
    with pytest.raises(OMIError):
        list(replay(record))


def test_native_unknown_initial_indicator_is_preserved_as_missing_information() -> None:
    record = make_native()
    record.events[1].data["dora_indicator"] = "?"
    frame = list(replay(record))[-1]
    assert frame.indicators == ["?"]
    assert observe(frame, 0).to_dict()["indicators"] == [{"state": "missing"}]


def test_native_direct_replay_does_not_ignore_unknown_payload_fields() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "F"}),
        ("nuki", {"actor": 0, "tile": "N", "unknown_semantic_bonus": 13}),
    )
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "reference.payload"


@pytest.mark.parametrize(
    ("draw", "discard"),
    [("5pr", "5pr"), ("5p", "5p"), ("?", "5p"), ("P", "P")],
)
def test_tedashi_cannot_consume_the_just_drawn_slot(draw: str, discard: str) -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": draw}),
        ("discard", {"actor": 0, "tile": discard, "tsumogiri": False}),
    )
    if draw == "5pr":
        record.events[1].data["hands"][0][6] = "5p"
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "tile_not_held"
    assert error.value.event_ref == "e3"


@pytest.mark.parametrize("tsumogiri", [False, True])
def test_same_face_copies_keep_the_same_hand_but_distinct_discard_modes(tsumogiri: bool) -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "7p"}),
        ("discard", {"actor": 0, "tile": "7p", "tsumogiri": tsumogiri}),
    )
    frames = list(replay(record))
    assert frames[-1].hands[0] == frames[1].hands[0]
    assert frames[-1].rivers[0][-1]["tsumogiri"] is tsumogiri
    assert frames[-1].visible_history[2][-1]["tsumogiri"] is tsumogiri


def test_tedashi_uses_a_prior_unknown_slot_and_keeps_the_matching_draw() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "5p"}),
        ("discard", {"actor": 0, "tile": "5p", "tsumogiri": False}),
    )
    record.events[1].data["hands"][0][0] = "?"
    frames = list(replay(record))
    assert frames[-2].unknown_hand_counts[0] == 1
    assert frames[-1].unknown_hand_counts[0] == 0
    assert "5p" in frames[-1].hands[0]


@pytest.mark.parametrize("missing", [False, True])
def test_tedashi_with_a_missing_slot_cannot_duplicate_a_unique_red(missing: bool) -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "5pr"}),
        ("discard", {"actor": 0, "tile": "5pr", "tsumogiri": False}),
    )
    if missing:
        record.events[1].data.pop("hands")
    else:
        record.events[1].data["hands"][0][6] = "?"
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "tile_count_conflict"
    assert error.value.event_ref == "e3"


def test_post_call_discard_has_no_draw_to_discard() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "P"}),
        ("discard", {"actor": 0, "tile": "P", "tsumogiri": True}),
        ("pon", {"actor": 1, "target": 0, "tile": "P", "consumed": ["P", "P"]}),
        ("discard", {"actor": 1, "tile": "9s", "tsumogiri": True}),
    )
    record.events[1].data["hands"][1][:2] = ["P", "P"]
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "draw_discard_conflict"
    record.events[-1].data["tsumogiri"] = False
    assert "9s" not in list(replay(record))[-1].hands[1]


def test_riichi_declaration_can_be_tedashi_but_accepted_riichi_locks_the_hand() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "F"}),
        ("riichi_declared", {"actor": 0}),
        ("discard", {"actor": 0, "tile": "9m", "tsumogiri": False}),
        ("riichi_accepted", {"actor": 0}),
        ("draw", {"actor": 1, "tile": "P"}),
        ("discard", {"actor": 1, "tile": "P", "tsumogiri": True}),
        ("draw", {"actor": 2, "tile": "C"}),
        ("discard", {"actor": 2, "tile": "C", "tsumogiri": True}),
        ("draw", {"actor": 0, "tile": "7p"}),
        ("discard", {"actor": 0, "tile": "7p", "tsumogiri": False}),
    )
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "riichi_order_conflict"
    assert error.value.event_ref == record.events[-1].event_id
    record.events[-1].data["tsumogiri"] = True
    assert list(replay(record))[-1].riichi_accepted[0]


@pytest.mark.parametrize(
    ("scores", "sticks"), [([35000, 35000, 35000], 0), ([33000, 36000, 35000], 1)]
)
def test_next_hand_must_continue_known_balances_and_sticks(scores: list[int], sticks: int) -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "F"}),
        ("riichi_declared", {"actor": 0}),
        ("discard", {"actor": 0, "tile": "F", "tsumogiri": True}),
        ("riichi_accepted", {"actor": 0}),
        ("draw_end", {"deltas": [0, 0, 0]}),
        ("end_hand", {}),
    )
    start = deepcopy(record.events[1].data)
    start.update(hand_id="next", scores=scores, riichi_sticks=sticks)
    record.events.append(Event("next", len(record.events), "start_hand", start))
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "score_conflict"
    assert error.value.event_ref == "next"
    record.events[-3].data.clear()
    frames = list(replay(record))
    assert frames[-2].scores is None and frames[-2].pool is None
    assert frames[-1].scores == scores and frames[-1].pool == sticks


def test_self_draw_cannot_be_the_source_of_a_followup_discard_win() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "P"}),
        ("win", {"actor": 0, "target": 0}),
        ("win", {"actor": 1, "target": 0}),
    )
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "settlement_order_conflict"


def test_riichi_and_open_calls_are_mutually_exclusive() -> None:
    locked = make_native(
        ("draw", {"actor": 0, "tile": "F"}),
        ("riichi_declared", {"actor": 0}),
        ("discard", {"actor": 0, "tile": "9m", "tsumogiri": False}),
        ("riichi_accepted", {"actor": 0}),
        ("draw", {"actor": 1, "tile": "F"}),
        ("discard", {"actor": 1, "tile": "F", "tsumogiri": True}),
        ("pon", {"actor": 0, "target": 1, "tile": "F", "consumed": ["F", "F"]}),
    )
    locked.events[1].data["hands"][0][0] = "F"
    open_hand = make_native(
        ("draw", {"actor": 0, "tile": "P"}),
        ("discard", {"actor": 0, "tile": "P", "tsumogiri": True}),
        ("pon", {"actor": 1, "target": 0, "tile": "P", "consumed": ["P", "P"]}),
        ("riichi_declared", {"actor": 1}),
    )
    open_hand.events[1].data["hands"][1][:2] = ["P", "P"]
    for record in (locked, open_hand):
        with pytest.raises(OMIError) as error:
            list(replay(record))
        assert error.value.code == "riichi_order_conflict"
        assert error.value.event_ref == record.events[-1].event_id


def test_tsumo_revealing_an_unknown_draw_checks_inventory_without_changing_prior_view() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "?"}),
        ("win", {"actor": 0, "target": 0, "tile": "5pr"}),
    )
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "tile_count_conflict"
    record.events[-1].data["tile"] = "5p"
    frames = list(replay(record))
    assert frames[-2].hands[0][-1] == "?"
    assert frames[-1].visible_history[1][-1]["tile"] == {"state": "known", "value": "5p"}


def test_ura_must_not_reuse_a_concealed_red_or_the_revealed_winning_copy() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "?"}),
        ("win", {"actor": 0, "target": 0, "tile": "5p", "ura_indicators": ["5sr"]}),
    )
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert (error.value.code, error.value.event_ref) == ("tile_count_conflict", "e3")
    record.events[1].data["hands"][1][4] = "5s"
    record.events[-1].data["tile"] = "5sr"
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "reference.inventory"


def test_multi_ron_shares_one_private_ura_inventory_until_the_next_hand() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "C"}),
        ("discard", {"actor": 0, "tile": "C", "tsumogiri": True}),
        ("win", {"actor": 1, "target": 0, "ura_indicators": ["E"]}),
        ("win", {"actor": 2, "target": 0, "ura_indicators": ["E"]}),
        ("end_hand", {}),
    )
    start = deepcopy(record.events[1].data)
    start.update(hand_id="h2", dora_indicator="E")
    record.events.append(Event("next", 7, "start_hand", start))
    views = [observe(f, 0).to_dict() for f in replay(record)]
    record.events[4].data.pop("ura_indicators")
    record.events[5].data["ura_indicators"] = []
    assert views == [observe(f, 0).to_dict() for f in replay(record)]
    record.events[4].data["ura_indicators"] = ["E"]
    record.events[5].data["ura_indicators"] = ["W"]
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert (error.value.code, error.value.event_ref) == ("ura_conflict", "e5")


@pytest.mark.parametrize("awarded", [-1000, 1, 1000])
def test_missing_first_settlement_does_not_hide_invalid_later_deltas(awarded: int) -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "C"}),
        ("discard", {"actor": 0, "tile": "C", "tsumogiri": True}),
        ("win", {"actor": 1, "target": 0}),
        ("win", {"actor": 2, "target": 0, "deltas": [-2000, 0, 2000 + awarded]}),
    )
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert (error.value.code, error.value.event_ref) == ("score_conservation", "e5")
    record.events[-1].data["deltas"] = [-2000, 0, 2000]
    frame = list(replay(record))[-1]
    assert frame.scores is None and frame.pool is None


def test_recovered_balances_cannot_keep_a_pool_already_awarded_in_the_same_event() -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "C"}),
        ("discard", {"actor": 0, "tile": "C", "tsumogiri": True}),
        ("win", {"actor": 1, "target": 0}),
        ("win", {"actor": 2, "target": 0, "deltas": [-2000, 0, 3000], "scores": [35000] * 3}),
    )
    record.events[1].data["riichi_sticks"] = 1
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "score_conservation"
    record.events[-1].data["scores"] = [31000, 37000, 38000]
    assert list(replay(record))[-1].pool == 0


@pytest.mark.parametrize("sign", [-1, 1])
def test_derived_settlement_scores_remain_safe_integers(sign: int) -> None:
    record = make_native(("draw_end", {"deltas": [sign, -sign, 0]}))
    record.events[1].data["scores"][0] = sign * (2**53 - 1)
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert error.value.code == "unsafe_integer"
    record.events[1].data["scores"][0] -= sign
    assert list(replay(record))[-1].scores[0] == sign * (2**53 - 1)


@pytest.mark.parametrize("field", ["scores", "riichi_sticks"])
def test_derived_deposit_balances_remain_safe_integers(field: str) -> None:
    record = make_native(
        ("draw", {"actor": 0, "tile": "C"}),
        ("riichi_declared", {"actor": 0}),
        ("discard", {"actor": 0, "tile": "C", "tsumogiri": True}),
        ("riichi_accepted", {"actor": 0}),
    )
    if field == "scores":
        record.events[1].data[field][0] = -(2**53 - 1)
    else:
        record.events[1].data[field] = 2**53 - 1
    with pytest.raises(OMIError) as error:
        list(replay(record))
    assert (error.value.code, error.value.event_ref) == ("unsafe_integer", "e5")
