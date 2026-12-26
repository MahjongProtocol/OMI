from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from omi.observation import observe, project, project_history
from omi.types import OMIError


def frame() -> Any:
    return SimpleNamespace(
        hands=[["1m", "5mr", "?"], ["2p", "3p"], ["E", "S"], ["N", "P"]],
        unknown_hand_counts=[1, 0, 0, 0],
        rivers=[[{"actor": 0, "tile": "9m", "tsumogiri": False, "called": False}], [], [], []],
        melds=[[], [], [], []],
        scores=[25000, 25000, 25000, 25000],
        source_scores=[25000, 25000, 25000, 25000],
        riichi_sticks=0,
        indicators=["1p"],
        phase="await_discard",
        current_actor=0,
        last_draw={"actor": 0, "tile": "5mr"},
        last_discard={"actor": 0, "tile": "9m", "tsumogiri": False},
        riichi_declared=[False, False, False, False],
        riichi_accepted=[False, False, False, False],
        round_wind="E",
        hand_number=1,
        dealer=0,
        honba=0,
        visible_revisions=[3, 3, 3, 3],
        visible_history=[
            [
                {"type": "start_game", "source": {"names": ["private-name"]}},
                {"type": "draw", "actor": 0, "tile": "5mr", "seq": 124},
                {"type": "discard", "actor": 0, "tile": "9m", "tsumogiri": False},
            ]
            for _ in range(4)
        ],
        source={"record_id": "private-record", "wall": ["C"]},
        analyses=[{"future_winner": 0}],
        extensions=[{"private_label": "oracle"}],
        ura_indicators=["7s"],
    )


def test_hand_knowledge_preserves_own_red_and_missing_slots() -> None:
    view = project(frame(), 0)
    assert view["hands"][0] == {
        "state": "known",
        "value": [
            {"state": "known", "value": "1m"},
            {"state": "known", "value": "5mr"},
            {"state": "missing"},
        ],
    }
    assert view["hands"][1:] == [{"state": "hidden"}] * 3
    assert view["riichi_sticks"] == {"state": "known", "value": 0}
    assert view["profile"] == "riichi4.conservative-player-view.v1"
    assert view["player"] == 0
    assert "revision" not in view
    assert "history" not in view


def test_missing_hand_never_becomes_an_exact_unknown_slot_count() -> None:
    state = frame()
    state.hands[0] = None
    state.unknown_hand_counts[0] = 13
    view = observe(state, 0).to_dict()
    assert view["hands"][0] == {"state": "missing"}
    state.unknown_hand_counts[0] = 14
    assert observe(state, 0).to_dict() == view


@given(
    other_hand=st.lists(st.sampled_from(["1m", "5mr", "5m", "E", "?", "C"]), max_size=14),
    private_draw=st.sampled_from(["1m", "5mr", "5m", "E", "?", "C"]),
    secret=st.text(max_size=40),
)
def test_actor_input_is_identical_under_concealed_and_archive_changes(
    other_hand: list[str], private_draw: str, secret: str
) -> None:
    original = frame()
    original.last_draw = {"actor": 1, "tile": "E"}
    original.visible_history[0].append({"type": "draw", "actor": 1, "tile": "E"})
    changed = copy.deepcopy(original)
    changed.hands[1:] = [other_hand, list(reversed(other_hand)), []]
    changed.unknown_hand_counts[1:] = [13, 7, 1]
    changed.last_draw["tile"] = private_draw
    changed.visible_history[0][-1]["tile"] = private_draw
    changed.source = {"record_id": secret, "wall": other_hand}
    changed.analyses = [{"future_winner": secret}]
    changed.extensions = [{"private_label": secret}]
    changed.ura_indicators = other_hand
    changed.source_scores = [100, 200, 300, 400]
    changed.global_sequence = 999
    changed.future_events = [{"type": "win", "actor": 3}]
    assert observe(original, 0).to_dict() == observe(changed, 0).to_dict()


def test_closed_kan_red_composition_is_concealed_even_for_owner() -> None:
    original = frame()
    changed = copy.deepcopy(original)
    for state, tiles in (
        (original, ["5m"] * 4),
        (changed, ["5mr", "5m", "5m", "5m"]),
    ):
        state.melds[0] = [{"type": "closed_kan", "actor": 0, "consumed": tiles, "tiles": tiles}]
        state.visible_history[0].append({"type": "closed_kan", "actor": 0, "consumed": tiles})
    assert observe(original, 0).to_dict() == observe(changed, 0).to_dict()
    assert project(original, 0)["melds"][0] == [
        {"type": "closed_kan", "actor": 0, "kind": {"state": "known", "value": "5m"}, "count": 4}
    ]


def test_own_red_and_public_tile_changes_are_visible() -> None:
    original = frame()
    changed = copy.deepcopy(original)
    changed.hands[0][1] = "5m"
    assert observe(original, 0).to_dict() != observe(changed, 0).to_dict()
    changed = copy.deepcopy(original)
    changed.rivers[0][0]["tile"] = "5mr"
    assert observe(original, 0).to_dict() != observe(changed, 0).to_dict()
    changed = copy.deepcopy(original)
    changed.indicators = ["2p"]
    assert observe(original, 0).to_dict() != observe(changed, 0).to_dict()


