"""Synthetic scores are annotations, never observations or realized returns."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

import omi

VECTOR = Path(__file__).parents[1] / "conformance" / "riichi-held.json"


def prediction():
    return {
        "type": "learning.prediction.experimental.v1",
        "event_ref": "e2",
        "actor": 0,
        "model_ref": {"id": "example.policy", "revision": "checkpoint-1"},
        "perspective": "actor",
        "metric": "selection_probability",
        "scale": 100,
        "entries": [
            {"action": {"type": "discard", "tile": "7m", "tsumogiri": True}, "amount": 60},
            {"action": {"type": "discard", "tile": "7m", "tsumogiri": False}, "amount": 40},
        ],
    }


def test_predictions_bind_by_exact_action_without_changing_the_visible_prefix(tmp_path):
    record = omi.read_record(VECTOR)
    original = next(omi.iter_decisions(record))
    assert "predictions" not in original
    view = list(omi.iter_visible_events(record, 0))
    estimate = prediction()
    raw = deepcopy(estimate)
    raw.update(
        perspective="privileged",
        metric="action_value",
        objective={"id": "example.rank-plus-chips", "revision": "1"},
        unit="PT",
        horizon="game",
    )
    raw["entries"][0]["amount"] = -70
    record.analyses.extend([estimate, raw])
    assert omi.audit_learning(record).valid
    path = tmp_path / "exchange.jsonl"
    record.write(path)
    restored = omi.read_record(path)
    row = next(omi.iter_decisions(restored))
    assert row.pop("predictions") == [estimate, raw]
    assert row == original
    assert view == list(omi.iter_visible_events(restored, 0))
    assert "example.policy" not in json.dumps(omi.build_dataset([restored]).to_dict())
    assert "checkpoint-1" not in json.dumps(list(omi.iter_outcomes(restored)))
    assert next(omi.iter_transitions(restored, 0, scope="game"))["decision"]["predictions"] == [
        estimate,
        raw,
    ]


@pytest.mark.parametrize(
    "problem",
    [
        "duplicate",
        "same_action_twice",
        "stale",
        "wrong_seat",
        "source",
        "invented",
        "bool",
        "negative",
        "sum",
        "incomplete",
        "unknown_options",
        "no_objective",
        "not_integer",
        "untyped",
    ],
)
def test_prediction_must_be_unambiguous_and_typed(problem):
    r = omi.read_record(VECTOR)
    p = prediction()
    r.analyses.append(p)
    if problem == "duplicate":
        r.analyses.append(deepcopy(p))
    elif problem == "same_action_twice":
        p["entries"][0]["action"]["tsumogiri"] = False
    elif problem == "stale":
        p["event_ref"] = "e3"
    elif problem == "wrong_seat":
        p["actor"] = 1
    elif problem == "source":
        p["perspective"] = "guessed"
    elif problem == "invented":
        p["entries"][1]["action"]["tile"] = "8m"
    elif problem == "bool":
        p["entries"][1]["action"]["tsumogiri"] = 0
    elif problem == "negative":
        p["entries"][0]["amount"] = -5
        p["entries"][1]["amount"] = 105
    elif problem == "sum":
        p["scale"] = 1
    elif problem == "incomplete":
        p["entries"].pop()
    elif problem == "unknown_options":
        r.analyses[0]["candidates"] = {"state": "missing"}
    elif problem == "no_objective":
        p.update(metric="action_value", unit="pt", horizon="hand")
    elif problem == "not_integer":
        p["scale"] = True
    else:
        p["metric"] = "Q-or-PT"
    report = omi.audit_learning(r)
    assert not report.valid
    assert report.issues[0].code == "prediction.conflict"
    with pytest.raises(omi.OMIError):
        next(omi.iter_decisions(r))


def test_signed_logits_are_not_normalized_and_annotating_future_win_does_not_change_actions():
    r = omi.read_record(VECTOR)
    p = prediction()
    p["metric"] = "logit"
    p["entries"][1]["amount"] = -125
    r.analyses.append(p)
    decision = next(omi.iter_decisions(r))
    assert decision["action"]["tsumogiri"] is False
    assert decision["predictions"][0]["entries"][1]["amount"] == -125
    decision["predictions"].clear()
    assert r.analyses[-1] == p


def prompted(r, objective):
    host = omi.RiichiSession(r.rules, 0, objective=objective)
    host.feed(r.events[:3])
    turn = host.request(list(reversed(r.analyses[0]["candidates"]["value"])))
    return host, turn


def estimates():
    return {
        "model_ref": {"id": "example.shared", "revision": "1"},
        "perspective": "actor",
        "metric": "selection_probability",
        "scale": 100,
        "amounts": [40, 60],
    }


def test_one_model_at_one_boundary_preserves_three_distinct_objectives(tmp_path):
    r = omi.read_record(VECTOR)
    before = omi.training_bundle(r)
    goals = [
        omi.Objective.builtin("1146"),
        omi.Objective.builtin("2246"),
        omi.Objective.builtin("1146", chip_pt=3),
    ]
    for index, goal in enumerate(goals):
        host, turn = prompted(r, goal)
        payload = estimates()
        payload["amounts"] = [40 + index, 60 - index]
        item = host.prediction(turn["request_id"], payload)
        assert item["type"] == "learning.prediction.experimental.v2"
        assert item["entries"][0] == {
            "action": turn["input"]["candidates"][0],
            "amount": 40 + index,
        }
        assert item["objective"] == goal.to_dict()
        payload["model_ref"]["id"] = "changed"
        assert item["model_ref"]["id"] == "example.shared"
        assert host.request(turn["input"]["candidates"]) == turn
        r.analyses.append(item)
    r.analyses.append(prediction())
    path = tmp_path / "triple.jsonl"
    r.write(path)
    restored = omi.read_record(path)
    assert omi.audit_learning(restored).valid
    pack = omi.training_bundle(restored)
    assert pack["streams"] == before["streams"] and pack["outcomes"] == before["outcomes"]
    assert pack["decisions"][0]["predictions"] == r.analyses[-4:]
    assert "request_id" not in json.dumps(r.analyses)
    r.analyses.append(deepcopy(r.analyses[-2]))
    assert not omi.audit_learning(r).valid


def test_estimation_does_not_commit_and_expires_with_the_ticket():
    r = omi.read_record(VECTOR)
    host, turn = prompted(r, omi.Objective.builtin("1146", chip_pt=3))
    data = dict(
        estimates(), metric="action_value", amounts=[-310, 27], unit="total_pt", horizon="game"
    )
    r.analyses.append(host.prediction(turn["request_id"], data))
    assert omi.audit_learning(r).valid
    assert host.evidence(turn["request_id"], resolution="unresolved", basis="simulation")[
        "response"
    ] == {"state": "missing"}
    host.feed(r.events[3:])
    with pytest.raises(omi.OMIError):
        host.prediction(turn["request_id"], data)
    host, turn = prompted(r, None)
    with pytest.raises(omi.OMIError):
        host.prediction(turn["request_id"], data)


@pytest.mark.parametrize(
    "changes",
    [
        {"amounts": [50]},
        {"amounts": [50, 51]},
        {"amounts": [True, 99]},
        {"scale": 100.0},
        {"amounts": [100, -1]},
        {"metric": "action_value"},
        {"horizon": "game"},
        {"objective": {}},
        {"actor": 3},
        {"entries": []},
        {"perspective": "unknown"},
        {"amounts": None},
    ],
)
def test_host_estimates_cannot_override_ticket_or_option_identity(changes):
    r = omi.read_record(VECTOR)
    host, turn = prompted(r, omi.Objective.builtin("1146"))
    with pytest.raises(omi.OMIError):
        host.prediction(turn["request_id"], {**estimates(), **changes})


def test_objective_validation_is_versioned_and_checks_the_number_of_seats():
    r = omi.read_record(VECTOR)
    p = prediction()
    p["objective"] = omi.Objective.builtin("1146").to_dict()
    r.analyses.append(p)
    assert not omi.audit_learning(r).valid
    p["type"] = "learning.prediction.experimental.v2"
    assert omi.audit_learning(r).valid
    p["objective"]["rank_pt"].pop()
    assert not omi.audit_learning(r).valid
    p.pop("objective")
    assert not omi.audit_learning(r).valid


def test_action_value_cannot_be_duplicated_by_switching_objective_representation():
    r = omi.read_record(VECTOR)
    goal = omi.Objective.builtin("1146", chip_pt=3)
    estimate = dict(prediction(), metric="action_value", unit="total_pt", horizon="game")
    legacy = dict(estimate, objective=goal.ref)
    r.analyses.append(legacy)
    assert omi.audit_learning(r).valid
    conditioned = dict(
        estimate, type="learning.prediction.experimental.v2", objective=goal.to_dict()
    )
    r.analyses.append(conditioned)
    assert not omi.audit_learning(r).valid
    conditioned["objective"] = omi.Objective.builtin("2246").to_dict()
    assert omi.audit_learning(r).valid
