"""Native semantic hand values, canonical awards and independent payment allocation."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from omi.rules import RuleProfile, operation_issues, resolve_module
from omi.scoring import ScoreRequest, ScoringProvider, _allocate, _check_request
from omi.tiles import tile_kind
from omi.types import CURRENT_FORMAT_VERSION, Issue, NativeRecord, OMIError, RuleSet

_PROVIDER = {
    "id": "mahjong-python",
    "version": "2.0.0",
    "adapter_id": "omi.riichi.scoped-adapter",
    "adapter_revision": "1",
}


@dataclass
class NativeScoreResult:
    status: str
    profile_ref: dict[str, str]
    provider: dict[str, str] = field(default_factory=lambda: dict(_PROVIDER))
    module_refs: dict[str, dict[str, str]] = field(default_factory=dict)
    units_ref: dict[str, str] | None = None
    awards: list[dict[str, Any]] = field(default_factory=list)
    totals: dict[str, Any] = field(
        default_factory=lambda: {
            key: {"state": "missing"} for key in ("han", "fu", "yakuman", "base_points")
        }
    )
    fu_trace: dict[str, Any] = field(default_factory=lambda: {"trace_completeness": "missing"})
    payments: dict[str, Any] | None = None
    issues: list[dict[str, Any]] = field(default_factory=list)
    native_evidence: dict[str, Any] | None = None
    profile_evidence: dict[str, Any] = field(default_factory=dict)

    @property
    def han(self) -> int | None:
        item = self.totals["han"]
        return item.get("value") if item.get("state") == "known" else None

    @property
    def fu(self) -> int | None:
        item = self.totals["fu"]
        return item.get("value") if item.get("state") == "known" else None

    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(
            {"type": "hand_value_result", "format_version": CURRENT_FORMAT_VERSION, **self.__dict__}
        )


def _failure(request: ScoreRequest, status: str, issues: list[dict[str, Any]]) -> NativeScoreResult:
    assert isinstance(request.rules, RuleProfile)
    return NativeScoreResult(
        status,
        {"id": request.rules.id, "revision": request.rules.revision},
        issues=copy.deepcopy(issues),
        profile_evidence={
            "requested": request.rules.to_dict(),
            "effective": None,
            "substitution": False,
        },
    )


def _issue(code: str, message: str, path: str = "") -> list[dict[str, Any]]:
    return [Issue(code, message, path).to_dict()]


def _legacy_validation_request(request: ScoreRequest, settlement: bool) -> ScoreRequest:
    """Reuse shape checks, not the legacy profile's valuation or provider result."""
    return ScoreRequest(
        RuleSet.default(),
        tiles=copy.deepcopy(request.tiles),
        win_tile=request.win_tile,
        melds=copy.deepcopy(request.melds),
        win_method=request.win_method,
        player_wind=request.player_wind,
        round_wind=request.round_wind,
        conditions=copy.deepcopy(request.conditions),
        dora_indicators=copy.deepcopy(request.dora_indicators),
        ura_indicators=copy.deepcopy(request.ura_indicators),
        honba=request.honba if settlement or request.honba is not None else 0,
        riichi_sticks=request.riichi_sticks
        if settlement or request.riichi_sticks is not None
        else 0,
    )


def _payments(base: int, request: ScoreRequest, parameters: dict[str, Any]) -> dict[str, Any]:
    assert request.honba is not None and request.riichi_sticks is not None
    rounding = parameters["rounding"]

    def rounded(value: int) -> int:
        return (value + rounding - 1) // rounding * rounding

    dealer = request.player_wind == "E"
    if request.win_method == "ron":
        main, additional = rounded(base * (6 if dealer else 4)), 0
        main_bonus = request.honba * parameters["honba_ron"]
        additional_bonus = 0
    else:
        main = rounded(base * 2)
        additional = main if dealer else rounded(base)
        main_bonus = additional_bonus = request.honba * parameters["honba_tsumo_per_payer"]
    pool = request.riichi_sticks * parameters["riichi_deposit"]
    total = main + main_bonus + 2 * (additional + additional_bonus) + pool
    result = {
        "unit": "omi.unit.game.point",
        "main": main,
        "additional": additional,
        "main_bonus": main_bonus,
        "additional_bonus": additional_bonus,
        "kyoutaku_bonus": pool,
        "total": total,
    }
    if any(type(value) is int and abs(value) > 9007199254740991 for value in result.values()):
        raise OMIError("unsafe_result_integer", "Payment exceeds the interoperable integer range")
    return result


