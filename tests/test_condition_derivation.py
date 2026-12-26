"""Opt-in four-seat conditions from original synthetic committed-event prefixes."""

from collections import Counter
from pathlib import Path

import pytest

from omi.io import read_record
from omi.migration import migrate_record
from omi.observation import iter_visible_events
from omi.rules import RuleProfile, load_inventory
from omi.scoring import CONDITIONS, enrich_scores
from omi.types import Event, OMIError

EXPLICIT = Path("fixtures/scoring/explicit-context-record.json")


def start(winner=0):
    record = migrate_record(read_record(EXPLICIT)).record
    record.events = record.events[:2]
    hands = record.events[1].data["hands"]
    hands[0], hands[winner] = hands[winner], hands[0]
    return record


def add(record, kind, **data):
    index = len(record.events)
    record.events.append(Event(f"e{index}", index, kind, data))


def draw_discard(record, actor, tile):
    add(record, "draw", actor=actor, tile=tile)
    add(record, "discard", actor=actor, tile=tile, tsumogiri=True)


def analysis(record):
    return enrich_scores(record, derive_conditions=True).analyses[-1]


def positives(item):
    values = item["input"]["conditions"]
    assert set(values) == set(CONDITIONS)
    return {key for key, value in values.items() if value}


def test_derivation_is_opt_in_and_retains_the_original_evidence():
    record = start()
    add(record, "draw", actor=0, tile="6m")
    add(record, "win", actor=0, target=0)
    before = record.to_dict()
    default = enrich_scores(record).analyses[-1]
    assert default["score"]["status"] == "insufficient_information"
    assert default["input"]["conditions"] is None
    assert "conditions" not in default["provenance"]
    enriched = enrich_scores(record, derive_conditions=True)
    assert record.to_dict() == before
    assert enriched.events[-1].data == record.events[-1].data
    assert list(iter_visible_events(record, 1)) == list(iter_visible_events(enriched, 1))
    item = enriched.analyses[-1]
    assert positives(item) == {"tenhou"}
    assert item["score"]["totals"]["yakuman"]["value"] == 1
    basis = item["provenance"]["conditions"]
    assert basis["kind"] == "derived"
    assert basis["method_ref"] == {"id": "omi.riichi4.win-conditions", "revision": "1"}
    assert basis["start_hand_ref"] == "start"
    assert basis["last_draw_ref"] == "e2" and basis["draw_count"] == 1


def test_no_overriding_even_incomplete_explicit_assertions():
    record = migrate_record(read_record(EXPLICIT)).record
    explicit = record.events[-1].data["scoring_conditions"]
    item = analysis(record)
    assert item["input"]["conditions"] == explicit
    assert item["provenance"]["conditions"] == {"kind": "explicit"}
    assert item["score"] == enrich_scores(record).analyses[-1]["score"]
    del explicit["rinshan"]
    item = analysis(record)
    assert item["input"]["conditions"] == explicit
    assert item["score"]["status"] == "insufficient_information"


def test_only_explicit_boolean_opt_in_and_no_legacy_fallback():
    from omi.scoring_native import enrich_native_scores

    with pytest.raises(OMIError, match="boolean"):
        enrich_scores(start(), derive_conditions="false")
    with pytest.raises(OMIError, match="boolean"):
        enrich_native_scores(start(), derive_conditions=1)
    with pytest.raises(OMIError) as error:
        analysis(read_record(EXPLICIT))
    assert error.value.code == "unsupported_operation"


def test_chiihou_depends_on_uninterrupted_first_draw():
    record = start(winner=2)
    draw_discard(record, 0, "3s")
    draw_discard(record, 1, "S")
    add(record, "draw", actor=2, tile="6m")
    add(record, "win", actor=2, target=2)
    assert positives(analysis(record)) == {"chiihou"}
    record.events = record.events[:4]
    add(record, "chi", actor=1, target=0, tile="3s", consumed=["1s", "2s"])
    add(record, "discard", actor=1, tile="S", tsumogiri=False)
    add(record, "draw", actor=2, tile="6m")
    add(record, "win", actor=2, target=2)
    item = analysis(record)
    assert positives(item) == set()
    assert item["score"]["status"] == "success"


