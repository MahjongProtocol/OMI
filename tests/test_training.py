"""Seat streams, auxiliary targets, and private branch estimates are different products."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

import omi

ROOT = Path(__file__).parents[1]


def game():
    return omi.read_record(ROOT / "conformance/riichi-held.json")


def test_compact_training_data_reconstructs_every_visible_prefix():
    r = game()
    objective = omi.Objective.builtin("1146", chip_pt=3)
    pack = omi.training_bundle(r, objective=objective)
    assert pack["objective"] == objective.to_dict()
    assert pack["outcomes"] == list(omi.iter_outcomes(r))
    assert pack["decisions"] == list(omi.iter_decisions(r, include_observation=False))
    assert all("observation" not in d for d in pack["decisions"])
    assert len(pack["streams"]) == 4
    for seat, stream in enumerate(pack["streams"]):
        assert stream == list(omi.iter_visible_events(r, seat))
    for rich, d in zip(omi.iter_decisions(r), pack["decisions"], strict=True):
        prefix = pack["streams"][d["actor"]][: d["revision"]]
        assert [x["event"] for x in prefix[-128:]] == rich["observation"]["history"]
    assert pack["decisions"][0]["discard_origin"]["choice"] == "explicit"
    assert "source" not in json.dumps(pack["streams"])


def test_hidden_supervision_follows_the_same_boundary_but_cannot_enter_actor_stream():
    r = game()
    b = deepcopy(r)
    b.events[1].data["hands"][1][0] = "?"
    a_target = next(omi.iter_teacher_targets(r, 0))
    b_target = next(omi.iter_teacher_targets(b, 0))
    assert a_target["revision"] == 3
    assert a_target["opponents"][1]["concealed"]["state"] == "known"
    assert a_target["opponents"][1]["structural_waits"] == {"state": "known", "value": ["7m"]}
    assert a_target["opponents"][1]["tenpai"] == {"state": "known", "value": True}
    assert a_target["opponents"][0] == {"state": "not_applicable"}
    assert b_target["opponents"][1]["tenpai"] == {"state": "missing"}
    assert list(omi.iter_visible_events(r, 0)) == list(omi.iter_visible_events(b, 0))
    assert next(omi.iter_decisions(r))["observation"] == next(omi.iter_decisions(b))["observation"]
    assert "opponents" not in omi.training_bundle(r)
    assert "tile_ids" not in json.dumps(a_target)


def test_shape_features_for_discard_use_only_the_visible_table():
    r = game()
    row = list(omi.iter_decisions(r))[0]
    view = row["observation"]
    a = omi.hand_features(view, discard="7m")
    assert a["regular"] == 0 and a["minimum"] == 0
    assert a["improving"] == {"E": 3}
    assert a["unseen_count"] == 3
    b = deepcopy(r)
    b.events[1].data["hands"][1][0] = "E"
    view2 = next(omi.iter_decisions(b))["observation"]
    assert omi.hand_features(view2, discard="7m") == a
    assert omi.hand_features(list(omi.iter_decisions(r))[-1]["observation"])["seven_pairs"] == 0
    with pytest.raises(omi.OMIError):
        omi.hand_features(view, discard="5m")
    with pytest.raises(omi.OMIError):
        omi.hand_features(view)


def paired(r):
    return {
        "type": "learning.branches.experimental.v1",
        "id": "simulation-pair-1",
        "event_ref": "e2",
        "actor": 0,
        "world": "private-world-ref",
        "randomness": "private-rng-group",
        "basis": "sampled",
        "engine_ref": {"id": "example.engine", "revision": "4"},
        "policy_ref": {"id": "example.policy", "revision": "2"},
        "objective": omi.Objective.builtin("2246").to_dict(),
        "horizon": "game",
        "scale": 100,
        "entries": [
            {"action": act, "amount": v}
            for act, v in zip(r.analyses[0]["candidates"]["value"], [-155, 74], strict=True)
        ],
    }


def forecast():
    return {
        "type": "learning.forecast.experimental.v1",
        "event_ref": "e2",
        "actor": 0,
        "target": 1,
        "model_ref": {"id": "example.belief", "revision": "3"},
        "perspective": "actor",
        "metric": "tenpai",
        "scale": 100,
        "distribution": [{"value": 0, "amount": 25}, {"value": 1, "amount": 75}],
    }


def test_predictions_and_counterfactuals_are_not_outcomes_or_visible_inputs():
    r = game()
    before = omi.training_bundle(r)
    r.analyses.extend([forecast(), paired(r)])
    assert omi.audit_learning(r).valid
    packed = omi.training_bundle(r)
    assert packed["outcomes"] == before["outcomes"]
    assert packed["streams"] == before["streams"]
    assert "private" not in json.dumps(packed["streams"])
    d = packed["decisions"][0]
    assert d["forecasts"][0]["target"] == 1
    assert d["branches"][0]["entries"][1]["amount"] == 74
    assert d["action"]["tsumogiri"] is False
    assert "private-world" not in json.dumps(omi.build_dataset([r]).to_dict())


@pytest.mark.parametrize(
    "change",
    [
        lambda f, b: f.update(target=4),
        lambda f, b: f.update(actor=True),
        lambda f, b: f.update(metric="win_tile"),
        lambda f, b: f.update(scale=99),
        lambda f, b: f["distribution"][1].update(value=0),
        lambda f, b: f.update(event_ref="e6"),
        lambda f, b: b.update(world=""),
        lambda f, b: b.update(actor=3),
        lambda f, b: b["entries"].pop(),
        lambda f, b: b["objective"].update(private="leak"),
        lambda f, b: b["entries"][0]["action"].update(tsumogiri=0),
        lambda f, b: b.update(horizon="unknown"),
    ],
)
def test_invalid_estimates_stop_before_first_sample(change):
    r = game()
    a, b = forecast(), paired(r)
    change(a, b)
    r.analyses.extend([a, b])
    assert not omi.audit_learning(r).valid
    with pytest.raises(omi.OMIError):
        next(omi.iter_decisions(r))


@pytest.mark.parametrize("tile,maximum", [("5mr", 1), ("5p", 3), ("9m", 4)])
def test_forecast_count_support_cannot_exceed_the_specific_inventory(tile, maximum):
    r = game()
    row = forecast()
    row.update(
        metric="concealed_count", tile=tile, distribution=[{"value": maximum + 1, "amount": 100}]
    )
    r.analyses.append(row)
    assert not omi.audit_learning(r).valid
    row["distribution"][0]["value"] = maximum
    assert omi.audit_learning(r).valid


def test_next_response_forecast_is_conditional_and_never_labels_a_pass():
    r = game()
    before = omi.training_bundle(r)
    row = dict(
        forecast(),
        metric="next_action",
        distribution=[{"value": "pass", "amount": 35}, {"value": "pon", "amount": 65}],
    )
    for key in ("1146", "2246"):
        r.analyses.append(dict(deepcopy(row), objective=omi.Objective.builtin(key).to_dict()))
    after = omi.training_bundle(r)
    assert after["streams"] == before["streams"]
    assert after["decisions"][0].pop("forecasts") == r.analyses[-2:]
    assert after == before
    r.analyses[-1]["objective"]["rank_pt"].pop()
    assert not omi.audit_learning(r).valid


@pytest.mark.parametrize(
    "metric,bin_value",
    [
        ("next_action", 0),
        ("next_action", "silence"),
        ("next_action", "timeout"),
        ("tenpai", "discard"),
        ("next_action", True),
        ("next_action", "pass"),
    ],
)
def test_forecasts_reject_unknown_or_repeated_action_classes(metric, bin_value):
    r = game()
    row = dict(
        forecast(),
        metric=metric,
        distribution=[
            {"value": "pass" if metric == "next_action" else 0, "amount": 35},
            {"value": bin_value, "amount": 65},
        ],
    )
    r.analyses.append(row)
    assert not omi.audit_learning(r).valid
