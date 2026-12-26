"""Synthetic two-hand exchanges distinguish game completion from a cut recording."""

from __future__ import annotations

from copy import deepcopy

import pytest

import omi


def synthetic(two_hands=True):
    data = []

    def add(kind, **fields):
        data.append(omi.Event(f"e{len(data)}", len(data), kind, fields))

    add("start_game")
    for i in range(2 if two_hands else 1):
        add(
            "start_hand",
            hand_id=f"h{i}",
            round_wind="E",
            hand_number=i + 1,
            honba=0,
            dealer=0,
            riichi_sticks=0,
            scores=[25000] * 4,
            dora_indicator="P",
            hands=["1m 2m 3m 4m 5m 6m 7m 8m 9m 3s 4s 5s E".split()]
            + [["?"] * 13 for _ in range(3)],
        )
        add("draw", actor=0, tile="7m")
        add("discard", actor=0, tile="7m", tsumogiri=bool(i))
        add("draw", actor=1, tile="S")
        add("discard", actor=1, tile="S", tsumogiri=True)
        add("draw_end", deltas=[0] * 4)
        add("end_hand")
    add("end_game")
    return omi.NativeRecord(
        "synthetic",
        omi.RuleProfile.builtin("riichi4-reference"),
        [{"seat": i} for i in range(4)],
        data,
        {"kind": "synthetic"},
    )


def test_transition_scope_changes_terminal_boundary_and_assigns_outcomes_once():
    record = synthetic()
    original = record.to_dict()
    first, last = omi.iter_transitions(record, 0, scope="game")
    hand1, hand2 = omi.iter_transitions(record, 0, scope="hand")
    assert first["decision"]["action"]["tsumogiri"] is False
    assert last["decision"]["action"]["tsumogiri"] is True
    assert first["decision"]["observation"]["history"][-1]["type"] == "draw"
    assert first["next_observation"]["value"] == last["decision"]["observation"]
    assert first["next_observation"]["value"]["player"] == 0
    assert [x["type"] for x in first["outcomes"]] == ["end_hand"]
    assert [x["type"] for x in last["outcomes"]] == ["end_hand", "end_game"]
    assert first["terminated"] == {"state": "known", "value": False}
    assert last["terminated"] == {"state": "known", "value": True}
    for hand in (hand1, hand2):
        assert hand["next_observation"]["value"]["phase"] == "between_hands"
        assert hand["terminated"] == {"state": "known", "value": True}
        assert hand["truncated"] == {"state": "known", "value": False}
        assert len(hand["outcomes"]) == 1
    first["next_observation"]["value"]["history"].clear()
    assert last["decision"]["observation"]["history"]
    assert record.to_dict() == original


def test_transition_eof_is_unknown_without_explicit_cutoff():
    r = synthetic(False)
    r.events.pop()
    row = next(omi.iter_transitions(r, 0, scope="game"))
    assert row["terminated"] == row["truncated"] == row["next_observation"] == {"state": "missing"}
    assert len(row["outcomes"]) == 1
    assert next(omi.iter_transitions(r, 0, scope="hand"))["terminated"]["value"]
    row = next(omi.iter_transitions(r, 0, scope="game", cutoff="time_limit"))
    assert row["truncated"] == {"state": "known", "value": True}
    assert row["terminated"] == {"state": "known", "value": False}
    assert row["cutoff"] == "time_limit"
    assert row["next_observation"]["value"]["phase"] == "between_hands"


def test_known_absence_of_options_is_not_a_decision_or_a_voluntary_pass():
    r = synthetic(False)
    r.analyses.append(
        {
            "type": "learning.decision.experimental.v1",
            "actor": 2,
            "event_ref": "e3",
            "basis": "simulation",
            "resolution": "unavailable",
            "candidates": {"state": "known", "value": []},
            "response": {"state": "not_applicable"},
        }
    )
    assert any(d["actor"] == 2 for d in omi.iter_decisions(r))
    assert not list(omi.iter_transitions(r, 2, scope="game"))


def test_explicit_pass_and_later_commit_link_even_if_opponent_draws_between_them():
    r = synthetic(False)
    action = {"type": "pass"}
    r.analyses.append(
        {
            "type": "learning.decision.experimental.v1",
            "actor": 1,
            "event_ref": "e3",
            "basis": "source",
            "resolution": "passed",
            "candidates": {"state": "known", "value": [action]},
            "response": {"state": "known", "value": action},
        }
    )
    rows = omi.iter_transitions(r, 1, scope="game")
    first = next(rows)
    assert first["decision"]["evidence"]["value"]["response"]["value"] == action
    assert "action" not in first["decision"]
    assert not first["outcomes"]
    first["next_observation"]["value"].clear()
    r.events[-1].type = "other"
    assert next(rows)["decision"]["observation"]["player"] == 1


@pytest.mark.parametrize(
    "actor,scope,cutoff",
    [
        (0, "round", None),
        (True, "game", None),
        (-1, "game", None),
        (4, "hand", None),
        (0, "hand", "external_stop"),
        (1, "game", "time_limit"),
        (2, "game", "missing"),
    ],
)
def test_options_must_be_explicit_and_consistent(actor, scope, cutoff):
    with pytest.raises(omi.OMIError):
        next(omi.iter_transitions(synthetic(), actor, scope=scope, cutoff=cutoff))


def test_invalid_late_labels_and_unsupported_extensions_block_first_transition():
    r = synthetic()
    for kind in ("analysis", "extension", "future"):
        bad = deepcopy(r)
        if kind == "extension":
            bad.extensions = [
                {
                    "id": "custom",
                    "version": "1",
                    "data": {},
                    "critical": False,
                    "scope": "annotation",
                }
            ]
        else:
            bad.analyses.append(
                {
                    "event_ref": bad.events[-1].event_id,
                    "type": "learning.outcome.experimental.v1"
                    if kind == "analysis"
                    else "learning.future",
                }
            )
        with pytest.raises(omi.OMIError):
            next(omi.iter_transitions(bad, 0, scope="game"))
