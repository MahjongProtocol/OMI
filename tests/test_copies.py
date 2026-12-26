from copy import deepcopy
from typing import Any

import pytest

from omi.copies import audit_copies
from omi.observation import observe
from omi.replay import replay
from omi.rules import RuleProfile
from omi.types import Event, NativeRecord, Record, RuleSet


def add(record: NativeRecord, kind: str, data: dict, **ids: Any) -> None:
    seq = len(record.events)
    record.events.append(Event(f"e{seq}", seq, kind, data, {"tile_ids": ids} if ids else None))


def game(players: int = 4) -> NativeRecord:
    hands = [
        "1m 9m 1p 2p 3p 4p 5pr 5p 6p 7p 8p 9p N".split(),
        "1m 9m 1p 2p 3p 4p 5p 6p 7p 8p P P P".split(),
        "1s 2s 3s 4s 5s 6s 7s 8s 9s E S W N".split(),
        "1s 2s 3s 4s 5s 6s 7s 8s 9s E S W N".split(),
    ][:players]
    record = NativeRecord(
        "synthetic-copies",
        RuleProfile.builtin(f"riichi{players}-reference"),
        [{"seat": i} for i in range(players)],
        [],
        {"kind": "synthetic", "rights_status": "project_owned"},
    )
    add(record, "start_game", {})
    add(
        record,
        "start_hand",
        {
            "hand_id": "h1",
            "round_wind": "E",
            "hand_number": 1,
            "honba": 0,
            "riichi_sticks": 0,
            "dealer": 0,
            "scores": [25000] * players,
            "hands": hands,
            "dora_indicator": "F",
        },
        hands=[[f"{i}:{j}" for j in range(13)] for i in range(players)],
        dora_indicator="initial",
    )
    return record


def draw_discard(record: NativeRecord, actor: int, tile: str, key: str) -> None:
    add(record, "draw", {"actor": actor, "tile": tile}, tile=key)
    add(record, "discard", {"actor": actor, "tile": tile, "tsumogiri": True}, tile=key)


@pytest.mark.parametrize("tsumogiri", [True, False])
def test_same_symbol_requires_the_correct_instance_without_leaking_it(tsumogiri: bool) -> None:
    record = game()
    draw_discard(record, 0, "7p", "secret-draw")
    record.events[-1].data["tsumogiri"] = tsumogiri
    record.events[-1].source = {"tile_ids": {"tile": "secret-draw" if tsumogiri else "0:9"}}
    before = record.to_dict()
    assert audit_copies(record).valid
    assert record.to_dict() == before
    visible = observe(list(replay(record))[-1], 0).to_dict()
    assert "secret-draw" not in str(visible)
    record.events[-1].source = {"tile_ids": {"tile": "0:9" if tsumogiri else "secret-draw"}}
    issue = audit_copies(record).issues[0]
    assert issue.code == "tile_id_conflict" and issue.event_ref == "e3"
    assert "secret-draw" not in str(issue.to_dict())
    assert observe(list(replay(record))[-1], 0).to_dict() == visible


@pytest.mark.parametrize("bad_id", ["", "  ", "x" * 65, 1, [], {}, None])
def test_invalid_ids_are_not_coerced(bad_id: object) -> None:
    record = game()
    add(record, "draw", {"actor": 0, "tile": "C"}, tile=bad_id)
    assert audit_copies(record).issues[0].code == "invalid_tile_ids"


def test_missing_evidence_and_incomplete_hands_never_pass() -> None:
    record = game()
    record.events[1].data["hands"][2][3] = "?"
    assert audit_copies(record).issues[0].code == "missing_tile_ids"
    record.events[1].data["hands"][2][3] = "4s"
    record.events[1].source = None
    assert audit_copies(record).issues[0].code == "missing_tile_ids"
    record.events.pop()
    assert not audit_copies(record).valid


def test_shape_uniqueness_and_unknown_fields() -> None:
    record = game()
    source = record.events[1].source
    assert source
    hand = source["tile_ids"]["hands"][0]
    hand[1] = "initial"
    assert audit_copies(record).issues[0].code == "tile_id_conflict"
    hand.pop()
    assert audit_copies(record).issues[0].code == "invalid_tile_ids"
    hand.append("other")
    source["tile_ids"]["other"] = "extra"
    assert audit_copies(record).issues[0].code == "invalid_tile_ids"


def test_complete_preflight_before_any_copy_checks() -> None:
    record = game()
    record.events[1].source = None
    add(record, "draw", {"actor": 2, "tile": "1m"})
    assert audit_copies(record).issues[0].code == "turn_conflict"


@pytest.mark.parametrize("wrong", ["0:6", "1:6"])
def test_reject_wrong_red_or_owner(wrong: str) -> None:
    record = game()
    add(record, "draw", {"actor": 0, "tile": "C"}, tile="draw")
    add(record, "discard", {"actor": 0, "tile": "5p", "tsumogiri": False}, tile=wrong)
    assert audit_copies(record).issues[0].code == "tile_id_conflict"


