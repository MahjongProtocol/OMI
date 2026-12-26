"""The optional environment adapter uses only its documented per-seat interface."""

import json
from pathlib import Path

import pytest

import omi


class Move:
    def __init__(self, tile, face="7m"):
        self.tile = tile
        self.face = face

    def to_mjai(self):
        return json.dumps({"actor": 0, "type": "dahai", "pai": self.face})


class Seat:
    player_id = 0
    drawn_tile = 26
    forced_tedashi = False

    def __init__(self):
        self.available = [Move(26), Move(25), Move(24)]

    def legal_actions(self):
        return self.available

    def new_events(self):
        r = omi.read_record(Path("conformance/riichi-held.json"))
        r.events = r.events[:3]
        r.analyses = []
        for e in r.events:
            e.source = None
        log = omi.export_mjai(r, dialect="riichilab-log-v1").events
        return list(map(json.dumps, log))

    @property
    def hands(self):
        raise AssertionError("Adapter must not inspect concealed hands")


def test_simulator_distinguishes_draw_from_held_ids_without_exposing_them():
    from omi.adapters.riichienv import bind

    seat = Seat()
    session = omi.RiichiSession(omi.riichi_rules(), 0)
    turn = bind(session, seat)
    inputs = turn.input
    assert inputs["candidates"] == [
        {"type": "discard", "tile": "7m", "tsumogiri": False},
        {"type": "discard", "tile": "7m", "tsumogiri": True},
    ]
    assert "request_id" not in inputs
    inputs["candidates"].clear()
    assert turn.choose(1) is seat.available[0]
    assert turn.choose(1) is seat.available[0]
    assert turn.evidence("applied")["response"]["value"]["tsumogiri"] is True
    with pytest.raises(omi.OMIError):
        turn.choose(0)


def test_simulator_uses_only_own_supplied_legal_actions_and_no_order_hint():
    from omi.adapters.riichienv import bind

    seat = Seat()
    turn = bind(omi.RiichiSession(omi.riichi_rules(), 0), seat)
    seat.available.reverse()
    other = bind(omi.RiichiSession(omi.riichi_rules(), 0), seat)
    assert turn.input == other.input
    assert other.choose(0).tile != seat.drawn_tile
    with pytest.raises(omi.OMIError):
        bind(omi.RiichiSession(omi.riichi_rules(), 1), seat)
    seat.available[0].tile = None
    with pytest.raises(omi.OMIError):
        bind(omi.RiichiSession(omi.riichi_rules(), 0), seat)


def test_first_discard_display_only_requires_matching_rule():
    from omi.adapters.riichienv import bind

    seat = Seat()
    seat.forced_tedashi = True
    with pytest.raises(omi.OMIError):
        bind(omi.RiichiSession(omi.riichi_rules(), 0), seat)
    turn = bind(omi.RiichiSession(omi.riichi_rules(dealer_first_discard="always_hand"), 0), seat)
    assert len(turn.input["candidates"]) == 1


def test_simulator_keeps_scored_actions_outside_its_policy_input():
    from omi.adapters.riichienv import bind

    goal = omi.Objective.builtin("2246")
    session = omi.RiichiSession(omi.riichi_rules(), 0, objective=goal)
    turn = bind(session, Seat())
    original = turn.input
    prediction = turn.prediction(
        {
            "model_ref": {"id": "example.model", "revision": "1"},
            "metric": "logit",
            "scale": 100,
            "amounts": [-17, 2],
            "perspective": "actor",
        }
    )
    assert turn.input == original
    assert prediction["objective"] == goal.to_dict()
    assert prediction["entries"][1] == {"action": original["candidates"][1], "amount": 2}
    assert "request_id" not in prediction
