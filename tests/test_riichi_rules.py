"""Original rule and response examples. No external records or player data."""

from copy import deepcopy
from pathlib import Path

import pytest

import omi
from omi.rules import load_inventory, operation_issues, public_rule_context
from omi.scoring import CONDITIONS


def robbery(*, multiple=False, reveal=False):
    """A player tries to upgrade a pon of 5p. The red fourth tile is claimed."""
    hands = [
        x.split()
        for x in [
            "1m 2m 3m 4m 5m 6m 7m 8m 9m 1s 2s 3s E",
            "5p 5p 1m 1s 2s 3s 4s 5s 6s 7s 8s 9s P",
            "1p 1p 1p 2p 3p 4p 6p 7p 2m 3m 4m N N",
            "1s 2s 3s 4s 5s 6s 7s 8s 9s 6p 7p W W",
        ]
    ]
    events = []

    def add(kind, **data):
        n = len(events)
        events.append(omi.Event(f"e{n}", n, kind, data))

    add("start_game")
    add(
        "start_hand",
        hand_id="h",
        dealer=0,
        round_wind="S",
        hand_number=1,
        scores=[25000] * 4,
        riichi_sticks=0,
        honba=0,
        hands=hands,
        dora_indicator="C",
    )
    add("draw", actor=0, tile="5p")
    add("discard", actor=0, tile="5p", tsumogiri=True)
    add("pon", actor=1, target=0, tile="5p", consumed=["5p", "5p"])
    add("discard", actor=1, tile="P", tsumogiri=False)
    for actor, tile in [(2, "S"), (3, "F"), (0, "E")]:
        add("draw", actor=actor, tile=tile)
        if actor == 2:
            add("riichi_declared", actor=2)
        add("discard", actor=actor, tile=tile, tsumogiri=True)
        if actor == 2:
            add("riichi_accepted", actor=2)
    add("draw", actor=1, tile="5pr")
    add("added_kan", actor=1, tile="5pr", consumed=["5p"] * 3)
    if reveal:
        add("dora", tile="7s")
    add("win", actor=2, target=1, deltas=[0, -8000, 9000, 0], ura_indicators=["W"])
    if multiple:
        add("win", actor=3, target=1, tile="5pr", deltas=[0, -4000, 0, 4000])
    add("end_hand")
    add("end_game")
    return omi.NativeRecord(
        "synthetic-kan",
        omi.riichi_rules(),
        [{"seat": x} for x in range(4)],
        events,
        {"kind": "synthetic"},
    )


def test_robbed_upgrade_reverts_to_pon_without_fabricating_discard_or_future_input():
    r = robbery(multiple=True)
    before = deepcopy(r.to_dict())
    frames = list(omi.replay(r))
    assert frames[-5].melds[1][0]["type"] == "added_kan"
    after = frames[-4]
    assert after.melds[1][0] == frames[4].melds[1][0]
    assert after.last_discard is None and after.last_draw is None
    assert after.claim_tile == {"type": "added_kan", "actor": 1, "tile": "5pr"}
    assert len(after.rivers[1]) == 1
    assert after.indicators == ["C"]
    assert "5pr" not in after.hands[1]
    assert omi.audit_shapes(r).valid
    a, b = list(omi.iter_decisions(r))[-2:]
    for row in (a, b):
        assert row["event_ref"] == r.events[-5].event_id
        assert row["observation"]["history"][-1]["type"] == "added_kan"
        assert row["observation"]["riichi_sticks"]["value"] == 1
        assert row["action"] == {"type": "win"}
    assert r.to_dict() == before
    assert next(omi.iter_outcomes(r))["point_deltas"]["value"] == [0, -12000, 8000, 4000]


def test_robbed_kan_scoring_preserves_ippatsu_and_has_no_new_indicator():
    r = robbery()
    result = omi.enrich_scores(r, derive_conditions=True, hand_value_only=True).analyses[-1]
    assert result["score"]["status"] == "success"
    inputs = result["input"]
    assert inputs["win_tile"] == "5pr" and inputs["tiles"].count("5pr") == 1
    flags = inputs["conditions"]
    assert flags["chankan"] and flags["riichi"] and flags["ippatsu"]
    assert not flags["rinshan"] and not flags["houtei"]
    assert inputs["dora_indicators"] == ["C"]
    assert result["provenance"]["conditions"]["robbed_ref"] == r.events[-4].event_id
    r.events[-3].data["tile"] = "5p"
    assert not omi.validate(r).valid


def test_reaction_to_upgrade_cannot_be_a_pon():
    r = robbery()
    h = r.events[-4]
    passed = {"type": "pass"}
    item = {
        "type": "learning.decision.experimental.v1",
        "basis": "simulation",
        "actor": 0,
        "event_ref": h.event_id,
        "candidates": {"state": "known", "value": [passed, {"type": "win"}]},
        "response": {"state": "known", "value": passed},
        "resolution": "passed",
    }
    r.analyses.append(item)
    assert omi.audit_learning(r).valid
    item["candidates"]["value"].append({"type": "pon", "consumed": ["5p"] * 2})
    assert not omi.audit_learning(r).valid