def score_native(request: ScoreRequest) -> NativeScoreResult:
    assert isinstance(request.rules, RuleProfile)
    profile = request.rules
    operations = ["hand_value", "settlement"] if request.operations is None else request.operations
    if (
        not isinstance(operations, list)
        or not operations
        or any(
            type(operation) is not str or operation not in ("hand_value", "settlement")
            for operation in operations
        )
        or len(set(operations)) != len(operations)
    ):
        return _failure(
            request, "unsupported", _issue("unsupported_operation", "Invalid operation list")
        )
    operation_errors = [
        issue.to_dict()
        for operation in operations
        for issue in operation_issues(profile, operation)
    ]
    if operation_errors:
        return _failure(request, "unsupported", operation_errors)
    hand = resolve_module(profile, "hand_value")
    settlement = resolve_module(profile, "settlement") if "settlement" in operations else None
    checked = _legacy_validation_request(request, settlement is not None)
    problem = _check_request(checked)
    if problem is not None:
        return _failure(request, problem.status, problem.issues)
    try:
        tiles, win_tile, allocated, indicators, ura = _allocate(
            checked, red_inventory="5mr" in hand["tile_counts"]
        )
    except OMIError as error:
        status = "unsupported" if error.code == "unsupported_meld" else "invalid_hand"
        if error.code == "unknown_tile":
            status = "insufficient_information"
        return _failure(request, status, [error.to_dict()])
    try:
        installed = version("mahjong")
    except PackageNotFoundError:
        return _failure(
            request, "unsupported", _issue("dependency_missing", "Optional scoring extra is absent")
        )
    if installed != "2.0.0":
        return _failure(
            request, "unsupported", _issue("unsupported_provider_version", "Expected mahjong 2.0.0")
        )
    from mahjong.hand_calculating.hand_config import HandConfig, OptionalRules
    from mahjong.meld import Meld

    from omi.catalog import resolve_native_award
    from omi.providers.riichi_native import evaluate_native

    parameters = hand["parameters"]
    flags = {"is_" + key: value for key, value in (request.conditions or {}).items()}
    flags["is_daburu_riichi"] = flags.pop("is_double_riichi")
    config = HandConfig(
        **flags,
        is_tsumo=request.win_method == "tsumo",
        player_wind=tile_kind(request.player_wind or "?"),
        round_wind=tile_kind(request.round_wind or "?"),
        tsumi_number=0,
        kyoutaku_number=0,
        options=OptionalRules(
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
        ),
    )
    meld_map = {
        "chi": Meld.CHI,
        "pon": Meld.PON,
        "open_kan": Meld.KAN,
        "closed_kan": Meld.KAN,
        "added_kan": Meld.SHOUMINKAN,
    }
    melds = [
        Meld(meld_map[item["type"]], item["tiles"], opened=item["type"] != "closed_kan")
        for item in allocated
    ]
    try:
        evaluation = evaluate_native(
            tiles,
            win_tile,
            melds,
            config,
            parameters,
            dora_indicators=indicators,
            ura_dora_indicators=ura,
        )
    except OMIError as error:
        return _failure(request, "unsupported", [error.to_dict()])
    if evaluation.selected is None:
        backend_error = evaluation.response.error or "hand_not_winning"
        status = "no_yaku" if backend_error == "no_yaku" else "invalid_hand"
        return _failure(request, status, _issue(backend_error, "Declared context was rejected"))
    selected = evaluation.selected
    awards = []
    for native in selected["native_awards"]:
        binding = resolve_native_award("mahjong-python", "2.0.0", native["native_id"])
        if binding is None or binding["coverage"]["relation"] != "module_definition":
            return _failure(
                request,
                "unsupported",
                _issue("unsupported_award_binding", "No exact module definition for award"),
            )
        amount = native["han"] // 13 if native["is_yakuman"] else native["han"]
        awards.append(
            {
                "concept_id": binding["concept_id"],
                "definition_ref": binding["definition_ref"],
                "role": binding["role"],
                "amount": amount,
                "unit": binding["unit"],
                "native": {
                    "provider_id": "mahjong-python",
                    "provider_version": "2.0.0",
                    "binding_revision": "1",
                    "id": native["native_id"],
                    "name": native["name"],
                    "amount": native["han"],
                    "unit": "mahjong-python.native-han-encoding",
                },
            }
        )
    payments = None
    if settlement is not None:
        try:
            payments = _payments(selected["base_points"], request, settlement["parameters"])
        except OMIError as error:
            return _failure(request, "invalid_hand", [error.to_dict()])
    modules = {"hand_value": hand}
    if settlement is not None:
        modules["settlement"] = settlement
    effective = {
        "family": profile.family,
        "players": profile.players,
        "tile_inventory_ref": profile.tile_inventory_ref,
        "modules": {
            key: {name: value[name] for name in ("id", "revision", "parameters")}
            for key, value in modules.items()
        },
    }
    multiplier = selected["yakuman_multiplier"]
    native_evidence = copy.deepcopy(evaluation.native_evidence)
    native_evidence["payment_counter_context"] = {
        "kind": "neutral_for_hand_value_evaluation",
        "honba": 0,
        "riichi_sticks": 0,
        "source_counter_claim": False,
    }
    return NativeScoreResult(
        "success",
        {"id": profile.id, "revision": profile.revision},
        module_refs={
            key: {name: value[name] for name in ("id", "revision")}
            for key, value in modules.items()
        },
        units_ref={"id": "omi.riichi.units", "revision": "1"},
        awards=sorted(
            awards, key=lambda award: (award["concept_id"], award["definition_ref"]["id"])
        ),
        totals={
            "han": {"state": "not_applicable"}
            if multiplier
            else {"state": "known", "value": selected["han"]},
            "fu": copy.deepcopy(evaluation.fu_trace["final_fu"]),
            "yakuman": {"state": "known", "value": min(multiplier, parameters["yakuman_cap"])},
            "base_points": {"state": "known", "value": selected["base_points"]},
        },
        fu_trace=copy.deepcopy(evaluation.fu_trace),
        payments=payments,
        native_evidence=native_evidence,
        profile_evidence={
            "requested": profile.to_dict(),
            "effective": effective,
            "substitution": False,
        },
    )


