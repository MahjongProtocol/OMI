"""Original synthetic hands exercising only the optional structural audit."""

from copy import deepcopy

import pytest

from omi.rules import RuleProfile
from omi.shapes import audit_shapes
from omi.types import Event, NativeRecord, Record, RuleSet
from omi.validation import validate

READY = "1m 2m 3m 4m 5mr 6m 7m 8m 9m 1p 1p 1p E"
UNREADY = "1m 2m 3m 4m 5mr 6m 7m 8m 9m S W N E"
ORPHANS = "1m 9m 1p 9p 1s 9s E S W N P F C"
PAIRS = "1m 1m 9m 9m 1p 1p 9p 9p E E S S P"
LEVELS = ["schema", "references", "replay", "shapes"]


def game(*events, hands=(), players=4, legacy=False):
    data = {
        "hand_id": "hand",
        "round_wind": "E",
        "hand_number": 1,
        "honba": 0,
        "riichi_sticks": 0,
        "dealer": 0,
        "scores": [25000] * players,
        "dora_indicator": "F",
    }
    if hands is not None:
        data["hands"] = [
            hands[i].split() if i < len(hands) and hands[i] else ["?"] * 13 for i in range(players)
        ]
    rows = [("start_game", {}), ("start_hand", data), *events]
    archive = [Event(f"e{i}", i, kind, payload) for i, (kind, payload) in enumerate(rows)]
    seats = [{"seat": i} for i in range(players)]
    source = {"kind": "synthetic", "rights_status": "project_owned"}
    if legacy:
        return Record("test", RuleSet.default(), seats, archive, source)
    rules = RuleProfile.builtin(f"riichi{players}-reference")
    return NativeRecord("test", rules, seats, archive, source)


def declaration(tile="C"):
    return [
        ("draw", {"actor": 0, "tile": tile}),
        ("riichi_declared", {"actor": 0}),
        ("discard", {"actor": 0, "tile": tile, "tsumogiri": True}),
    ]


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("hand", [READY, ORPHANS, PAIRS])
def test_declaration_audits_the_discard_before_acceptance(hand, legacy):
    result = audit_shapes(game(*declaration(), hands=[hand], legacy=legacy))
    assert result.valid and not result.issues and result.checked_levels == LEVELS


def test_audit_is_optional_and_checks_the_post_tedashi_hand():
    record = game(
        ("draw", {"actor": 0, "tile": "P"}),
        ("riichi_declared", {"actor": 0}),
        ("discard", {"actor": 0, "tile": "1m", "tsumogiri": False}),
        ("riichi_accepted", {"actor": 0}),
        hands=[READY],
    )
    assert validate(record).valid
    result = audit_shapes(record)
    assert not result.valid and result.checked_levels == LEVELS
    assert [(i.code, i.path, i.event_ref) for i in result.issues] == [
        ("shape.not_tenpai", "/events/4", "e4")
    ]


def test_tenpai_ignores_tile_exhaustion_outside_own_structure():
    other = "E E E 1s 2s 3s 4s 5s 6s 7s 8s 9s P"
    assert audit_shapes(game(*declaration(), hands=[READY, other])).valid


@pytest.mark.parametrize(
    ("hand", "tile", "complete"),
    [
        (READY, "E", True),
        (UNREADY, "E", False),
        (ORPHANS, "N", True),
        (ORPHANS, "3s", False),
        (PAIRS, "P", True),
        ("1m 1m 1m 1m 9m 9m 1p 1p 9p 9p E E S", "S", False),
        ("1m 2m 3m 4m 5m 6m 7m 8m 9m 1p 1p 1p 5m", "5mr", True),
        ("1m 1m 1m 2m 3m 4m 5m 6m 7m 8m 9m 9m 9m", "5m", True),
    ],
)
def test_tsumo_uses_its_draw_exactly_once(hand, tile, complete):
    record = game(
        ("draw", {"actor": 0, "tile": tile}),
        ("win", {"actor": 0, "target": 0}),
        hands=[hand],
    )
    result = audit_shapes(record)
    assert result.valid == complete
    assert [i.code for i in result.issues] == ([] if complete else ["shape.not_complete"])


def test_a_later_revealed_tsumo_completes_only_the_last_unknown_draw():
    record = game(
        ("draw", {"actor": 0, "tile": "?"}),
        ("win", {"actor": 0, "target": 0, "tile": "E"}),
        hands=[READY],
    )
    before = deepcopy(record.to_dict())
    assert audit_shapes(record).valid
    assert record.to_dict() == before
    record.events[1].data["hands"][0][2] = "?"
    assert audit_shapes(record).issues[0].code == "shape.insufficient_information"