def declare(record):
    add(record, "draw", actor=0, tile="F")
    add(record, "riichi_declared", actor=0)
    add(record, "discard", actor=0, tile="F", tsumogiri=True)
    add(record, "riichi_accepted", actor=0)


def test_double_riichi_and_ippatsu_on_next_own_tsumo_require_actual_ura():
    record = start()
    declare(record)
    for actor, tile in enumerate(("9m", "9p", "9s"), 1):
        draw_discard(record, actor, tile)
    add(record, "draw", actor=0, tile="6m")
    add(record, "win", actor=0, target=0)
    missing = analysis(record)
    assert positives(missing) == {"double_riichi", "ippatsu"}
    assert missing["score"]["issues"][0]["code"] == "missing_ura"
    assert missing["input"]["ura_indicators"] is None
    record.events[-1].data["ura_indicators"] = ["N"]
    item = analysis(record)
    assert item["score"]["status"] == "success"
    assert item["score"]["payments"]["kyoutaku_bonus"] == 1000
    assert item["provenance"]["conditions"]["riichi_accepted_ref"] == "e5"
    awards = {award["concept_id"].rsplit(".", 1)[-1] for award in item["score"]["awards"]}
    assert "ippatsu" in awards and "riichi" not in awards
    assert any("riichi" in name for name in awards)


@pytest.mark.parametrize("interruption", ["immediate", "pon", "next_discard"])
def test_ordinary_riichi_ippatsu_ends_on_calls_or_next_own_discard(interruption):
    record = start()
    for actor, tile in enumerate(("9m", "9p", "9s", "W")):
        draw_discard(record, actor, tile)
    declare(record)
    if interruption == "pon":
        add(record, "pon", actor=1, target=0, tile="F", consumed=["F", "F"])
        add(record, "discard", actor=1, tile="6m", tsumogiri=False)
    else:
        if interruption == "next_discard":
            for actor, tile in zip((1, 2, 3, 0), ("S", "E", "C", "2s"), strict=True):
                draw_discard(record, actor, tile)
        draw_discard(record, 1, "6m")
    add(record, "win", actor=0, target=1, ura_indicators=["N"])
    item = analysis(record)
    assert positives(item) == ({"riichi", "ippatsu"} if interruption == "immediate" else {"riichi"})
    assert item["score"]["status"] == "success"


def test_kan_breaks_ippatsu_but_preserves_established_double_riichi():
    record = start()
    declare(record)
    add(record, "draw", actor=1, tile="S")
    add(record, "closed_kan", actor=1, consumed=["S"] * 4)
    add(record, "dora", tile="9p")
    draw_discard(record, 1, "6m")
    add(record, "win", actor=0, target=1, ura_indicators=["N", "P"])
    item = analysis(record)
    assert item["score"]["status"] == "success"
    assert positives(item) == {"double_riichi"}


def test_next_hand_resets_reach_and_draw_history():
    record = start()
    declare(record)
    draw_discard(record, 1, "6m")
    add(record, "win", actor=0, target=1, ura_indicators=["N"])
    add(record, "end_hand")
    add(record, "start_hand", **(record.events[1].data | {"hand_id": "h2"}))
    add(record, "draw", actor=0, tile="6m")
    add(record, "win", actor=0, target=0)
    first, second = enrich_scores(record, derive_conditions=True).analyses
    assert positives(first) == {"double_riichi", "ippatsu"}
    assert positives(second) == {"tenhou"}
    assert second["provenance"]["conditions"]["draw_count"] == 1


def advance(record, count, reserve):
    counts = Counter(load_inventory(record.rules.tile_inventory_ref)["symbol_counts"])
    counts.subtract(reserve)
    for hand in record.events[1].data["hands"]:
        counts.subtract(hand)
    counts.subtract([record.events[1].data["dora_indicator"]])
    tiles = counts.elements()
    for index in range(count):
        draw_discard(record, index % 4, next(tiles))


