"""Project-owned synthetic decisions, including simultaneous responses and timeouts."""

from copy import deepcopy
from pathlib import Path

import pytest

from omi import OMIError, RuleProfile, import_mjai, read_record
from omi.decisions import iter_decisions, iter_outcomes

ROOT = Path(__file__).parents[1] / "fixtures"


def game(file="mortal-normal"):
    return import_mjai(
        ROOT / "mjai" / f"{file}.jsonl",
        dialect="mortal-event-v1",
        rules=RuleProfile.builtin("riichi4-reference"),
    ).record


def known(value):
    return {"state": "known", "value": value}


PASS = {"type": "pass"}
WIN = {"type": "win"}
MISSING = {"state": "missing"}


def evidence(r, i, actor, resolution, options, response):
    return {
        "type": "learning.decision.experimental.v1",
        "event_ref": r.events[i].event_id,
        "actor": actor,
        "basis": "source",
        "resolution": resolution,
        "candidates": known(options),
        "response": known(response) if response else MISSING,
    }


def test_simultaneous_winners_share_the_discard_boundary_not_prior_settlements():
    r = game("mortal-calls-multi-ron")
    rows = list(iter_decisions(r))
    assert [row["action"]["type"] for row in rows] == [
        "discard",
        "chi",
        "discard",
        "pon",
        "discard",
        "win",
        "win",
    ]
    assert rows[1]["action"] == {"type": "chi", "consumed": ["1m", "3m"]}
    assert all(row["evidence"] == MISSING for row in rows)
    assert rows[0]["next_recorded"] == known(r.events[7].event_id)
    for row in rows[-2:]:
        assert row["event_ref"] == r.events[7].event_id
        assert row["observation"]["scores"] == known([25000] * 4)
        assert row["observation"]["history"][-1]["type"] == "discard"
        assert row["action"] == WIN
        assert row["next_recorded"] == {"state": "not_applicable"}
    assert rows[-1]["commit_ref"] == r.events[9].event_id


def test_timeout_discard_pass_and_preempted_claim_are_distinct_from_silence():
    r = game("mortal-calls-multi-ron")
    discard = {"type": "discard", "tile": "2m", "tsumogiri": True}
    pon = {"type": "pon", "consumed": ["5p", "5p"]}
    before = list(iter_decisions(r))[0]["observation"]
    r.analyses.extend(
        [
            evidence(r, 2, 0, "timeout", [discard], None),
            evidence(r, 3, 2, "passed", [WIN, PASS], PASS),
            evidence(r, 7, 3, "preempted", [pon, PASS], pon),
        ]
    )
    rows = list(iter_decisions(r))
    assert len(rows) == 9
    assert rows[0]["observation"] == before
    assert rows[0]["action"] == discard
    assert rows[0]["evidence"]["value"]["response"] == MISSING
    logged = [row for row in rows if row["evidence"]["state"] == "known"]
    assert [row["evidence"]["value"]["resolution"] for row in logged] == [
        "timeout",
        "passed",
        "preempted",
    ]
    assert all("action" not in row and "commit_ref" not in row for row in logged[1:])
    assert all("evidence" not in row["observation"] for row in rows)
    logged[1]["evidence"]["value"]["response"].clear()
    assert r.analyses[1]["response"] == known(PASS)


@pytest.mark.parametrize(
    "problem",
    [
        "seat",
        "duplicate",
        "anchor",
        "label",
        "resolution",
        "metadata",
        "false_pass",
        "hidden_response",
        "duplicate_option",
        "unavailable",
        "bad_tile",
        "wrong_turn",
    ],
)
def test_inconsistent_evidence_stops_before_first_emission(problem):
    r = game()
    item = evidence(r, 6, 3, "passed", [WIN, PASS], PASS)
    r.analyses.append(item)
    if problem == "seat":
        item["actor"] = True
    elif problem == "duplicate":
        r.analyses.append(deepcopy(item))
    elif problem == "anchor":
        item["event_ref"] = r.events[-1].event_id
    elif problem == "label":
        item["candidates"] = known([WIN])
    elif problem == "resolution":
        item["resolution"] = "applied"
    elif problem == "metadata":
        item["wall"] = []
    elif problem == "false_pass":
        item["resolution"] = "timeout"
    elif problem == "hidden_response":
        item["response"] = {"state": "hidden"}
    elif problem == "duplicate_option":
        item["candidates"] = known([PASS, PASS])
    elif problem == "unavailable":
        item.update(response=MISSING, resolution="unavailable")
    elif problem == "bad_tile":
        item["candidates"] = known([PASS, {"type": "pon", "consumed": ["?", "1s"]}])
    else:
        item["actor"] = 1
    with pytest.raises(OMIError, match="evidence"):
        next(iter_decisions(r))


