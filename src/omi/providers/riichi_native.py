"""Isolated mahjong 2.0.0 candidate evaluation with explicit fu policies.

This adapter reuses installed trusted bytecode. Its function globals are private
to one evaluation; neither engine modules nor the caller's configuration change.
"""

from __future__ import annotations

import copy
import inspect
from collections import Counter
from dataclasses import dataclass
from importlib.metadata import version
from types import FunctionType
from typing import Any

from omi.types import OMIError

PROVIDER_ID = "mahjong-python"
PROVIDER_VERSION = "2.0.0"
ADAPTER_REVISION = "1"
_MODULE_REF = {"id": "omi.riichi.hand-value", "revision": "1"}
_FU_REASONS = {
    "penchan": "edge_wait",
    "kanchan": "closed_wait",
    "valued_pair": "valued_pair",
    "double_valued_pair": "double_wind_pair",
    "pair_wait": "pair_wait",
    "tsumo": "self_draw",
    "hand_without_fu": "open_no_fu_minimum",
    "closed_pon": "concealed_simple_triplet",
    "open_pon": "open_simple_triplet",
    "closed_terminal_pon": "concealed_terminal_honor_triplet",
    "open_terminal_pon": "open_terminal_honor_triplet",
    "closed_kan": "concealed_simple_kan",
    "open_kan": "open_simple_kan",
    "closed_terminal_kan": "concealed_terminal_honor_kan",
    "open_terminal_kan": "open_terminal_honor_kan",
}
_SET_REASONS = {reason for reason in _FU_REASONS if reason.endswith(("pon", "kan"))}
_PARAMETER_CHOICES = {
    "open_tanyao": (True, False),
    "aka_dora": (True, False),
    "double_yakuman": (True, False),
    "kazoe_limit": ("yakuman", "sanbaiman"),
    "kiriage": (True, False),
    "double_wind_pair_fu": (2, 4),
    "open_no_fu_adjustment": (2, 10),
    "seven_pairs_fu": (25,),
    "pinfu_tsumo_fu": (20,),
    "fu_rounding": (10,),
    "yakuman_cap": (6,),
    "selection": ("highest_base_points",),
}


@dataclass
class Evaluation:
    response: Any
    candidates: list[dict[str, Any]]
    selected: dict[str, Any] | None
    fu_trace: dict[str, Any]
    native_evidence: dict[str, Any]


def base_points(han: int, fu: int, yakuman: int, parameters: dict[str, Any]) -> int:
    """The module's unrounded hand value, independent of payment allocation."""
    if yakuman:
        return 8000 * min(yakuman, parameters["yakuman_cap"])
    if han >= 13:
        return 8000 if parameters["kazoe_limit"] == "yakuman" else 6000
    if han >= 11:
        return 6000
    if han >= 8:
        return 4000
    if han >= 6:
        return 3000
    if han >= 5 or parameters["kiriage"] and (han, fu) in ((4, 30), (3, 60)):
        return 2000
    return min(fu * (2 ** (han + 2)), 2000)


def _validate_parameters(parameters: dict[str, Any]) -> None:
    if not isinstance(parameters, dict) or set(parameters) != set(_PARAMETER_CHOICES):
        raise OMIError("unsupported_provider_parameters", "Hand module parameters must be explicit")
    for name, choices in _PARAMETER_CHOICES.items():
        value = parameters[name]
        if not any(type(value) is type(choice) and value == choice for choice in choices):
            raise OMIError("unsupported_provider_parameters", f"Unsupported parameter: {name}")


def _guard_backend(function: Any, fu_class: Any, calculated_class: Any) -> None:
    fu_method = fu_class.calculate_fu
    expected = (
        "tiles",
        "win_tile",
        "melds",
        "dora_indicators",
        "config",
        "scores_calculator_factory",
        "ura_dora_indicators",
    )
    if version("mahjong") != PROVIDER_VERSION:
        raise OMIError("unsupported_provider_version", "Native adapter requires mahjong 2.0.0")
    valid = (
        isinstance(function, FunctionType)
        and function.__module__ == "mahjong.hand_calculating.hand"
        and function.__qualname__ == "HandCalculator.estimate_hand_value"
        and tuple(inspect.signature(function).parameters) == expected
        and function.__closure__ is None
        and function.__defaults__
        == (None, None, None, function.__globals__.get("ScoresCalculator"), None)
        and function.__globals__.get("FuCalculator") is fu_class
        and function.__globals__.get("_CalculatedHand") is calculated_class
        and {"FuCalculator", "_CalculatedHand", "HandDivider", "HandResponse"}
        <= set(function.__code__.co_names)
        and tuple(inspect.signature(fu_method).parameters)
        == ("hand", "win_tile", "win_group", "config", "valued_tiles", "melds")
        and fu_method.__module__ == "mahjong.hand_calculating.fu"
        and fu_method.__qualname__ == "FuCalculator.calculate_fu"
        and fu_method.__defaults__ == (None, None)
        and set(calculated_class.__annotations__)
        == {"cost", "error", "hand_yaku", "han", "fu", "fu_details"}
    )
    if not valid:
        raise OMIError(
            "unsupported_provider_abi", "Installed provider ABI differs from the binding"
        )