def test_observation_uses_only_visible_revision_and_detaches_mutable_values() -> None:
    state = frame()
    state.visible_revisions = [7, 999, 1000, 1001]
    observation = observe(state, 0)
    first = observation.to_dict()
    assert first["revision"] == 7
    state.hands[0][0] = "2m"
    state.visible_history[0].clear()
    assert observation.to_dict() == first
    first["scores"]["value"][0] = 0
    first["hands"][0]["value"].clear()
    assert observation.to_dict()["scores"]["value"][0] == 25000
    assert len(observation.to_dict()["hands"][0]["value"]) == 3


def test_causal_history_has_a_deep_allowlist_and_no_identifiers() -> None:
    state = frame()
    state.visible_history[0].append(
        {
            "type": "win",
            "actor": 1,
            "target": 0,
            "tile": "5mr",
            "deltas": [-8000, 8000, 0, 0],
            "scores": [17000, 33000, 25000, 25000],
            "source_result": {"yaku": ["future-label"]},
            "ura_indicators": ["C"],
            "source": {"names": ["private-name"]},
            "seq": 100,
            "event_id": "private-event",
            "extensions": [{"private_label": "oracle"}],
        }
    )
    view = observe(state, 0).to_dict()
    assert view["history"][0] == {"type": "start_game"}
    assert view["history"][1] == {
        "type": "draw",
        "actor": 0,
        "tile": {"state": "known", "value": "5mr"},
    }
    assert set(view["history"][-1]) == {"type", "actor", "target", "tile", "deltas", "scores"}
    serialized = json.dumps(view)
    for forbidden in (
        "private-name",
        "private-record",
        "private-event",
        "source_result",
        "ura_indicators",
        "extensions",
        "future-label",
        "oracle",
        '"seq"',
        '"source"',
        '"analyses"',
    ):
        assert forbidden not in serialized


def test_unknown_event_does_not_enter_executable_observation() -> None:
    with pytest.raises(OMIError, match="Unsupported observation event"):
        project_history("opaque", {"source_type": "oracle"}, 0)


def test_missing_scores_and_pool_are_not_fabricated_zeroes() -> None:
    state = frame()
    state.scores = None
    state.riichi_sticks = None
    view = project(state, 0)
    assert view["scores"] == {"state": "missing"}
    assert view["riichi_sticks"] == {"state": "missing"}
    state.scores = [0, 0, 0, 0]
    state.riichi_sticks = 0
    view = project(state, 0)
    assert view["scores"] == {"state": "known", "value": [0, 0, 0, 0]}
    assert view["riichi_sticks"] == {"state": "known", "value": 0}


def test_no_draw_is_not_applicable_and_missing_draw_is_not_known_zero() -> None:
    state = frame()
    state.last_draw = None
    state.last_discard = None
    state.current_actor = None
    state.round_wind = None
    view = project(state, 0)
    assert view["last_draw"] == {"state": "not_applicable"}
    assert view["last_discard"] == {"state": "not_applicable"}
    assert view["current_actor"] == {"state": "not_applicable"}
    assert view["round_wind"] == {"state": "missing"}
    state.last_draw = {"actor": 0, "tile": "?"}
    assert project(state, 0)["last_draw"] == {
        "state": "known",
        "value": {"actor": 0, "tile": {"state": "missing"}},
    }
    state.last_draw = {"actor": 1, "tile": "?"}
    assert project(state, 0)["last_draw"]["value"]["tile"] == {"state": "hidden"}


@pytest.mark.parametrize("player", [-1, 4, True, "0", None])
def test_invalid_player_is_rejected(player: Any) -> None:
    with pytest.raises(OMIError, match="Player"):
        observe(frame(), player)


def test_replayed_private_source_and_future_changes_preserve_same_actor_input() -> None:
    from omi.io import read_record
    from omi.replay import replay

    root = Path(__file__).resolve().parents[1] / "fixtures" / "privacy"
    a = list(replay(read_record(root / "own-view-a.json")))[4]
    b = list(replay(read_record(root / "own-view-b.json")))[4]
    assert observe(a, 0).to_dict() == observe(b, 0).to_dict()
    assert observe(a, 1).to_dict() != observe(b, 1).to_dict()
    for player in range(4):
        assert observe(a, player).to_dict()["revision"] == 5


def test_actor_history_window_is_explicit_and_bounded_even_for_polluted_frames() -> None:
    state = frame()
    state.visible_history[0] = [
        {"type": "start_game", "source": {"names": ["archive-only"]}} for _ in range(301)
    ]
    view = observe(state, 0).to_dict()
    assert len(view["history"]) == 128
    assert view["history_limit"] == 128
    assert view["history_scope"] == "recent-visible-events"
    assert all(entry == {"type": "start_game"} for entry in view["history"])
    assert "history_total" not in view and "global_count" not in view