@pytest.mark.parametrize("ron", [False, True])
def test_final_ordinary_draw_and_discard_use_full_history_not_latest_window(ron):
    actor = 2 if ron else 1
    record = start(winner=actor)
    advance(record, 69, ["6m"])
    add(record, "draw", actor=1, tile="6m")
    if ron:
        add(record, "discard", actor=1, tile="6m", tsumogiri=True)
    add(record, "win", actor=actor, target=1)
    item = analysis(record)
    assert positives(item) == ({"houtei"} if ron else {"haitei"})
    assert item["score"]["status"] == "success"
    assert item["provenance"]["conditions"]["draw_count"] == 70


@pytest.mark.parametrize("prior_draws", [0, 68])
def test_kan_replacement_is_neither_first_draw_yakuman_nor_haitei(prior_draws):
    record = start()
    record.events[1].data["hands"][0][8:11] = ["E", "E", "E"]
    advance(record, prior_draws, ["E", "6m", "9s"])
    add(record, "draw", actor=0, tile="E")
    add(record, "closed_kan", actor=0, consumed=["E"] * 4)
    add(record, "dora", tile="9s")
    add(record, "draw", actor=0, tile="6m")
    add(record, "win", actor=0, target=0)
    item = analysis(record)
    assert positives(item) == {"rinshan"}
    assert item["score"]["status"] == "success"
    assert item["provenance"]["conditions"]["kan_count"] == 1
    record.events = record.events[:-3]
    add(record, "draw", actor=0, tile="6m")
    add(record, "win", actor=0, target=0)
    item = analysis(record)
    assert item["score"]["status"] == "insufficient_information"
    assert item["input"]["conditions"] is None


@pytest.mark.parametrize("failure", ["pending_riichi", "wall_overrun"])
def test_missing_evidence_cannot_be_treated_as_all_false(failure):
    actor = 0 if failure == "pending_riichi" else 2
    record = start(winner=actor)
    if failure == "wall_overrun":
        advance(record, 70, ["6m"])
    add(record, "draw", actor=actor, tile="6m")
    if failure == "pending_riichi":
        add(record, "riichi_declared", actor=actor)
    add(record, "win", actor=actor, target=actor)
    item = analysis(record)
    assert item["input"]["conditions"] is None
    assert item["provenance"]["conditions"]["kind"] == "unavailable"
    assert item["score"]["status"] == "insufficient_information"


def test_no_derivation_for_sanma_unknown_modules_bad_suffix_or_multiple_winners():
    record = start(winner=1)
    draw_discard(record, 0, "6m")
    add(record, "win", actor=1, target=0)
    add(record, "win", actor=2, target=0)
    results = enrich_scores(record, derive_conditions=True).analyses
    assert all(item["score"]["issues"][0]["code"] == "multi_win_settlement" for item in results)
    assert all(item["input"]["conditions"] is None for item in results)
    record.events.pop()
    add(record, "draw", actor=1, tile="1s")
    assert analysis(record)["score"]["status"] == "unsupported"
    record.events.pop()
    rules = record.rules.to_dict()
    rules["id"] = "synthetic"
    del rules["modules"]["settlement"]
    record.rules = RuleProfile.from_dict(rules)
    assert analysis(record)["score"]["status"] == "unsupported"
    sanma = read_record(Path("fixtures/riichi3/nuki-source-settlement.json"))
    assert analysis(sanma)["score"]["status"] == "unsupported"


