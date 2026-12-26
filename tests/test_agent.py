"""Original agent-boundary cases with hidden-state and response-order variants."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

import omi


def game(kind="held"):
    return omi.read_record(Path(f"conformance/riichi-{kind}.json"))


def choices(r):
    return r.analyses[0]["candidates"]["value"]


def test_stable_agent_input_cannot_see_answer_or_session_ids():
    a = game()
    b = game("draw")
    b.events[1].data["hands"][2].reverse()
    b.events[2].source = {"wall": "secret"}
    b.record_id = "secret"
    prompts = []
    for i, r in enumerate((a, b)):
        client = omi.RiichiSession(r.rules, 0, objective=omi.Objective.builtin("1146", chip_pt=3))
        client.feed(r.events[:3])
        prompt = client.request(choices(r)[:: (1 - 2 * i)])
        assert prompt["request_id"] not in json.dumps(prompt["input"])
        assert "secret" not in json.dumps(prompt)
        assert prompt["input"]["observation"] == next(omi.iter_decisions(r))["observation"]
        assert prompt["input"]["new_events"] == list(omi.iter_visible_events(r, 0))[:3]
        assert prompt["input"]["objective"]["chip_pt"] == 3
        assert prompt["input"]["remaining_draws"] == 69
        assert prompt["input"]["candidates"] == choices(a)
        prompts.append(prompt)
    assert prompts[0]["input"] == prompts[1]["input"]
    assert prompts[0]["request_id"] != prompts[1]["request_id"]


def test_retries_staleness_duplicate_key_and_explicit_commit_are_distinct():
    r = game()
    c = omi.RiichiSession(r.rules, 0)
    c.feed(r.events[:3])
    p = c.request(choices(r))
    rid = p["request_id"]
    p["input"]["candidates"].clear()
    assert c.request(choices(r)[::-1])["request_id"] == rid
    assert len(c.request(choices(r))["input"]["candidates"]) == 2
    with pytest.raises(omi.OMIError):
        c.request(choices(r)[:1])
    for invalid in (-1, 2, False, 0.0, "0"):
        with pytest.raises(omi.OMIError):
            c.submit(rid, invalid)
    assert c.submit(rid, 0) == c.submit(rid, 0) == choices(r)[0]
    with pytest.raises(omi.OMIError):
        c.submit(rid, 1)
    with pytest.raises(omi.OMIError):
        c.submit("other", 0)
    r.analyses = [c.evidence(rid, resolution="applied", basis="simulation")]
    assert omi.audit_learning(r).valid
    c.feed(r.events[3:])
    with pytest.raises(omi.OMIError):
        c.submit(rid, 0)
    with pytest.raises(omi.OMIError):
        c.request(choices(r))


def test_partial_updates_do_not_advance_or_rewrite_pending_prompts():
    r = game()
    c = omi.RiichiSession(r.rules, 0)
    c.feed(r.events[:3])
    p = c.request(choices(r))
    for bad in (
        [r.events[1]],
        [r.events[3], omi.Event("duplicate", 4, "alien", {})],
        [r.events[3], omi.Event(r.events[1].event_id, 4, "draw_end", {})],
        [r.events[3], omi.Event("invalid", 4, "draw", {"actor": 3, "tile": "E"})],
    ):
        with pytest.raises(omi.OMIError):
            c.feed(bad)
        assert c.request(choices(r)) == p
    with pytest.raises(omi.OMIError):
        c.evidence(p["request_id"], basis="simulation", resolution="passed")
    evidence = c.evidence(p["request_id"], basis="simulation", resolution="timeout")
    assert evidence["response"] == {"state": "missing"}
    assert c.request(choices(r))["input"]["observation"]["revision"] == 3


def test_ambiguous_and_untrusted_action_fields_do_not_leak():
    r = game()
    c = omi.RiichiSession(r.rules, 0)
    c.feed(r.events[:3])
    for offered in (
        [],
        [{"type": "discard", "tile": "7m"}],
        [{"type": "pass"}],
        [dict(choices(r)[0], label="private")],
        choices(r) + [choices(r)[0]],
    ):
        with pytest.raises(omi.OMIError):
            c.request(offered)
    with pytest.raises(omi.OMIError):
        omi.RiichiSession(r.rules, True)
    with pytest.raises(omi.OMIError):
        omi.RiichiSession(r.rules, 0, objective={"private": "payload"})
    with pytest.raises(omi.OMIError):
        omi.RiichiSession(omi.riichi_rules(players=3), 1, objective=omi.Objective.builtin("1146"))


def test_mjai_delta_is_single_seat_and_never_manufactures_pass():
    r = game()
    r.analyses.clear()
    for e in r.events:
        e.source = None
    rows = omi.export_mjai(r, dialect="riichilab-log-v1", loss_policy="allow").events
    c = omi.RiichiSession(omi.riichi_rules(), 1)
    c.feed_mjai(rows[:4])
    prompt = c.request([{"type": "win"}, {"type": "pass"}])
    assert prompt["input"]["observation"]["hands"][0] == {"state": "hidden"}
    assert prompt["input"]["new_events"][2]["event"]["tile"] == {"state": "hidden"}
    assert c.submit(prompt["request_id"], 1) == {"type": "win"}
    assert (
        c.evidence(prompt["request_id"], resolution="applied", basis="source")["event_ref"]
        == "event-000003"
    )


def test_live_and_offline_discard_origin_supervision_are_distinct():
    r = game()
    row = next(omi.iter_decisions(r))
    assert row["discard_origin"] == {
        "recorded": {"state": "known", "value": "held"},
        "choice": "explicit",
    }
    r.analyses = []
    row = next(omi.iter_decisions(r))
    assert row["discard_origin"]["choice"] == "unverified"
    new = deepcopy(r)
    new.rules = omi.riichi_rules(dealer_first_discard="always_hand")
    assert next(omi.iter_decisions(new))["discard_origin"] == {
        "recorded": {"state": "missing"},
        "choice": "display_only",
    }


def test_final_resolution_cannot_be_replayed_as_a_different_decision():
    r = game()
    c = omi.RiichiSession(r.rules, 0)
    c.feed(r.events[:3])
    rid = c.request(choices(r))["request_id"]
    receipt = c.evidence(rid, resolution="timeout", basis="source")
    assert c.evidence(rid, resolution="timeout", basis="source") == receipt
    with pytest.raises(omi.OMIError):
        c.submit(rid, 0)
    with pytest.raises(omi.OMIError):
        c.evidence(rid, resolution="rejected", basis="source")