def _native_awards(yaku: list[Any], opened: bool) -> list[dict[str, Any]]:
    return [
        {
            "native_id": item.yaku_id,
            "name": item.name,
            "han": item.han_open if opened and item.han_open else item.han_closed,
            "is_yakuman": item.is_yakuman,
        }
        for item in yaku
    ]


def _award_key(candidate: dict[str, Any]) -> tuple[Any, ...]:
    from omi.catalog import resolve_native_award

    keys = []
    for award in candidate["native_awards"]:
        binding = resolve_native_award(PROVIDER_ID, PROVIDER_VERSION, award["native_id"])
        identity = binding["concept_id"] if binding else f"{PROVIDER_ID}:{award['native_id']}"
        keys.append((identity, award["han"], award["is_yakuman"]))
    return tuple(sorted(keys))


def _candidate_selection_key(candidate: dict[str, Any]) -> tuple[Any, ...]:
    interpretation = candidate.get("interpretation", {})
    groups = tuple(sorted(tuple(group["tiles_34"]) for group in interpretation.get("groups", [])))
    winning = tuple(interpretation.get("winning_group", {}).get("tiles_34", []))
    return (-candidate["base_points"], groups, winning, _award_key(candidate))


def _interpretation(
    capture: dict[str, Any], index: int, melds: list[Any], config: Any
) -> dict[str, Any]:
    prefix = f"candidate/{index}/interpretation"
    groups = []
    consumed: set[int] = set()
    for position, tiles in enumerate(capture["hand"]):
        group: dict[str, Any] = {
            "id": f"{prefix}/group/{position}",
            "tiles_34": list(tiles),
            "kind": "pair"
            if len(tiles) == 2
            else "kan"
            if len(tiles) == 4
            else "triplet"
            if tiles[0] == tiles[1]
            else "sequence",
            "opened": False,
            "meld_ref": None,
        }
        for meld_index, meld in enumerate(melds):
            if meld_index not in consumed and tuple(meld.tiles_34) == tiles:
                consumed.add(meld_index)
                group["opened"] = bool(meld.opened)
                group["meld_ref"] = f"input/meld/{meld_index}"
                break
        group["opened_for_fu"] = group["opened"] or (
            group["kind"] in ("triplet", "kan")
            and not config.is_tsumo
            and tiles == capture["win_group"]
        )
        groups.append(group)
    equivalent = [
        group["id"]
        for group in groups
        if tuple(group["tiles_34"]) == capture["win_group"] and not group["opened"]
    ]
    return {
        "id": prefix,
        "kind": "seven_pairs" if len(groups) == 7 else "four_groups_and_pair",
        "capture": "native_fu_call",
        "groups": groups,
        "winning_group": {
            "tiles_34": list(capture["win_group"]),
            "representative_group_ref": f"{prefix}/group/{capture['winning_group_position']}",
            "equivalent_group_refs": equivalent,
            "attribution": "unique" if len(equivalent) == 1 else "equivalent_groups",
        },
        "context": {
            "id": f"candidate/{index}/context",
            "win_method": "tsumo" if config.is_tsumo else "ron",
            "winning_tile_136": capture["win_tile"],
            "player_wind_34": config.player_wind,
            "round_wind_34": config.round_wind,
            "valued_tiles_34": list(capture["valued_tiles"]),
            "opened": any(group["opened"] for group in groups),
        },
    }


def _component(token: str, amount: int, subjects: list[str], context_ref: str) -> dict[str, Any]:
    return {
        "reason_id": f"omi.riichi.fu_reason.{token}",
        "definition_ref": {"id": f"omi.riichi.fu_definition.{token}", "revision": "1"},
        "amount": amount,
        "unit": "omi.unit.riichi.fu",
        "subject_refs": subjects,
        "context_refs": [context_ref],
    }