def test_multi_ron_hand_values_share_the_pre_win_context_without_allocating_the_pool():
    record = start()
    start_data = record.events[1].data
    start_data["riichi_sticks"] = 1
    hand = ["1m", "2m", "3m", "4m", "5m", "7m", "8m", "9m", "1s", "2s", "3s", "P", "P"]
    start_data["hands"] = [["?"] * 13, hand, list(hand), ["?"] * 13]
    draw_discard(record, 0, "6m")
    add(record, "win", actor=1, target=0, deltas=[-2600, 3600, 0, 0])
    add(record, "win", actor=2, target=0, deltas=[-2600, 0, 2600, 0])
    assert analysis(record)["score"]["issues"][0]["code"] == "multi_win_settlement"
    before = record.to_dict()
    enriched = enrich_scores(record, hand_value_only=True, derive_conditions=True)
    assert record.to_dict() == before
    first, second = enriched.analyses
    assert first["provenance"]["conditions"] == second["provenance"]["conditions"]
    assert first["input"]["player_wind"] == "S"
    assert second["input"]["player_wind"] == "W"
    for item in (first, second):
        assert positives(item) == set()
        assert item["input"]["operations"] == ["hand_value"]
        assert item["input"]["riichi_sticks"] == 1
        assert item["score"]["status"] == "success"
        assert item["score"]["payments"] is None
        assert item["score"]["totals"]["han"] == {"state": "known", "value": 2}
        assert set(item["score"]["module_refs"]) == {"hand_value"}
    start_data["hands"][1] = ["?"] * 13
    record.events = record.events[:-2]
    add(record, "win", actor=2, target=0)
    single = enrich_scores(record, hand_value_only=True, derive_conditions=True).analyses[-1]
    assert single["input"] == second["input"]
    assert single["score"] == second["score"]


def test_hand_value_only_may_omit_settlement_but_never_implies_derivation():
    record = migrate_record(read_record(EXPLICIT)).record
    profile = record.rules.to_dict()
    profile["id"] = "synthetic.hand"
    del profile["modules"]["settlement"]
    record.rules = RuleProfile.from_dict(profile)
    assert enrich_scores(record).analyses[-1]["score"]["status"] == "unsupported"
    item = enrich_scores(record, hand_value_only=True).analyses[-1]
    assert item["score"]["status"] == "success"
    assert item["score"]["payments"] is None
    del record.events[-1].data["scoring_conditions"]
    missing = enrich_scores(record, hand_value_only=True).analyses[-1]
    assert missing["score"]["status"] == "insufficient_information"
    del record.events[-1].data["ura_indicators"]
    derived = enrich_scores(record, hand_value_only=True, derive_conditions=True).analyses[-1]
    assert derived["score"]["status"] == "success"
    del profile["modules"]["hand_value"]
    record.rules = RuleProfile.from_dict(profile)
    unsupported = enrich_scores(record, hand_value_only=True).analyses[-1]
    assert unsupported["score"]["status"] == "unsupported"


def test_hand_value_only_requires_native_records_and_explicit_boolean():
    with pytest.raises(OMIError, match="boolean"):
        enrich_scores(start(), hand_value_only="false")
    with pytest.raises(OMIError) as error:
        enrich_scores(read_record(EXPLICIT), hand_value_only=True)
    assert error.value.code == "unsupported_operation"
    sanma = read_record(Path("fixtures/riichi3/nuki-source-settlement.json"))
    item = enrich_scores(sanma, hand_value_only=True, derive_conditions=True).analyses[-1]
    assert item["score"]["status"] == "unsupported"


def test_mismatched_provider_cannot_leak_payments_into_hand_value_only():
    from omi.scoring_native import NativeScoreResult

    class UnexpectedPayment:
        def score(self, request):
            return NativeScoreResult("success", {}, payments={"total": 1000})

    record = migrate_record(read_record(EXPLICIT)).record
    item = enrich_scores(record, hand_value_only=True, provider=UnexpectedPayment()).analyses[-1]
    assert item["score"]["status"] == "unsupported"
    assert item["score"]["payments"] is None


def test_explicit_tsumo_reveals_only_its_own_missing_draw_for_post_win_scoring():
    record = start()
    add(record, "draw", actor=0, tile="?")
    add(record, "win", actor=0, target=0, tile="6m")
    before = record.to_dict()
    result = enrich_scores(record, derive_conditions=True, hand_value_only=True).analyses[-1]
    assert result["score"]["status"] == "success"
    assert result["input"]["tiles"][-1] == "6m"
    assert record.to_dict() == before
    assert list(iter_visible_events(record, 0))[-2]["event"]["tile"] == {"state": "missing"}
    record.events[1].data["hands"][0][0] = "?"
    assert analysis(record)["score"]["status"] == "insufficient_information"