def test_same_symbol_origin_is_part_of_candidate_identity_and_label():
    r = game()
    r.events[2].data["tile"] = r.events[3].data["tile"] = "E"
    held = {"type": "discard", "tile": "E", "tsumogiri": False}
    drawn = dict(held, tsumogiri=True)
    item = evidence(r, 2, 0, "applied", [held, drawn], drawn)
    r.analyses.append(item)
    assert next(iter_decisions(r))["action"] == drawn
    item["response"] = known(held)
    with pytest.raises(OMIError):
        next(iter_decisions(r))
    r.events[3].data["tsumogiri"] = False
    assert next(iter_decisions(r))["action"] == held


def test_sanma_extraction_links_to_own_next_recorded_choice_and_separate_outcomes():
    r = read_record(ROOT / "riichi3" / "nuki-source-settlement.json")
    rows = list(iter_decisions(r))
    assert rows[0]["action"] == {"type": "nuki"}
    assert rows[0]["next_recorded"] == known("e4")
    assert rows[0]["observation"]["revision"] == 3
    assert rows[1]["observation"]["nuki"][0][0]["tile"] == known("N")
    ends = list(iter_outcomes(r))
    assert [end["type"] for end in ends] == ["end_hand", "end_game"]
    assert ends[0]["point_deltas"] == known([0, -2000, 2000])
    assert ends[1]["table_scores"] == known([35000, 33000, 37000])
    assert ends[1]["riichi_sticks"] == known(0)
    assert "point_deltas" not in ends[1]
    r.events = r.events[:6]
    assert list(iter_decisions(r))[-1]["next_recorded"] == MISSING
    assert list(iter_outcomes(r)) == []


def test_missing_balances_are_not_reward_zero_and_riichi_deposit_is_in_delta():
    r = game()
    hand, end = iter_outcomes(r)
    assert hand["point_deltas"] == known([0, -1000, 0, 0])
    assert end["riichi_sticks"] == known(1)
    assert "final_scores" not in end
    r.events[10].data.clear()
    hand, end = iter_outcomes(r)
    assert hand["point_deltas"] == MISSING
    assert end["table_scores"] == MISSING
    assert end["riichi_sticks"] == MISSING


def test_offline_index_matches_visible_boundary_without_materializing_again():
    from omi import iter_visible_events

    r = game("mortal-calls-multi-ron")
    rich = list(iter_decisions(r))
    compact = list(iter_decisions(r, include_observation=False))
    events = list(iter_visible_events(r, 1))
    assert len(compact) == len(rich)
    for row, short in zip(rich, compact, strict=True):
        view = row.pop("observation")
        assert short == row
        assert short["revision"] == view["revision"]
        if row["actor"] == 1:
            assert events[short["revision"] - 1]["event"] == view["history"][-1]


def test_explicit_timeouts_do_not_become_demonstrations_even_for_recorded_discards():
    from omi import build_dataset

    r = game()
    r.analyses.append(
        evidence(r, 2, 0, "timeout", [{"type": "discard", "tile": "5mr", "tsumogiri": True}], None)
    )
    exported = build_dataset([r])
    assert not exported.samples
    assert exported.skipped[0]["reason"] == "automatic_discard"
    r.analyses[0]["resolution"] = "passed"
    assert build_dataset([r]).skipped == [
        {"record_ref": r.record_id, "reason": "decision.conflict"}
    ]


def test_result_components_are_explicit_scaled_and_distinct_from_table_balances():
    r = game()
    result = {
        "type": "learning.outcome.experimental.v1",
        "event_ref": r.events[-1].event_id,
        "basis": "source",
        "policy_ref": {"id": "synthetic.match", "revision": "1"},
        "measures": {
            "final_scores": known({"scale": 1, "amounts": [26000, 24000, 25000, 25000]}),
            "rank": known({"scale": 1, "amounts": [1, 4, 2, 3]}),
            "net_chips": known({"scale": 2, "amounts": [2, -1, -1, 0]}),
            "chip_pt": known({"scale": 2, "amounts": [6, -3, -3, 0]}),
            "total_pt": MISSING,
        },
    }
    r.analyses.append(result)
    hand, end = iter_outcomes(r)
    assert not hand["results"]
    assert end["table_scores"] == known([25000, 24000, 25000, 25000])
    assert end["results"][0] == result
    result["measures"]["rank"]["value"]["amounts"][0] = 2
    with pytest.raises(OMIError, match="outcome"):
        next(iter_outcomes(r))
    result["measures"].pop("rank")
    result["measures"]["net_chips"]["value"]["amounts"].pop()
    with pytest.raises(OMIError):
        next(iter_outcomes(r))
    result["measures"].pop("net_chips")
    result["measures"]["chip_pt"]["value"]["scale"] = 0
    with pytest.raises(OMIError):
        next(iter_outcomes(r))