def _trace(candidate: dict[str, Any], parameters: dict[str, Any]) -> dict[str, Any]:
    interpretation = candidate.get("interpretation")
    trace: dict[str, Any] = {
        "algorithm_ref": {"id": "omi.riichi.fu.additive", "revision": "1"},
        "module_ref": dict(_MODULE_REF),
        "unit": "omi.unit.riichi.fu",
        "unit_catalog_ref": {"id": "omi.riichi.units", "revision": "1"},
        "parameters": copy.deepcopy(parameters),
        "components": [],
        "special_cases": [],
        "used_for_payment": not bool(candidate["yakuman_multiplier"]),
    }
    if interpretation is None:
        if candidate.get("exception") == "thirteen_orphans":
            trace.update(
                trace_completeness="complete",
                complete_scope="exception_applicability",
                interpretation={
                    "id": f"candidate/{candidate['index']}/interpretation",
                    "kind": "thirteen_orphans",
                    "capture": "native_exception_path",
                    "tiles_136": candidate["exception_tiles_136"],
                    "winning_tile_136": candidate["exception_win_tile_136"],
                },
                applicability="not_applicable",
                subtotal_before_rounding=None,
                rounding={"operation": "not_applicable"},
                final_fu={"state": "not_applicable"},
                special_cases=[{"case": "thirteen_orphans", "operation": "not_applicable"}],
            )
        else:
            trace.update(trace_completeness="missing", final_fu={"state": "missing"})
        return trace
    trace["interpretation"] = copy.deepcopy(interpretation)
    trace["interpretation_ref"] = interpretation["id"]
    trace["winning_group"] = copy.deepcopy(interpretation["winning_group"])
    context = interpretation["context"]
    context_ref = context["id"]
    groups = interpretation["groups"]
    sets = [group for group in groups if group["kind"] in ("triplet", "kan")]
    pair = [group["id"] for group in groups if group["kind"] == "pair"]
    winning = interpretation["winning_group"]["equivalent_group_refs"]
    details = candidate["fu_details"]
    components = []
    complete = bool(winning)
    fixed_case = None
    set_index = 0
    for detail in details:
        reason, amount = detail["reason"], detail["fu"]
        if reason == "base":
            if interpretation["kind"] == "seven_pairs":
                fixed_case = "seven_pairs"
                components.append(
                    _component("seven_pairs", amount, [interpretation["id"]], context_ref)
                )
            elif context["win_method"] == "tsumo" and len(details) == 1:
                fixed_case = "pinfu_tsumo"
                components.append(
                    _component("pinfu_tsumo", amount, [interpretation["id"]], context_ref)
                )
            elif amount == 30 and not context["opened"] and context["win_method"] == "ron":
                components.extend(
                    [
                        _component("base", 20, [context_ref], context_ref),
                        _component("closed_ron", 10, [context_ref], context_ref),
                    ]
                )
            else:
                complete &= amount == 20
                components.append(_component("base", amount, [context_ref], context_ref))
            continue
        token = _FU_REASONS.get(reason)
        if token is None:
            complete = False
            continue
        if reason in _SET_REASONS:
            subjects = [sets[set_index]["id"]] if set_index < len(sets) else []
            if subjects:
                subject = sets[set_index]
                tile = subject["tiles_34"][0]
                terminal = tile >= 27 or tile % 9 in (0, 8)
                expected_token = (
                    ("open_" if subject["opened_for_fu"] else "concealed_")
                    + ("terminal_honor_" if terminal else "simple_")
                    + ("kan" if subject["kind"] == "kan" else "triplet")
                )
                expected_amount = (
                    (8 if subject["kind"] == "kan" else 2)
                    * (2 if terminal else 1)
                    * (1 if subject["opened_for_fu"] else 2)
                )
                complete &= token == expected_token and amount == expected_amount
            set_index += 1
        elif reason in ("penchan", "kanchan", "pair_wait"):
            subjects = list(winning)
        elif reason in ("valued_pair", "double_valued_pair"):
            subjects = pair
        elif reason == "hand_without_fu":
            subjects = [interpretation["id"]]
        else:
            subjects = [context_ref]
        complete &= bool(subjects)
        components.append(_component(token, amount, subjects, context_ref))
        if reason == "hand_without_fu":
            trace["special_cases"].append(
                {"case": "open_no_fu_minimum", "operation": "add", "amount": amount}
            )
    subtotal = sum(component["amount"] for component in components)
    if fixed_case:
        trace["special_cases"].append(
            {"case": fixed_case, "operation": "fixed", "value": candidate["fu"]}
        )
    output = subtotal if fixed_case else (subtotal + 9) // 10 * 10
    complete &= output == candidate["fu"] and set_index == len(sets)
    from omi.catalog import fu_definition

    for component in components:
        try:
            definition = fu_definition(component["definition_ref"])
            allowed_subjects = {
                "context": {context_ref},
                "interpretation": {interpretation["id"]},
                "winning_group": set(winning),
                "pair_group": set(pair),
                "meld_group": {group["id"] for group in sets},
            }
            complete &= bool(component["subject_refs"]) and set(component["subject_refs"]) <= (
                allowed_subjects.get(definition["subject_scope"], set())
            )
            expected = definition["amount"]
            if isinstance(expected, dict):
                expected = parameters[expected["parameter"]]
            complete &= component["amount"] == expected
            complete &= component["reason_id"] == definition["reason_id"]
        except OMIError:
            complete = False
    trace.update(
        components=components,
        trace_completeness="complete" if complete else "partial",
        applicability="not_applicable" if candidate["yakuman_multiplier"] else "applicable",
        subtotal_before_rounding=subtotal,
        subtotal_definition="sum_of_policy_adjusted_canonical_components",
        rounding={
            "operation": "identity" if fixed_case else "ceil_to_multiple",
            "multiple": None if fixed_case else parameters["fu_rounding"],
            "input": subtotal,
            "output": output,
        },
        calculated_fu={"state": "known", "value": candidate["fu"]},
        final_fu={"state": "not_applicable"}
        if candidate["yakuman_multiplier"]
        else {"state": "known", "value": candidate["fu"]},
    )
    return trace