@pytest.mark.parametrize(
    ("kind", "tile", "used", "ids"),
    [
        ("chi", "3p", ["1p", "2p"], ["1:2", "1:3"]),
        ("open_kan", "P", ["P"] * 3, ["1:10", "1:11", "1:12"]),
    ],
)
def test_call_requires_latest_discard_and_distinct_consumed_ids(
    kind: str, tile: str, used: list[str], ids: list[str]
) -> None:
    record = game()
    draw_discard(record, 0, tile, "called")
    data = {"actor": 1, "target": 0, "tile": tile, "consumed": used}
    add(record, kind, data, tile="called", consumed=ids)
    assert audit_copies(record).valid
    record.events[-1].source = {"tile_ids": {"tile": "wrong", "consumed": ids}}
    assert not audit_copies(record).valid
    record.events[-1].source = {"tile_ids": {"tile": "called", "consumed": [ids[0]] * len(ids)}}
    assert not audit_copies(record).valid


def test_added_kan_references_old_pon_in_any_order_and_only_consumes_the_fourth() -> None:
    record = game()
    draw_discard(record, 0, "P", "called")
    data = {"actor": 1, "target": 0, "tile": "P", "consumed": ["P", "P"]}
    add(record, "pon", data, tile="called", consumed=["1:10", "1:11"])
    add(record, "discard", {"actor": 1, "tile": "1m", "tsumogiri": False}, tile="1:0")
    for actor in [2, 3, 0]:
        draw_discard(record, actor, "C", f"draw{actor}")
    add(record, "draw", {"actor": 1, "tile": "C"}, tile="draw1")
    kan = {"actor": 1, "tile": "P", "consumed": ["P"] * 3}
    add(record, "added_kan", kan, tile="1:12", consumed=["1:11", "called", "1:10"])
    assert audit_copies(record).valid
    record.events[-1].source = {"tile_ids": {"tile": "1:12", "consumed": ["1:11", "1:12", "1:10"]}}
    assert not audit_copies(record).valid


def test_closed_kan_replacement_draw_and_indicators_cannot_reuse_a_copy() -> None:
    record = game()
    record.events[1].data["dealer"] = 1
    add(record, "draw", {"actor": 1, "tile": "P"}, tile="fourth")
    add(
        record,
        "closed_kan",
        {"actor": 1, "consumed": ["P"] * 4},
        consumed=["1:10", "1:11", "1:12", "fourth"],
    )
    add(record, "dora", {"tile": "F"}, tile="second")
    add(record, "draw", {"actor": 1, "tile": "C"}, tile="replacement")
    assert audit_copies(record).valid
    record.events[-1].source = {"tile_ids": {"tile": "fourth"}}
    assert not audit_copies(record).valid
    record.events.pop()
    record.events[-1].source = {"tile_ids": {"tile": "initial"}}
    assert not audit_copies(record).valid


def test_sanma_nuki_and_tsumo_must_reference_the_correct_copies() -> None:
    record = game(3)
    add(record, "draw", {"actor": 0, "tile": "C"}, tile="first")
    add(record, "nuki", {"actor": 0, "tile": "N"}, tile="0:12")
    add(record, "draw", {"actor": 0, "tile": "C"}, tile="second")
    add(record, "win", {"actor": 0, "target": 0, "tile": "C"}, tile="second")
    assert audit_copies(record).valid
    record.events[-1].source = {"tile_ids": {"tile": "first"}}
    assert not audit_copies(record).valid
    record.events[3].source = {"tile_ids": {"tile": "2:12"}}
    assert audit_copies(record).issues[0].event_ref == "e3"


def test_multi_ron_shares_winning_copy_and_revealed_ura() -> None:
    record = game()
    draw_discard(record, 0, "7p", "called")
    for actor in [1, 2]:
        data = {"actor": actor, "target": 0, "tile": "7p", "ura_indicators": ["F"]}
        add(record, "win", data, tile="called", ura_indicators=["ura"])
    assert audit_copies(record).valid
    for tile, ura in [("0:9", "ura"), ("called", "other"), ("called", "initial")]:
        record.events[-1].source = {"tile_ids": {"tile": tile, "ura_indicators": [ura]}}
        assert not audit_copies(record).valid
    record.events.pop()
    record.events[-1].data["ura_indicators"] = ["5pr"]
    assert not audit_copies(record).valid


def test_ids_are_scoped_to_each_hand() -> None:
    record = game()
    draw_discard(record, 0, "C", "repeat")
    add(record, "draw_end", {"deltas": [0] * 4})
    add(record, "end_hand", {})
    start = deepcopy(record.events[1])
    assert start.source
    add(record, "start_hand", {**start.data, "hand_id": "h2"}, **start.source["tile_ids"])
    draw_discard(record, 0, "F", "repeat")
    assert audit_copies(record).valid


def test_legacy_uses_declared_tiles_without_rewriting_or_assigning_ids() -> None:
    native = game()
    draw_discard(native, 0, "C", "opaque/东")
    legacy = Record(
        "synthetic-legacy", RuleSet.default(), native.participants, native.events, native.source
    )
    old = legacy.to_dict()
    assert audit_copies(legacy).to_dict() == {
        "checked_levels": ["copies"],
        "valid": True,
        "issues": [],
    }
    assert legacy.to_dict() == old


def test_missing_win_and_empty_ura_are_distinct() -> None:
    record = game()
    add(record, "draw", {"actor": 0, "tile": "C"}, tile="winning")
    add(record, "win", {"actor": 0, "target": 0})
    win = record.events[-1]
    assert audit_copies(record).issues[0].code == "missing_tile_ids"
    win.data["tile"] = "C"
    win.source = {"tile_ids": {"tile": "winning"}}
    assert audit_copies(record).valid
    win.data["ura_indicators"] = []
    assert audit_copies(record).issues[0].code == "missing_tile_ids"
    win.source["tile_ids"]["ura_indicators"] = []
    assert audit_copies(record).valid