def test_old_rule_and_disabled_or_late_robbery_fail_closed():
    for profile in (
        omi.RuleProfile.builtin("riichi4-reference"),
        omi.riichi_rules(rob_added_kan=False),
    ):
        r = robbery()
        r.rules = profile
        assert "unsupported_transition" in {i.code for i in omi.validate(r).issues}
    assert not omi.validate(robbery(reveal=True)).valid
    r = robbery()
    r.events[-3].data["target"] = 3
    assert not omi.validate(r).valid


def test_recorded_robbed_north_requires_specific_three_seat_rules():
    r = omi.read_record(Path("fixtures/riichi3/nuki-source-settlement.json"))
    r.events = r.events[:4] + [omi.Event("w", 4, "win", {"actor": 1, "target": 0, "tile": "N"})]
    r.rules = omi.riichi_rules(players=3)
    assert not omi.validate(r).valid
    r.rules = omi.riichi_rules(players=3, rob_north=True)
    frame = list(omi.replay(r))[-1]
    assert not any(frame.nuki) and frame.claim_tile["tile"] == "N"
    assert list(omi.iter_decisions(r))[-1]["event_ref"] == "e3"
    assert omi.enrich_scores(r).analyses[-1]["score"]["status"] == "unsupported"


def test_record_only_and_no_red_inventory_are_explicit():
    for players in (3, 4):
        rules = omi.riichi_rules(players=players, red_fives=False, scoring=False)
        counts = load_inventory(rules.tile_inventory_ref)["symbol_counts"]
        assert sum(counts.values()) == (108 if players == 3 else 136)
        assert counts["5p"] == 4 and all(not key.endswith("r") for key in counts)
        assert not operation_issues(rules, "record") and operation_issues(rules, "hand_value")
    r = robbery()
    r.rules = omi.riichi_rules(red_fives=False)
    assert not omi.validate(r).valid
    for event in r.events:
        if event.data.get("tile") == "5pr":
            event.data["tile"] = "5p"
    assert omi.validate(r).valid
    assert omi.enrich_scores(r, derive_conditions=True).analyses[-1]["score"]["status"] == "success"


def test_rules_conditioning_is_closed_and_descriptions_do_not_leak():
    match = {
        "length": "south",
        "bankruptcy": "negative",
        "multi_ron": "all",
        "triple_ron": "abort",
        "dealer_repeat": "tenpai",
        "starting_points": 25000,
        "target_points": 30000,
    }
    a = omi.riichi_rules(match=match)
    b = omi.riichi_rules(match={**match, "multi_ron": "head_bump"}, hand={"kiriage": True})
    assert a.id != b.id and public_rule_context(a) != public_rule_context(b)
    assert public_rule_context(a)["modules"]["match"]["parameters"] == match
    assert a.modules["record"]["revision"] == "2"
    r = robbery(multiple=True)
    r.rules = b
    assert not omi.validate(r).valid
    d = a.to_dict()
    d.update(id="secret", provenance={"wall": "secret"})
    assert public_rule_context(omi.RuleProfile.from_dict(d)) == public_rule_context(a)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"players": True},
        {"players": 5},
        {"players": 3, "scoring": True},
        {"rob_north": True},
        {"red_fives": 1},
        {"kan_dora": "guess"},
        {"hand": {"kiriage": 1}},
        {"match": {"wall": "secret"}},
        {"match": {"length": "secret"}},
        {"match": {"target_points": True}},
        {"match": {"starting_points": -10}},
        {"players": 3, "match": {"triple_ron": "abort"}},
    ],
)
def test_invalid_rule_combinations_are_rejected(kwargs):
    with pytest.raises(omi.OMIError):
        omi.riichi_rules(**kwargs)


def test_deferred_marker_is_not_visible_to_the_player_choosing_the_discard():
    r = robbery()
    r.rules = omi.riichi_rules(kan_dora="delayed_open")
    r.events = r.events[:-3]
    r.events.extend(
        [
            omi.Event(f"d{i}", len(r.events) + i, t, d)
            for i, (t, d) in enumerate(
                [
                    ("draw", {"actor": 1, "tile": "F"}),
                    ("dora", {"tile": "6p"}),
                    ("discard", {"actor": 1, "tile": "F", "tsumogiri": True}),
                    ("draw", {"actor": 2, "tile": "7m"}),
                    ("discard", {"actor": 2, "tile": "7m", "tsumogiri": True}),
                ]
            )
        ]
    )
    event_id = r.events[-5].event_id
    actual = {"type": "discard", "tile": "F", "tsumogiri": True}
    session = omi.RiichiSession(r.rules, 1)
    session.feed(r.events[:-4])
    expected = session.request([actual])["input"]["observation"]
    rows = list(omi.iter_decisions(r))
    assert rows[-2]["event_ref"] == event_id
    assert rows[-2]["observation"] == expected
    assert len(rows[-1]["observation"]["indicators"]) == 2
    samples = omi.build_dataset([r]).samples
    assert samples[-2]["observation"] == expected and samples[-2]["event_ref"] == "d2"
    r.analyses = [
        {
            "type": "learning.decision.experimental.v1",
            "event_ref": event_id,
            "actor": 1,
            "basis": "simulation",
            "candidates": {"state": "known", "value": [actual]},
            "response": {"state": "known", "value": actual},
            "resolution": "applied",
        }
    ]
    assert omi.audit_learning(r).valid
    r.events[-4].data["tile"] = "9m"
    assert list(omi.iter_decisions(r))[-2]["observation"] == expected
    r.analyses.clear()
    r.rules = omi.riichi_rules(kan_dora="immediate")
    assert len(list(omi.iter_decisions(r))[-2]["observation"]["indicators"]) == 2