def evaluate_native(
    tiles: list[int],
    win_tile: int,
    melds: list[Any],
    config: Any,
    parameters: dict[str, Any],
    *,
    dora_indicators: list[int] | None = None,
    ura_dora_indicators: list[int] | None = None,
) -> Evaluation:
    """Evaluate every captured interpretation under the requested hand module."""
    from mahjong.hand_calculating.fu import FuCalculator
    from mahjong.hand_calculating.hand import HandCalculator, _CalculatedHand
    from mahjong.hand_calculating.hand_config import HandConfig, OptionalRules
    from mahjong.hand_calculating.hand_response import HandResponse

    _validate_parameters(parameters)
    parameters = copy.deepcopy(parameters)
    tiles = list(tiles)
    melds = copy.deepcopy(melds)
    if config is None or type(config) is not HandConfig:
        raise OMIError("missing_provider_config", "A fresh explicit HandConfig is required")
    original = HandCalculator.estimate_hand_value
    _guard_backend(original, FuCalculator, _CalculatedHand)
    if config is original.__globals__["_DEFAULT_CONFIG"]:
        raise OMIError(
            "missing_provider_config", "The shared backend default is not a fresh config"
        )
    if any(
        getattr(config, flag)
        for flag in ("is_nagashi_mangan", "is_renhou", "is_open_riichi", "paarenchan")
    ):
        raise OMIError(
            "unsupported_provider_condition", "This hand module excludes local conditions"
        )
    local_config = copy.deepcopy(config)
    local_config.yaku = type(config.yaku)()
    local_config.options = OptionalRules(
        has_open_tanyao=parameters["open_tanyao"],
        has_aka_dora=parameters["aka_dora"],
        has_double_yakuman=parameters["double_yakuman"],
        kazoe_limit=HandConfig.KAZOE_LIMITED
        if parameters["kazoe_limit"] == "yakuman"
        else HandConfig.KAZOE_SANBAIMAN,
        kiriage=parameters["kiriage"],
        fu_for_open_pinfu=True,
        fu_for_pinfu_tsumo=False,
        renhou_as_yakuman=False,
        has_daisharin=False,
        has_daisharin_other_suits=False,
        has_sashikomi_yakuman=False,
        limit_to_sextuple_yakuman=True,
        paarenchan_needs_yaku=True,
        has_daichisei=False,
    )
    captures: dict[int, dict[str, Any]] = {}
    candidates: list[dict[str, Any]] = []
    opened = any(meld.opened for meld in melds)

    class PolicyFuCalculator:
        @staticmethod
        def calculate_fu(
            hand: Any,
            winning_tile: int,
            win_group: Any,
            calculation_config: Any,
            valued_tiles: Any,
            calculation_melds: Any,
        ) -> tuple[list[dict[str, Any]], int]:
            native_details, native_fu = FuCalculator.calculate_fu(
                hand, winning_tile, win_group, calculation_config, valued_tiles, calculation_melds
            )
            adjusted: list[dict[str, Any]] = [dict(detail) for detail in native_details]
            for detail in adjusted:
                if detail["reason"] == "double_valued_pair":
                    detail["fu"] = parameters["double_wind_pair_fu"]
                elif detail["reason"] == "hand_without_fu":
                    detail["fu"] = parameters["open_no_fu_adjustment"]
            subtotal = sum(detail["fu"] for detail in adjusted)
            fu = parameters["seven_pairs_fu"] if len(hand) == 7 else (subtotal + 9) // 10 * 10
            captures[id(adjusted)] = {
                "hand": tuple(tuple(group) for group in hand),
                "win_group": tuple(win_group),
                "winning_group_position": next(
                    position for position, group in enumerate(hand) if group is win_group
                ),
                "win_tile": winning_tile,
                "valued_tiles": tuple(valued_tiles),
                "before_policy_details": copy.deepcopy(native_details),
                "before_policy_fu": native_fu,
                "details_identity": adjusted,
            }
            return adjusted, fu

    def collect_candidate(**values: Any) -> dict[str, Any]:
        candidate = dict(values)
        candidate["hand_yaku"] = copy.deepcopy(values["hand_yaku"])
        candidate["index"] = len(candidates)
        candidate["native_awards"] = _native_awards(candidate["hand_yaku"], opened)
        yakuman = sum(
            award["han"] // 13 for award in candidate["native_awards"] if award["is_yakuman"]
        )
        candidate["yakuman_multiplier"] = min(yakuman, parameters["yakuman_cap"])
        candidate["base_points"] = (
            base_points(candidate["han"], candidate["fu"], yakuman, parameters)
            if candidate["error"] is None
            else None
        )
        capture = captures.get(id(values["fu_details"]))
        if capture is not None and capture["details_identity"] is values["fu_details"]:
            candidate["interpretation"] = _interpretation(
                capture, candidate["index"], melds, local_config
            )
            candidate["before_policy_details"] = capture["before_policy_details"]
            candidate["before_policy_fu"] = capture["before_policy_fu"]
        else:
            kokushi_ids = {
                local_config.yaku.kokushi.yaku_id,
                local_config.yaku.daburu_kokushi.yaku_id,
            }
            if any(award["native_id"] in kokushi_ids for award in candidate["native_awards"]):
                candidate["exception"] = "thirteen_orphans"
                candidate["exception_tiles_136"] = list(tiles)
                candidate["exception_win_tile_136"] = win_tile
        candidates.append(candidate)
        return values

    globals_copy = dict(original.__globals__)
    globals_copy["FuCalculator"] = PolicyFuCalculator
    globals_copy["_CalculatedHand"] = collect_candidate
    adapted = FunctionType(
        original.__code__, globals_copy, original.__name__, original.__defaults__
    )
    stock_selection = adapted(
        tiles,
        win_tile,
        melds=melds,
        config=local_config,
        dora_indicators=list(dora_indicators or []),
        ura_dora_indicators=list(ura_dora_indicators or []),
    )
    evidence: dict[str, Any] = {
        "provider": {"id": PROVIDER_ID, "version": PROVIDER_VERSION},
        "adapter_revision": ADAPTER_REVISION,
        "evaluation": "per_candidate_adapter_policy",
        "stock_selection_under_adapter_policy": {
            "error": stock_selection.error,
            "han": stock_selection.han,
            "fu": stock_selection.fu,
            "cost": copy.deepcopy(stock_selection.cost),
        },
        "candidate_count": len(candidates),
        "candidates": [
            {
                "index": candidate["index"],
                "han": candidate["han"],
                "fu": candidate["fu"],
                "error": candidate["error"],
                "cost": copy.deepcopy(candidate["cost"]),
                "awards": copy.deepcopy(candidate["native_awards"]),
                "fu_details_before_policy": copy.deepcopy(candidate.get("before_policy_details")),
                "fu_before_policy": candidate.get("before_policy_fu"),
                "fu_details_after_policy": copy.deepcopy(candidate["fu_details"]),
            }
            for candidate in candidates
        ],
    }
    eligible = [candidate for candidate in candidates if candidate["error"] is None]
    if not eligible:
        return Evaluation(
            stock_selection, candidates, None, {"trace_completeness": "missing"}, evidence
        )

    selected = min(eligible, key=_candidate_selection_key)
    evidence["selected_candidate_index"] = selected["index"]
    evidence["selection"] = {
        "policy": "highest_base_points",
        "tie_break": "ascending_canonical_groups_winning_group_awards",
        "co_optimal_candidate_count": Counter(candidate["base_points"] for candidate in eligible)[
            selected["base_points"]
        ],
    }
    response = HandResponse(
        selected["cost"],
        selected["han"],
        selected["fu"],
        selected["hand_yaku"],
        None,
        selected["fu_details"],
        opened,
    )
    return Evaluation(response, candidates, selected, _trace(selected, parameters), evidence)
