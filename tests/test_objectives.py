"""Synthetic examples for named, explicit PT and chip objectives."""

from copy import deepcopy
from fractions import Fraction
from pathlib import Path

import pytest

import omi


def values(measures, field):
    v = measures[field]["value"]
    return [Fraction(x, v["scale"]) for x in v["amounts"]]


def test_explicit_objectives_change_public_target_without_relabeling_a_game():
    scores = [40000, 30000, 20000, 10000]
    for preset, rank in [
        ("1146", [35, 15, -15, -35]),
        ("2246", [45, 5, -15, -35]),
        ("15-5", [15, 5, -5, -15]),
        ("10-5", [10, 5, -5, -10]),
    ]:
        plain = omi.Objective.builtin(preset)
        with_chips = omi.Objective.builtin(preset, chip_pt=3)
        assert plain.ref != with_chips.ref
        assert plain.to_dict()["rank_pt"] == rank
        assert omi.Objective.from_dict(with_chips.to_dict()) == with_chips
        a = plain.evaluate(scores)
        b = with_chips.evaluate(scores, net_chips_x2=[3, -1, -2, 0])
        assert values(a, "placement_pt") == rank
        assert values(a, "score_pt") == [15, 5, -5, -15]
        assert values(b, "net_chips") == [Fraction(3, 2), Fraction(-1, 2), -1, 0]
        assert values(b, "chip_pt") == [Fraction(9, 2), Fraction(-3, 2), -3, 0]
        assert values(b, "total_pt")[0] == rank[0] + 15 + Fraction(9, 2)
        assert sum(values(b, "total_pt")) == 0
        assert a["net_chips"] == {"state": "not_applicable"}
        assert with_chips.evaluate(scores)["total_pt"] == {"state": "missing"}
        assert values(with_chips.evaluate(scores, net_chips_x2=[0] * 4), "total_pt") == values(
            a, "total_pt"
        )


def test_ties_centipoint_truncation_and_seat_order_remain_distinct():
    shared = omi.Objective.builtin("1146").evaluate([30001, 30001, 30001, 9997])
    assert values(shared, "placement_pt") == [Fraction(35, 3)] * 3 + [-35]
    assert values(shared, "score_pt") == [5, 5, 5, -15]
    assert shared["rank"] == {"state": "missing"}
    direct = omi.Objective.builtin("15-5").evaluate([30001, 30001, 30001, 9997])
    assert values(direct, "rank") == [1, 2, 3, 4]
    assert values(direct, "score_pt")[0] == Fraction(5001, 1000)
    sanma = omi.Objective(rank_pt=(25, 0, -25), score_basis=35000, score_rate=0)
    assert values(sanma.evaluate([40000, 31000, 34000]), "total_pt") == [25, -25, 0]


@pytest.mark.parametrize(
    "bad",
    [
        {"rank_pt": [1, True, -1, 0]},
        {"rank_pt": [0, 1]},
        {"score_basis": True},
        {"chip_pt": -1},
        {"tie_policy": "guess"},
        {"score_rate": 0.7},
        {"player_id": "name"},
    ],
)
def test_bad_inputs_do_not_reach_the_public_objective(bad):
    data = omi.Objective.builtin("2246").to_dict()
    data.update(bad)
    with pytest.raises(omi.OMIError):
        omi.Objective.from_dict(data)


def test_terminal_label_is_bound_to_explicit_final_scores_and_its_policy():
    r = omi.read_record(Path("conformance/riichi-held.json"))
    before = deepcopy(r.to_dict())
    obj = omi.Objective.builtin("1146", chip_pt=3)
    mark = obj.outcome(r, final_scores=[23400, 26600, 25000, 25000], net_chips_x2=[0] * 4)
    assert mark["policy_ref"] == obj.ref and mark["event_ref"] == "e6"
    assert r.to_dict() == before
    r.analyses.append(mark)
    assert omi.audit_learning(r).valid
    assert list(omi.iter_outcomes(r))[-1]["results"][-1] == mark
    with pytest.raises(omi.OMIError):
        obj.evaluate([True, 0, 0, 0])
    with pytest.raises(omi.OMIError):
        obj.evaluate([25000] * 4, net_chips_x2=[1, 0, 0, 0])
    r.events.pop()
    with pytest.raises(omi.OMIError):
        obj.outcome(r, final_scores=[23400, 26600, 25000, 25000])


def test_closed_bonus_ledger_counts_hits_not_indicators_and_handles_liability():
    facts = dict(
        winner=0,
        target=1,
        responsible=None,
        closed=True,
        red=2,
        ura_hits=1,
        ippatsu=True,
        true_yakuman=False,
    )
    assert omi.chip_payment(**facts)["net_chips_x2"] == [8, -8, 0, 0]
    assert omi.chip_payment(**{**facts, "target": 0})["net_chips_x2"] == [24, -8, -8, -8]
    special = {**facts, "true_yakuman": True, "red": 1, "responsible": 2}
    assert omi.chip_payment(**special)["net_chips_x2"] == [26, -13, -13, 0]
    assert omi.chip_payment(**{**special, "target": 0})["net_chips_x2"] == [48, 0, -48, 0]
    assert omi.chip_payment(**{**special, "responsible": 1})["net_chips_x2"] == [26, -26, 0, 0]
    assert (
        omi.chip_payment(**{**facts, "closed": False, "ippatsu": False, "ura_hits": 0})[
            "net_chips_x2"
        ]
        == [0] * 4
    )
    for invalid in (
        {"responsible": 0},
        {"true_yakuman": 1},
        {"red": 4},
        {"closed": None},
        {"ura_hits": None},
    ):
        with pytest.raises(omi.OMIError):
            omi.chip_payment(**{**facts, **invalid})


def test_ledger_never_guesses_a_missing_liability_map_or_ura():
    r = omi.read_record(Path("conformance/riichi-held.json"))
    with pytest.raises(omi.OMIError):
        omi.chip_ledger(r, responsibility={})
    ledger = omi.chip_ledger(r, responsibility={"e4": None})
    assert ledger["net_chips_x2"] == [0] * 4 and ledger["wins"][0]["event_ref"] == "e4"
    r.events[1].data["hands"][1][0] = "?"
    with pytest.raises(omi.OMIError):
        omi.chip_ledger(r, responsibility={"e4": None})