def test_dealer_display_override_ends_before_north_replacement():
    r = omi.read_record(Path("fixtures/riichi3/nuki-source-settlement.json"))
    r.rules = omi.riichi_rules(players=3, dealer_first_discard="always_hand")
    frames = list(omi.replay(r))
    assert frames[2].origin_masked(0)
    assert not frames[4].origin_masked(0)
    assert frames[5].rivers[0][-1]["tsumogiri"]


def test_copy_audit_uses_the_recorded_tile_when_display_flag_is_forced():
    r = omi.read_record(Path("conformance/riichi-draw.json"))
    r.analyses = []
    r.rules = omi.riichi_rules(dealer_first_discard="always_hand")
    r.events[3].data["tsumogiri"] = False
    assert omi.audit_copies(r).valid
    r.events[3].source["tile_ids"]["tile"] = "fake"
    assert not omi.audit_copies(r).valid


def test_match_module_cannot_make_untrusted_profiles_executable_or_rebind_configured_id():
    p = omi.riichi_rules(match={"length": "east"}).to_dict()
    p["modules"]["match"]["parameters"]["length"] = "south"
    assert operation_issues(omi.RuleProfile.from_dict(p), "record")
    p["id"] = "example.unknown"
    p["modules"]["match"]["revision"] = "2"
    assert operation_issues(omi.RuleProfile.from_dict(p), "record")
    assert operation_issues(omi.RuleProfile.from_dict(p), "hand_value")


def test_plain_inventory_allows_four_plain_fives_in_one_winning_hand():
    r = omi.read_record(Path("conformance/riichi-held.json"))
    r.rules = omi.riichi_rules(red_fives=False)
    request = omi.ScoreRequest(
        rules=r.rules,
        operations=["hand_value"],
        tiles="5m 5m 5m 5m 4m 6m 2p 3p 4p 7s 8s 9s E E".split(),
        win_tile="5m",
        win_method="tsumo",
        melds=[],
        player_wind="S",
        round_wind="E",
        dora_indicators=["C"],
        conditions={k: False for k in CONDITIONS},
    )
    result = omi.score(request)
    assert result.status == "success"
    request.rules = omi.riichi_rules()
    assert omi.score(request).status == "invalid_hand"


def test_multi_ron_seat_priority_is_independent_of_log_order_and_never_changes_source():
    r = robbery(multiple=True)
    r.rules = omi.riichi_rules(
        match={
            "multi_ron": "all",
            "riichi_sticks": "first_winner",
            "honba": "first_winner",
            "pao": "none",
        }
    )
    r.events[1].data["honba"] = 2
    r.events[1].data["riichi_sticks"] = 2
    r.events[-4].data, r.events[-3].data = r.events[-3].data, r.events[-4].data
    before = deepcopy(r.to_dict())
    entry = omi.ron_ledger(r)["hands"][0]
    assert [w["winner"] for w in entry["wins"]] == [2, 3]
    assert [w["deposits"] for w in entry["wins"]] == [3000, 0]
    assert [w["honba"] for w in entry["wins"]] == [600, 0]
    assert sum(entry["computed_deltas"]) == 3000 and entry["matches_source"] is False
    assert r.to_dict() == before
    r.rules = omi.riichi_rules(
        match={"multi_ron": "all", "riichi_sticks": "split", "honba": "each_winner", "pao": "none"}
    )
    entry = omi.ron_ledger(r)["hands"][0]
    assert [w["deposits"] for w in entry["wins"]] == [2000, 1000]
    assert [w["honba"] for w in entry["wins"]] == [600, 600]
    assert sum(entry["computed_deltas"]) == 3000


def test_ron_ledger_rejects_unknown_honba_allocation_or_liability():
    r = robbery(multiple=True)
    with pytest.raises(omi.OMIError):
        omi.ron_ledger(r)
    r.rules = omi.riichi_rules(match={"multi_ron": "all", "pao": "none"})
    with pytest.raises(omi.OMIError):
        omi.ron_ledger(r)
    r = omi.read_record(Path("conformance/riichi-held.json"))
    r.rules = omi.riichi_rules(match={"pao": "none"})
    result = omi.ron_ledger(r)
    assert result["hands"][0]["computed_deltas"] == [-1600, 1600, 0, 0]
    assert result["hands"][0]["matches_source"] is True