def enrich_native_scores(
    record: NativeRecord,
    *,
    provider: ScoringProvider | None = None,
    derive_conditions: bool = False,
    hand_value_only: bool = False,
) -> NativeRecord:
    from omi.conditions import derive_win_conditions
    from omi.replay import Frame, _frames, _preflight
    from omi.scoring import _check_enrichment_options, score

    _check_enrichment_options(derive_conditions, hand_value_only)
    errors = operation_issues(record.rules, "hand_value" if hand_value_only else "settlement")
    try:
        if errors:
            raise OMIError(errors[0].code, errors[0].message, errors[0].path)
        enriched = _preflight(record)
        assert isinstance(enriched, NativeRecord)
    except OMIError as error:
        enriched = copy.deepcopy(record)
        for event in enriched.events:
            if event.type != "win":
                continue
            result = _failure(ScoreRequest(record.rules), "unsupported", [error.to_dict()])
            enriched.analyses.append(
                {
                    "type": "scoring",
                    "format_version": CURRENT_FORMAT_VERSION,
                    "event_ref": event.event_id,
                    "score": result.to_dict(),
                    "provenance": {"kind": "unavailable", "input_basis": "causal_replay"},
                }
            )
        return enriched
    multi: set[str] = set()
    current: list[str] = []
    for event in enriched.events:
        if event.type in ("start_hand", "end_hand"):
            if len(current) > 1:
                multi.update(current)
            current = []
        elif event.type == "win":
            current.append(event.event_id)
    if len(current) > 1:
        multi.update(current)
    frames = _frames(enriched, validated=True)
    previous: Frame | None = None
    hand_start = 0
    shared_win: tuple[int, Frame] | None = None
    for index, event in enumerate(enriched.events):
        if event.type == "start_hand":
            hand_start = index
            shared_win = None
        if event.type == "win":
            assert previous is not None
            boundary = index
            multi_payment = event.event_id in multi and not hand_value_only
            if event.event_id in multi and hand_value_only:
                # Every ron claimant sees the same discard, before any source pool allocation.
                if shared_win is None:
                    shared_win = (index, copy.deepcopy(previous))
                boundary, previous = shared_win
            assert previous.dealer is not None
            data = event.data
            actor = data["actor"]
            method = "tsumo" if actor == data["target"] else "ron"
            tile = data.get("tile")
            if tile is None:
                last = (
                    previous.last_draw
                    if method == "tsumo"
                    else previous.claim_tile or previous.last_discard
                )
                tile = last.get("tile") if last else None
            tiles = copy.deepcopy(previous.hands[actor])
            if tiles is not None and tile is not None:
                if method == "ron":
                    tiles.append(tile)
                elif tiles and tiles[-1] == "?":
                    # This win may reveal the last draw, never an earlier missing slot.
                    tiles[-1] = tile
            melds = [
                {"type": meld["type"], "tiles": copy.deepcopy(meld["tiles"])}
                for meld in previous.melds[actor]
            ]
            if tiles is not None:
                tiles.extend(symbol for meld in melds for symbol in meld["tiles"])
            conditions = copy.deepcopy(data.get("scoring_conditions"))
            evidence: dict[str, Any] = {}
            if derive_conditions and not multi_payment:
                if conditions is None:
                    conditions, evidence = derive_win_conditions(
                        enriched.events[hand_start:boundary],
                        event,
                        kan_dora=enriched.rules.modules["record"]["parameters"].get(
                            "kan_dora", "immediate"
                        ),
                    )
                else:
                    evidence = {"kind": "explicit"}
            request = ScoreRequest(
                enriched.rules,
                tiles=tiles,
                win_tile=tile,
                melds=melds,
                win_method=method,
                player_wind="ESWN"[(actor - previous.dealer) % 4],
                round_wind=previous.round_wind,
                conditions=conditions,
                dora_indicators=copy.deepcopy(previous.indicators),
                ura_indicators=copy.deepcopy(data.get("ura_indicators")),
                honba=previous.honba,
                riichi_sticks=previous.riichi_sticks,
                operations=["hand_value"] if hand_value_only else None,
            )
            if not multi_payment and evidence.get("kind") != "unavailable":
                computed_result = score(request, provider=provider)
            elif multi_payment:
                computed_result = _failure(
                    request,
                    "unsupported",
                    _issue("multi_win_settlement", "Multiple-winner payment is not supported"),
                )
            else:
                computed_result = _failure(
                    request,
                    "insufficient_information",
                    _issue(evidence["reason"], "Unresolved scoring conditions", "conditions"),
                )
            if not isinstance(computed_result, NativeScoreResult) or (
                hand_value_only and computed_result.payments is not None
            ):
                result = _failure(
                    request,
                    "unsupported",
                    _issue("provider_result_mismatch", "Provider returned an incompatible result"),
                )
            else:
                result = computed_result
            conflicts = []
            for measure in ("han", "fu"):
                source = data.get("source_result", {}).get(measure, {})
                actual = getattr(result, measure)
                if (
                    result.status == "success"
                    and actual is not None
                    and source.get("state") == "known"
                    and source.get("value") != actual
                ):
                    conflicts.append(
                        {
                            "field": measure,
                            "source": copy.deepcopy(source["value"]),
                            "computed": actual,
                        }
                    )
            enriched.analyses.append(
                {
                    "type": "scoring",
                    "format_version": CURRENT_FORMAT_VERSION,
                    "event_ref": event.event_id,
                    "input": request.to_dict(),
                    "score": result.to_dict(),
                    "conflicts": conflicts,
                    "conflicts_checked": ["han", "fu"],
                    "provenance": {
                        "kind": "recomputed" if result.status == "success" else "unavailable",
                        "input_basis": "causal_replay",
                        "provider": result.provider,
                        "profile_ref": result.profile_ref,
                        **({"conditions": evidence} if evidence else {}),
                    },
                }
            )
        # The borrowed frame mutates on advance. Consume it before applying the win.
        previous = next(frames)
    return enriched