def test_each_ron_uses_the_same_discard_including_an_omitted_win_tile():
    record = game(
        ("draw", {"actor": 0, "tile": "E"}),
        ("discard", {"actor": 0, "tile": "E", "tsumogiri": True}),
        ("win", {"actor": 1, "target": 0}),
        ("win", {"actor": 2, "target": 0, "tile": "E"}),
        ("win", {"actor": 3, "target": 0}),
        hands=["", READY, UNREADY.replace("5mr", "5m")],
    )
    result = audit_shapes(record)
    assert [(i.code, i.event_ref) for i in result.issues] == [
        ("shape.not_complete", "e5"),
        ("shape.insufficient_information", "e6"),
    ]


def test_pon_counts_as_one_group_even_for_a_yakuless_shape():
    record = game(
        ("draw", {"actor": 0, "tile": "1p"}),
        ("discard", {"actor": 0, "tile": "1p", "tsumogiri": True}),
        ("pon", {"actor": 1, "target": 0, "tile": "1p", "consumed": ["1p", "1p"]}),
        ("discard", {"actor": 1, "tile": "P", "tsumogiri": False}),
        ("draw", {"actor": 2, "tile": "E"}),
        ("discard", {"actor": 2, "tile": "E", "tsumogiri": True}),
        ("win", {"actor": 1, "target": 2}),
        hands=["", "1p 1p 1s 2s 3s 4p 5pr 6p 7s 8s 9s E P"],
    )
    assert audit_shapes(record).valid


def test_a_kan_is_one_group_but_cannot_supply_a_fifth_tile_to_a_wait():
    kan = [
        ("draw", {"actor": 0, "tile": "3m"}),
        ("closed_kan", {"actor": 0, "consumed": ["3m"] * 4}),
    ]
    ready = "3m 3m 3m 2p 3p 4p 4s 5s 6s 7s 8s 9s E"
    assert audit_shapes(game(*kan, *declaration(), hands=[ready])).valid
    win = [("draw", {"actor": 0, "tile": "E"}), ("win", {"actor": 0, "target": 0})]
    assert audit_shapes(game(*kan, *win, hands=[ready])).valid
    impossible = "3m 3m 3m 1m 2m 4p 5p 6p 7s 8s 9s E E"
    result = audit_shapes(game(*kan, *declaration(), hands=[impossible]))
    assert [i.code for i in result.issues] == ["shape.not_tenpai"]


def test_sanma_north_extraction_is_neither_a_meld_nor_a_held_tile():
    record = game(
        ("draw", {"actor": 0, "tile": "N"}),
        ("nuki", {"actor": 0, "tile": "N"}),
        ("draw", {"actor": 0, "tile": "E"}),
        ("win", {"actor": 0, "target": 0}),
        players=3,
        hands=["1m 1m 1m 1p 2p 3p 4p 5pr 6p 7s 8s 9s E"],
    )
    assert audit_shapes(record).valid
    record.events[1].data["hands"][0][2] = "2m"
    assert audit_shapes(record).issues[0].code == "reference.payload"


@pytest.mark.parametrize(
    "record",
    [
        game(*declaration(), hands=None),
        game(*declaration(), hands=["? " * 13]),
        game(*declaration()[:-1], hands=[READY]),
        game(
            ("draw", {"actor": 0, "tile": "?"}), ("win", {"actor": 0, "target": 0}), hands=[READY]
        ),
    ],
)
def test_missing_evidence_is_never_a_shape_error_or_a_pass(record):
    result = audit_shapes(record)
    assert not result.valid
    assert [i.code for i in result.issues] == ["shape.insufficient_information"]


def test_invalid_suffix_blocks_every_shape_claim():
    record = game(*declaration(), ("draw", {"actor": 2, "tile": "N"}), hands=[UNREADY])
    result = audit_shapes(record)
    assert not result.valid and not result.checked_levels
    assert [i.code for i in result.issues] == ["turn_conflict"]


def test_no_target_is_distinct_from_a_checked_complete_hand():
    result = audit_shapes(game(("draw_end", {}), ("end_hand", {}), hands=None))
    assert result.valid and result.checked_levels == LEVELS[:-1]
    assert [i.code for i in result.issues] == ["shape.no_targets"]


def test_each_declaration_is_checked_even_if_an_earlier_one_failed():
    record = game(
        *declaration(),
        ("riichi_accepted", {"actor": 0}),
        ("draw", {"actor": 1, "tile": "P"}),
        ("riichi_declared", {"actor": 1}),
        ("discard", {"actor": 1, "tile": "P", "tsumogiri": True}),
        hands=[UNREADY, UNREADY.replace("5mr", "5m")],
    )
    assert [(i.code, i.event_ref) for i in audit_shapes(record).issues] == [
        ("shape.not_tenpai", "e4"),
        ("shape.not_tenpai", "e8"),
    ]
