"""Behavioral proofs for isolated native candidate evaluation and fu evidence."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

pytest.importorskip("mahjong")

from mahjong.constants import EAST, SOUTH
from mahjong.hand_calculating.hand import HandCalculator
from mahjong.hand_calculating.hand_config import HandConfig
from mahjong.meld import Meld
from mahjong.tile import TilesConverter

from omi.providers.riichi_native import base_points, evaluate_native
from omi.types import OMIError


def parameters(**changes: object) -> dict:
    result = {
        "open_tanyao": True,
        "aka_dora": False,
        "double_yakuman": True,
        "kazoe_limit": "yakuman",
        "kiriage": False,
        "double_wind_pair_fu": 4,
        "open_no_fu_adjustment": 2,
        "seven_pairs_fu": 25,
        "pinfu_tsumo_fu": 20,
        "fu_rounding": 10,
        "yakuman_cap": 6,
        "selection": "highest_base_points",
    }
    result.update(changes)
    return result


def test_double_wind_policy_is_applied_before_candidate_payment() -> None:
    tiles = TilesConverter.string_to_136_array(man="222", pin="444", sou="123567", honors="11")
    win = next(tile for tile in tiles if tile // 4 == 24)
    results = [
        evaluate_native(
            tiles,
            win,
            [],
            HandConfig(is_riichi=True, player_wind=EAST, round_wind=EAST),
            parameters(double_wind_pair_fu=pair_fu),
        )
        for pair_fu in (2, 4)
    ]
    assert [(r.response.han, r.response.fu, r.response.cost["main"]) for r in results] == [
        (1, 40, 2000),
        (1, 50, 2400),
    ]
    for result, subtotal in zip(results, (40, 42), strict=True):
        assert result.fu_trace["trace_completeness"] == "complete"
        assert result.fu_trace["subtotal_before_rounding"] == subtotal
        assert result.selected is not None
        assert result.selected["interpretation"]["groups"]


def test_all_decompositions_including_seven_pairs_are_captured() -> None:
    tiles = TilesConverter.string_to_136_array(man="11223344556677")
    result = evaluate_native(tiles, tiles[-1], [], HandConfig(is_riichi=True), parameters())
    assert result.response.error is None
    assert len(result.candidates) >= 4
    assert {candidate["interpretation"]["kind"] for candidate in result.candidates} == {
        "seven_pairs",
        "four_groups_and_pair",
    }
    assert result.selected is not None
    assert result.selected["base_points"] == max(
        candidate["base_points"] for candidate in result.candidates if candidate["error"] is None
    )
    assert result.fu_trace["interpretation"] == result.selected["interpretation"]
    assert result.native_evidence["selected_candidate_index"] == result.selected["index"]


def test_all_winning_groups_are_captured_and_selected_subject_is_real() -> None:
    tiles = TilesConverter.string_to_136_array(man="12345666", pin="456", sou="678")
    win = next(tile for tile in tiles if tile // 4 == 5)
    result = evaluate_native(tiles, win, [], HandConfig(is_riichi=True), parameters())
    assert len(result.candidates) == 2
    assert {
        tuple(candidate["interpretation"]["winning_group"]["tiles_34"])
        for candidate in result.candidates
    } == {
        (3, 4, 5),
        (5, 5),
    }
    assert result.fu_trace["trace_completeness"] == "complete"
    assert result.selected is not None
    assert result.fu_trace["winning_group"] == result.selected["interpretation"]["winning_group"]
    assert result.response.han == result.selected["han"]
    assert result.response.fu == result.selected["fu"]


def test_equivalent_identical_winning_groups_are_reported_without_inventing_identity() -> None:
    tiles = TilesConverter.string_to_136_array(man="112233456", pin="789", sou="22")
    win = next(tile for tile in tiles if tile // 4 == 2)
    result = evaluate_native(tiles, win, [], HandConfig(is_riichi=True), parameters())
    winning = result.fu_trace["winning_group"]
    assert winning["attribution"] == "equivalent_groups"
    assert len(winning["equivalent_group_refs"]) == 2
    wait = next(c for c in result.fu_trace["components"] if c["reason_id"].endswith("edge_wait"))
    assert wait["subject_refs"] == winning["equivalent_group_refs"]
    assert result.fu_trace["trace_completeness"] == "complete"


@pytest.mark.parametrize("opened", [False, True])
@pytest.mark.parametrize("kan", [False, True])
@pytest.mark.parametrize("terminal", [False, True])
def test_triplet_and_kan_components_have_exact_captured_group_subjects(
    opened: bool, kan: bool, terminal: bool
) -> None:
    rank = "1" if terminal else "2"
    tiles = TilesConverter.string_to_136_array(
        man=rank * (4 if kan else 3), pin="123456", sou="789", honors="11"
    )
    melds = []
    if opened or kan:
        melds = [
            Meld(
                meld_type=Meld.KAN if kan else Meld.PON,
                tiles=tiles[: 4 if kan else 3],
                opened=opened,
            )
        ]
    win = next(tile for tile in tiles if tile // 4 == 26)
    result = evaluate_native(
        tiles,
        win,
        melds,
        HandConfig(
            is_riichi=not opened,
            is_houtei=opened,
            player_wind=EAST,
            round_wind=SOUTH,
        ),
        parameters(),
    )
    token = (
        ("open_" if opened else "concealed_")
        + ("terminal_honor_" if terminal else "simple_")
        + ("kan" if kan else "triplet")
    )
    trace = result.fu_trace
    component = next(c for c in trace["components"] if c["reason_id"].endswith(token))
    groups = {group["id"]: group for group in trace["interpretation"]["groups"]}
    assert len(component["subject_refs"]) == 1
    subject = groups[component["subject_refs"][0]]
    assert subject["tiles_34"] == [0 if terminal else 1] * (4 if kan else 3)
    assert subject["opened"] is opened
    assert trace["trace_completeness"] == "complete"


def test_ron_triplet_fu_is_open_for_fu_without_declaring_a_meld() -> None:
    tiles = TilesConverter.string_to_136_array(man="222", pin="123456", sou="789", honors="11")
    result = evaluate_native(
        tiles,
        tiles[0],
        [],
        HandConfig(is_riichi=True, player_wind=EAST, round_wind=SOUTH),
        parameters(),
    )
    component = next(
        c for c in result.fu_trace["components"] if c["reason_id"].endswith("open_simple_triplet")
    )
    subject = next(
        g
        for g in result.fu_trace["interpretation"]["groups"]
        if g["id"] == component["subject_refs"][0]
    )
    assert subject["opened"] is False
    assert subject["meld_ref"] is None
    assert result.fu_trace["interpretation"]["context"]["win_method"] == "ron"
    assert component["subject_refs"] == result.fu_trace["winning_group"]["equivalent_group_refs"]


@pytest.mark.parametrize("adjustment, subtotal", [(2, 22), (10, 30)])
def test_open_no_fu_adjustment_is_preserved_even_when_final_fu_agrees(
    adjustment: int, subtotal: int
) -> None:
    tiles = TilesConverter.string_to_136_array(man="123456", pin="123", sou="789", honors="22")
    chi = Meld(meld_type=Meld.CHI, tiles=tiles[:3], opened=True)
    win = next(tile for tile in tiles if tile // 4 == 5)
    result = evaluate_native(
        tiles, win, [chi], HandConfig(is_houtei=True), parameters(open_no_fu_adjustment=adjustment)
    )
    assert (result.response.han, result.response.fu) == (1, 30)
    assert result.fu_trace["subtotal_before_rounding"] == subtotal
    assert result.fu_trace["trace_completeness"] == "complete"
    component = next(
        c for c in result.fu_trace["components"] if c["reason_id"].endswith("open_no_fu_minimum")
    )
    assert component["amount"] == adjustment
    native = result.native_evidence["candidates"][0]
    assert {"reason": "hand_without_fu", "fu": 2} in native["fu_details_before_policy"]
    assert {"reason": "hand_without_fu", "fu": adjustment} in native["fu_details_after_policy"]


@pytest.mark.parametrize("seven_pairs", [True, False])
def test_fixed_fu_cases_are_identity_steps(seven_pairs: bool) -> None:
    if seven_pairs:
        tiles = TilesConverter.string_to_136_array(man="112244", pin="5566", sou="7788")
        win = tiles[-1]
        config = HandConfig(is_riichi=True)
        expected, case = 25, "seven_pairs"
    else:
        tiles = TilesConverter.string_to_136_array(man="123456", pin="123", sou="789", honors="22")
        win = next(tile for tile in tiles if tile // 4 == 5)
        config = HandConfig(is_tsumo=True, is_riichi=True, player_wind=EAST, round_wind=EAST)
        expected, case = 20, "pinfu_tsumo"
    result = evaluate_native(tiles, win, [], config, parameters())
    assert result.response.fu == expected
    if not seven_pairs:
        assert result.response.han == 3
    assert result.fu_trace["rounding"] == {
        "operation": "identity",
        "multiple": None,
        "input": expected,
        "output": expected,
    }
    assert result.fu_trace["components"][0]["reason_id"].endswith(case)
    assert result.fu_trace["trace_completeness"] == "complete"


def test_thirteen_orphans_fu_is_not_applicable_not_zero() -> None:
    tiles = TilesConverter.string_to_136_array(man="119", pin="19", sou="19", honors="1234567")
    result = evaluate_native(tiles, tiles[0], [], HandConfig(), parameters())
    assert result.response.error is None
    assert result.fu_trace["final_fu"] == {"state": "not_applicable"}
    assert result.fu_trace["rounding"] == {"operation": "not_applicable"}
    assert result.fu_trace["components"] == []
    assert result.fu_trace["interpretation"]["capture"] == "native_exception_path"
    assert result.fu_trace["used_for_payment"] is False
    assert result.fu_trace["complete_scope"] == "exception_applicability"


def test_base_points_obey_limits_and_kiriage_without_payment_rounding() -> None:
    assert base_points(3, 60, 0, parameters()) == 1920
    assert base_points(3, 60, 0, parameters(kiriage=True)) == 2000
    assert base_points(13, 40, 0, parameters()) == 8000
    assert base_points(13, 40, 0, parameters(kazoe_limit="sanbaiman")) == 6000
    assert base_points(104, 0, 8, parameters()) == 48000


def test_candidate_order_prefers_rule_value_over_han_and_uses_canonical_ties() -> None:
    from omi.providers.riichi_native import _candidate_selection_key

    # These are comparison-stage fixtures, not claims of hand recognition.
    higher_value = {"han": 3, "fu": 70, "base_points": 2000, "native_awards": []}
    higher_han = {"han": 4, "fu": 30, "base_points": 1920, "native_awards": []}
    assert min([higher_han, higher_value], key=_candidate_selection_key) is higher_value
    first = dict(
        higher_value,
        interpretation={
            "groups": [{"tiles_34": [0, 0]}, {"tiles_34": [1, 2, 3]}],
            "winning_group": {"tiles_34": [1, 2, 3]},
        },
    )
    second = dict(
        higher_value,
        interpretation={
            "groups": [{"tiles_34": [0, 1, 2]}, {"tiles_34": [3, 3]}],
            "winning_group": {"tiles_34": [0, 1, 2]},
        },
    )
    assert min([second, first], key=_candidate_selection_key) is first
    assert min([first, second], key=_candidate_selection_key) is first


def test_concurrent_calls_do_not_mutate_engine_globals_or_shared_config() -> None:
    import mahjong.hand_calculating.hand as engine

    tiles = TilesConverter.string_to_136_array(man="222", pin="444", sou="123567", honors="11")
    win = next(tile for tile in tiles if tile // 4 == 24)
    config = HandConfig(is_riichi=True, player_wind=EAST, round_wind=EAST)
    globals_before = dict(HandCalculator.estimate_hand_value.__globals__)
    config_before = (config.options.has_aka_dora, config.yaku.dora.han_closed)

    def calculation(pair_fu: int) -> tuple[int, int]:
        result = evaluate_native(tiles, win, [], config, parameters(double_wind_pair_fu=pair_fu))
        return result.response.fu, result.response.cost["main"]

    policies = [2, 4] * 16
    with ThreadPoolExecutor(max_workers=8) as pool:
        values = list(pool.map(calculation, policies))
    assert values == [(40, 2000) if pair_fu == 2 else (50, 2400) for pair_fu in policies]
    assert globals_before.keys() == HandCalculator.estimate_hand_value.__globals__.keys()
    assert all(
        HandCalculator.estimate_hand_value.__globals__[key] is value
        for key, value in globals_before.items()
    )
    assert (config.options.has_aka_dora, config.yaku.dora.han_closed) == config_before
    assert engine.FuCalculator is globals_before["FuCalculator"]
    stock = HandCalculator.estimate_hand_value(tiles, win, config=config)
    assert (stock.fu, stock.cost["main"]) == (50, 2400)


def test_missing_config_and_unknown_parameter_refuse_fallback() -> None:
    with pytest.raises(OMIError, match="explicit HandConfig"):
        evaluate_native([], 0, [], None, parameters())
    with pytest.raises(OMIError, match="Unsupported parameter"):
        evaluate_native([], 0, [], HandConfig(), parameters(double_wind_pair_fu=True))
    with pytest.raises(OMIError, match="must be explicit"):
        evaluate_native([], 0, [], HandConfig(), {})


def test_closed_ron_base_normalization_does_not_break_pinfu_recognition() -> None:
    tiles = TilesConverter.string_to_136_array(man="123456", pin="123", sou="789", honors="22")
    win = next(tile for tile in tiles if tile // 4 == 5)
    result = evaluate_native(tiles, win, [], HandConfig(is_riichi=True), parameters())
    assert (result.response.han, result.response.fu) == (2, 30)
    assert any(award["name"] == "Pinfu" for award in result.selected["native_awards"])
    assert result.native_evidence["candidates"][0]["fu_details_after_policy"] == [
        {"fu": 30, "reason": "base"}
    ]
    assert [
        (c["reason_id"].rsplit(".", 1)[-1], c["amount"]) for c in result.fu_trace["components"]
    ] == [
        ("base", 20),
        ("closed_ron", 10),
    ]


@pytest.mark.parametrize("case", ["closed_wait", "pair_wait", "self_draw"])
def test_other_wait_and_self_draw_reasons_have_resolvable_subjects(case: str) -> None:
    tiles = TilesConverter.string_to_136_array(man="222", pin="123456", sou="789", honors="11")
    win_kind = {"closed_wait": 13, "pair_wait": 27, "self_draw": 26}[case]
    win = next(tile for tile in tiles if tile // 4 == win_kind)
    result = evaluate_native(
        tiles,
        win,
        [],
        HandConfig(
            is_riichi=True, is_tsumo=case == "self_draw", player_wind=EAST, round_wind=SOUTH
        ),
        parameters(),
    )
    assert result.fu_trace["trace_completeness"] == "complete"
    component = next(c for c in result.fu_trace["components"] if c["reason_id"].endswith(case))
    context_id = result.fu_trace["interpretation"]["context"]["id"]
    if case == "self_draw":
        assert component["subject_refs"] == [context_id]
    else:
        assert (
            component["subject_refs"] == result.fu_trace["winning_group"]["equivalent_group_refs"]
        )
    assert component["context_refs"] == [context_id]


@pytest.mark.parametrize("case", ["seven_pairs", "pinfu_tsumo", "open_no_fu_minimum"])
def test_interpretation_subjects_match_catalog_definition_scope(case: str) -> None:
    from omi.catalog import fu_definition

    if case == "seven_pairs":
        tiles = TilesConverter.string_to_136_array(man="112244", pin="5566", sou="7788")
        melds, win, config = [], tiles[-1], HandConfig(is_riichi=True)
    else:
        tiles = TilesConverter.string_to_136_array(man="123456", pin="123", sou="789", honors="22")
        win = next(tile for tile in tiles if tile // 4 == 5)
        if case == "pinfu_tsumo":
            melds, config = [], HandConfig(is_tsumo=True, is_riichi=True)
        else:
            melds = [Meld(meld_type=Meld.CHI, tiles=tiles[:3], opened=True)]
            config = HandConfig(is_houtei=True)
    result = evaluate_native(tiles, win, melds, config, parameters())
    component = next(c for c in result.fu_trace["components"] if c["reason_id"].endswith(case))
    assert fu_definition(component["definition_ref"])["subject_scope"] == "interpretation"
    assert component["subject_refs"] == [result.fu_trace["interpretation_ref"]]


def test_unresolvable_or_mismatched_definition_prevents_complete_claim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import omi.catalog as catalog

    original = catalog.fu_definition

    def different_definition(reference: dict) -> dict:
        result = original(reference)
        result["subject_scope"] = "missing_scope"
        return result

    monkeypatch.setattr(catalog, "fu_definition", different_definition)
    tiles = TilesConverter.string_to_136_array(man="123456", pin="123", sou="789", honors="22")
    win = next(tile for tile in tiles if tile // 4 == 5)
    result = evaluate_native(tiles, win, [], HandConfig(is_riichi=True), parameters())
    assert result.response.error is None
    assert result.fu_trace["trace_completeness"] == "partial"
    assert result.fu_trace["final_fu"] == {"state": "known", "value": 30}


def test_dependency_version_and_abi_mismatch_are_explicit_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import omi.providers.riichi_native as adapter

    monkeypatch.setattr(adapter, "version", lambda _: "2.0.1")
    with pytest.raises(OMIError, match="requires mahjong 2.0.0"):
        evaluate_native([], 0, [], HandConfig(), parameters())
    monkeypatch.setattr(adapter, "version", lambda _: "2.0.0")

    def wrong_abi(tiles: list, win_tile: int) -> None:
        pass

    monkeypatch.setattr(HandCalculator, "estimate_hand_value", wrong_abi)
    with pytest.raises(OMIError, match="ABI differs"):
        evaluate_native([], 0, [], HandConfig(), parameters())


def test_backend_early_errors_are_returned_without_fabricated_candidates() -> None:
    result = evaluate_native([0], 1, [], HandConfig(), parameters())
    assert result.response.error == "winning_tile_not_in_hand"
    assert result.candidates == []
    assert result.selected is None
    assert result.fu_trace == {"trace_completeness": "missing"}


def test_shared_default_and_excluded_conditions_do_not_enter_adapter() -> None:
    import mahjong.hand_calculating.hand as engine

    with pytest.raises(OMIError, match="shared backend default"):
        evaluate_native([], 0, [], engine._DEFAULT_CONFIG, parameters())
    with pytest.raises(OMIError, match="excludes local conditions"):
        evaluate_native([], 0, [], HandConfig(is_nagashi_mangan=True), parameters())