def ron_ledger(record: NativeRecord) -> dict[str, Any]:
    """Recompute ordinary four-seat ron transfers, keeping any source deltas distinct."""
    from omi.io import SAFE_INTEGER_MAX
    from omi.replay import _preflight

    if not isinstance(record, NativeRecord) or record.rules.players != 4:
        raise OMIError("ron.unsupported", "Four-seat native profile required")
    rules = record.rules
    params = resolve_module(rules, "settlement")["parameters"]
    match = rules.modules.get("match", {}).get("parameters", {})
    if match.get("pao") != "none":
        raise OMIError(
            "ron.liability", "This transfer profile requires explicit no-liability rules"
        )
    r = _preflight(record)
    assert isinstance(r, NativeRecord)
    if not r.events or r.events[-1].type != "end_game":
        raise OMIError("ron.incomplete", "An explicit game end is required")
    analyses = enrich_native_scores(r, hand_value_only=True, derive_conditions=True).analyses[
        len(r.analyses) :
    ]
    results = {a["event_ref"]: a for a in analyses}
    hands = []
    group = []
    for event in r.events:
        if event.type == "win" and event.data["actor"] != event.data["target"]:
            group.append(event)
        if event.type != "end_hand" or not group:
            continue
        count = len(group)
        source = group[0].data["target"]
        group.sort(key=lambda win: (win.data["actor"] - source) % 4)
        if count > 1 and (
            match.get("multi_ron") != "all" or (count == 3 and match.get("triple_ron") != "all")
        ):
            raise OMIError("ron.winners", "An explicit multiple-winner policy is required")
        changes = [0] * 4
        reported = [0] * 4
        complete = True
        rows = []
        for order, win in enumerate(group):
            analysis = results[win.event_id]
            if analysis["score"]["status"] != "success":
                raise OMIError("ron.incomplete", "Unresolved hand value", event_ref=win.event_id)
            inputs = analysis["input"]
            deposits, honba = inputs["riichi_sticks"], inputs["honba"]
            if (
                deposits is None
                or honba is None
                or (
                    count > 1
                    and (
                        (deposits and "riichi_sticks" not in match)
                        or (honba and "honba" not in match)
                    )
                )
            ):
                raise OMIError("ron.counters", "Missing counters or allocation policy")
            if match.get("riichi_sticks") == "split":
                per, extra = divmod(deposits, count)
                sticks = per + int(order < extra)
            else:
                sticks = 0 if order else deposits
            request = ScoreRequest(
                rules,
                win_method="ron",
                player_wind=inputs["player_wind"],
                honba=0 if order and match.get("honba") == "first_winner" else honba,
                riichi_sticks=sticks,
            )
            charge = _payments(analysis["score"]["totals"]["base_points"]["value"], request, params)
            actor = win.data["actor"]
            changes[actor] += charge["total"]
            changes[source] -= charge["main"] + charge["main_bonus"]
            if "deltas" in win.data:
                reported = [a + b for a, b in zip(reported, win.data["deltas"], strict=True)]
            else:
                complete = False
            rows.append(
                {
                    "event_ref": win.event_id,
                    "winner": actor,
                    "hand_points": charge["main"],
                    "deposits": charge["kyoutaku_bonus"],
                    "honba": charge["main_bonus"],
                }
            )
        if any(abs(v) > SAFE_INTEGER_MAX for v in [*changes, *reported]):
            raise OMIError("unsafe_result_integer", "Settlement exceeds the integer limit")
        hands.append(
            {
                "event_ref": event.event_id,
                "payer": source,
                "wins": rows,
                "computed_deltas": changes,
                "source_deltas": {"state": "known", "value": reported}
                if complete
                else {"state": "missing"},
                "matches_source": reported == changes if complete else {"state": "missing"},
            }
        )
        group = []
    return {"policy_ref": {"id": "omi.riichi.ordinary-ron", "revision": "1"}, "hands": hands}