@pytest.mark.parametrize(
    "candidate",
    [
        {"type": "discard", "tile": "E", "tsumogiri": True},
        {"type": "discard", "tile": "5mr", "tsumogiri": False},
        {"type": "discard", "tile": "5p", "tsumogiri": False},
        {"type": "closed_kan", "consumed": ["1m", "2m", "3m", "4m"]},
        {"type": "closed_kan", "consumed": ["1m"] * 4},
        {"type": "added_kan", "tile": "1m"},
        {"type": "abort_nine"},
    ],
)
def test_inconsistent_own_candidates_are_refused_even_when_commit_matches(candidate):
    r = game()
    draw = {"type": "discard", "tile": "5mr", "tsumogiri": True}
    r.analyses.append(evidence(r, 2, 0, "applied", [draw, candidate], draw))
    with pytest.raises(OMIError, match="evidence"):
        next(iter_decisions(r))


@pytest.mark.parametrize(
    "candidate",
    [
        {"type": "pon", "consumed": ["E", "E"]},
        {"type": "pon", "consumed": ["5m", "5mr"]},
        {"type": "chi", "consumed": ["1m", "2m"]},
        {"type": "chi", "consumed": ["4m", "6p"]},
    ],
)
def test_offered_meld_must_match_discard_and_declared_inventory(candidate):
    r = game()
    r.analyses.append(evidence(r, 3, 1, "passed", [PASS, candidate], PASS))
    with pytest.raises(OMIError, match="evidence"):
        next(iter_decisions(r))


def test_cannot_offer_drawn_tile_discard_after_call_or_nonacting_dora():
    r = game("mortal-calls-multi-ron")
    call = {"type": "discard", "tile": "E", "tsumogiri": False}
    r.analyses.append(evidence(r, 4, 1, "applied", [call, dict(call, tsumogiri=True)], call))
    with pytest.raises(OMIError, match="evidence"):
        next(iter_decisions(r))
    r = game()
    r.events = r.events[:4]
    from omi import Event

    r.events.append(Event("indicator", 4, "dora", {"tile": "7m"}))
    r.analyses.append(evidence(r, 4, 1, "unresolved", [WIN], WIN))
    with pytest.raises(OMIError, match="evidence"):
        next(iter_decisions(r))


def test_abort_requires_recorded_response_and_matching_boundary():
    from omi import Event

    r = game()
    r.events[1].data["hands"][0] = "1m 9m 1p 9p 1s 9s E S W N 3p 4p 5p".split()
    r.events = r.events[:3] + [Event("drawn", 3, "draw_end", {"reason": "kyushu_kyuhai"})]
    assert not list(iter_decisions(r))
    abort = {"type": "abort_nine"}
    r.analyses.append(evidence(r, 2, 0, "applied", [abort], abort))
    decision = next(iter_decisions(r))
    assert decision["action"] == abort and decision["commit_ref"] == "drawn"
    r.events.pop()
    with pytest.raises(OMIError):
        next(iter_decisions(r))


def test_unrepresentable_derived_delta_fails_without_rounding():
    from omi import Event

    r = game()
    r.events[1].data["scores"] = [-(2**53 - 1), 2**53 - 1, 0, 0]
    r.events = r.events[:2] + [
        Event("settled", 2, "draw_end", {"scores": [1, -1, 0, 0]}),
        Event("end", 3, "end_hand", {}),
    ]
    with pytest.raises(OMIError) as error:
        next(iter_outcomes(r))
    assert error.value.code == "unsafe_integer"


@pytest.mark.parametrize("problem", ["decision", "outcome", "unsupported", "dangling"])
def test_optional_learning_check_rejects_invalid_assertions_without_changing_replay(problem):
    from omi import audit_learning, validate

    r = game()
    if problem == "decision":
        r.analyses.append(evidence(r, 3, 1, "passed", [WIN], PASS))
    elif problem == "outcome":
        r.analyses.append(
            {"type": "learning.outcome.experimental.v1", "event_ref": r.events[-1].event_id}
        )
    elif problem == "dangling":
        r.analyses.append({"type": "learning.decision.experimental.v1", "event_ref": "unknown"})
    else:
        r.analyses.append({"type": "learning.decision.experimental.v99"})
    assert validate(r).valid == (problem != "dangling")
    assert not audit_learning(r).valid


def test_learning_audit_and_cli_are_explicit_and_actor_safe(tmp_path, capsys):
    from omi import audit_learning, iter_visible_events
    from omi.cli import main

    r = game()
    visible = list(iter_visible_events(r, 1))
    r.analyses.append(evidence(r, 3, 1, "passed", [PASS, WIN], PASS))
    r.analyses.append({"type": "example.unrelated", "note": "not actor input"})
    report = audit_learning(r)
    assert report.valid and report.checked_levels == ["schema", "references", "replay", "learning"]
    assert list(iter_visible_events(r, 1)) == visible
    path = tmp_path / "decisions.jsonl"
    r.write(path)
    assert main(["validate", str(path), "--learning"]) == 0
    import json

    assert json.loads(capsys.readouterr().out) == report.to_dict()
    r.analyses[0].update(actor=0)
    r.write(path)
    assert main(["validate", str(path), "--learning"]) == 1
    assert not json.loads(capsys.readouterr().out)["valid"]
