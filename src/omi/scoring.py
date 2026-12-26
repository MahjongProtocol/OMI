"""Exact local hand calculations with explicit information and rule boundaries."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, Any, Protocol

from omi.tiles import tile_kind, tiles_136
from omi.types import OMIError, Record, RuleSet

if TYPE_CHECKING:
    from omi.rules import RuleProfile
    from omi.scoring_native import NativeScoreResult
    from omi.types import NativeRecord

CONDITIONS = (
    "riichi",
    "double_riichi",
    "ippatsu",
    "rinshan",
    "chankan",
    "haitei",
    "houtei",
    "tenhou",
    "chiihou",
    "renhou",
    "nagashi_mangan",
    "open_riichi",
)
_MELD_TYPES = {"chi", "pon", "open_kan", "closed_kan", "added_kan"}
_PROVIDER = {"id": "mahjong-python", "version": "2.0.0"}


@dataclass
class ScoreRequest:
    rules: RuleSet | RuleProfile
    tiles: list[str] | None = None
    win_tile: str | None = None
    melds: list[dict[str, Any]] | None = None
    win_method: str | None = None
    player_wind: str | None = None
    round_wind: str | None = None
    conditions: dict[str, bool] | None = None
    dora_indicators: list[str] | None = None
    ura_indicators: list[str] | None = None
    honba: int | None = None
    riichi_sticks: int | None = None
    operations: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        result = copy.deepcopy(self.__dict__)
        result["rules"] = self.rules.to_dict()
        if self.operations is None:
            result.pop("operations")
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScoreRequest:
        if not isinstance(data, dict):
            raise OMIError("invalid_request", "Score request must be an object")
        allowed = set(cls.__dataclass_fields__)
        if set(data) - allowed:
            raise OMIError("unknown_field", "Unknown score request field")
        if "rules" not in data:
            raise OMIError("missing_rules", "Scoring requires an explicit rules object")
        fields = copy.deepcopy(data)
        if isinstance(fields["rules"], dict) and "revision" in fields["rules"]:
            from omi.rules import RuleProfile

            fields["rules"] = RuleProfile.from_dict(fields["rules"])
            for name in ("honba", "riichi_sticks"):
                value = fields.get(name)
                if type(value) is float and value.is_integer() and abs(value) <= 9007199254740991:
                    fields[name] = int(value)
        else:
            fields["rules"] = RuleSet.from_dict(fields["rules"])
        return cls(**fields)


@dataclass
class ScoreResult:
    status: str
    provider: dict[str, str] = field(default_factory=lambda: dict(_PROVIDER))
    rules: dict[str, str] = field(default_factory=dict)
    han: int | None = None
    fu: int | None = None
    yaku: list[dict[str, Any]] = field(default_factory=list)
    bonuses: list[dict[str, Any]] = field(default_factory=list)
    yakuman_multiplier: int | None = None
    payments: dict[str, Any] | None = None
    fu_details: list[dict[str, Any]] | None = None
    decomposition: dict[str, Any] = field(default_factory=lambda: {"state": "missing"})
    knowledge: dict[str, Any] = field(default_factory=dict)
    backend_result: dict[str, Any] | None = None
    issues: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(self.__dict__)


class ScoringProvider(Protocol):
    def score(self, request: ScoreRequest) -> ScoreResult | NativeScoreResult: ...


def _failure(
    request: ScoreRequest, status: str, code: str, message: str, path: str = ""
) -> ScoreResult:
    assert isinstance(request.rules, RuleSet)
    return ScoreResult(
        status=status,
        rules={"id": request.rules.id, "version": request.rules.version},
        issues=[{"code": code, "message": message, "path": path}],
        knowledge={
            name: {"state": "missing"}
            for name in ("han", "fu", "yaku", "bonuses", "payments", "fu_details")
        },
    )


def _check_request(request: ScoreRequest) -> ScoreResult | None:
    from omi.validation import supported_rules

    assert isinstance(request.rules, RuleSet)
    if not supported_rules(request.rules):
        return _failure(
            request,
            "unsupported",
            "unsupported_rules",
            "This provider supports only the exact bundled riichi4-standard preset",
        )
    if request.operations is not None:
        return _failure(
            request,
            "unsupported",
            "unsupported_operations",
            "Requested operation selection requires a native rule profile",
        )
    required = (
        "tiles",
        "win_tile",
        "melds",
        "win_method",
        "player_wind",
        "round_wind",
        "conditions",
        "dora_indicators",
        "honba",
        "riichi_sticks",
    )
    for name in required:
        if getattr(request, name) is None:
            return _failure(
                request,
                "insufficient_information",
                "missing_input",
                f"Exact scoring requires {name}",
                name,
            )
    conditions = request.conditions
    assert conditions is not None
    if not isinstance(conditions, dict):
        return _failure(
            request,
            "invalid_hand",
            "invalid_conditions",
            "conditions must be an object",
            "conditions",
        )
    if set(conditions) - set(CONDITIONS):
        return _failure(
            request,
            "unsupported",
            "unsupported_condition",
            "Unknown scoring condition",
            "conditions",
        )
    if any(type(value) is not bool for value in conditions.values()):
        return _failure(
            request,
            "invalid_hand",
            "invalid_conditions",
            "Each known condition must be a boolean",
            "conditions",
        )
    if set(CONDITIONS) - set(conditions):
        return _failure(
            request,
            "insufficient_information",
            "missing_conditions",
            "Every condition must be explicitly known, including false values",
            "conditions",
        )
    first_draw = conditions["tenhou"] or conditions["chiihou"]
    if first_draw and any(
        conditions[key]
        for key in ("riichi", "double_riichi", "ippatsu", "rinshan", "chankan", "haitei", "houtei")
    ):
        return _failure(
            request,
            "invalid_hand",
            "conflicting_conditions",
            "First-draw yakuman cannot coexist with later-turn win conditions",
        )
    if conditions["rinshan"] and conditions["ippatsu"]:
        return _failure(
            request,
            "invalid_hand",
            "conflicting_conditions",
            "Declaring the kan for rinshan cancels ippatsu in this preset",
        )
    if any(conditions[name] for name in ("renhou", "nagashi_mangan", "open_riichi")):
        return _failure(
            request,
            "unsupported",
            "unsupported_condition",
            "Local renhou/open-riichi and nagashi settlement are not supported",
        )
    for name in ("honba", "riichi_sticks"):
        value = getattr(request, name)
        if type(value) is not int or value < 0 or value > 9007199254740991:
            return _failure(
                request,
                "invalid_hand",
                "invalid_counter",
                f"{name} must be a non-negative safe integer",
                name,
            )
    if request.win_method not in ("ron", "tsumo"):
        return _failure(request, "invalid_hand", "invalid_win_method", "Expected ron or tsumo")
    for name in ("player_wind", "round_wind"):
        if getattr(request, name) not in ("E", "S", "W", "N"):
            return _failure(
                request,
                "invalid_hand",
                "invalid_wind",
                "An explicit canonical wind is required",
                name,
            )
    for name in ("tiles", "dora_indicators", "ura_indicators"):
        value = getattr(request, name)
        if value is None:
            continue
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            return _failure(request, "invalid_hand", "invalid_tiles", "Expected tile list", name)
        if "?" in value:
            return _failure(
                request,
                "insufficient_information",
                "unknown_tile",
                "Scoring cannot substitute for unknown tiles",
                name,
            )
    if not isinstance(request.win_tile, str):
        return _failure(request, "invalid_hand", "invalid_tile", "win_tile must be a symbol")
    if request.win_tile == "?":
        return _failure(
            request,
            "insufficient_information",
            "unknown_tile",
            "Winning tile is unknown",
            "win_tile",
        )
    dora = request.dora_indicators
    assert dora is not None
    if not 1 <= len(dora) <= 5:
        return _failure(
            request,
            "invalid_hand",
            "invalid_indicators",
            "Known exposed indicator list must contain 1 through 5 tiles",
        )
    riichi = conditions["riichi"] or conditions["double_riichi"]
    if riichi and request.ura_indicators is None:
        return _failure(
            request,
            "insufficient_information",
            "missing_ura",
            "A riichi win needs the complete actual ura indicators",
            "ura_indicators",
        )
    if riichi and len(request.ura_indicators or []) != len(dora):
        return _failure(
            request,
            "invalid_hand",
            "incomplete_ura",
            "A known ura list must match the exposed indicator count",
            "ura_indicators",
        )
    if not riichi and request.ura_indicators:
        return _failure(
            request,
            "invalid_hand",
            "inapplicable_ura",
            "Ura indicators are not scoring inputs without riichi",
        )
    if not isinstance(request.melds, list):
        return _failure(request, "invalid_hand", "invalid_melds", "Expected an explicit meld list")
    return None


def _allocate(
    request: ScoreRequest,
    *,
    red_inventory: bool = True,
) -> tuple[list[int], int, list[dict[str, Any]], list[int], list[int]]:
    assert request.tiles is not None and request.win_tile is not None
    assert request.melds is not None and request.dora_indicators is not None
    values = request.tiles + request.dora_indicators + (request.ura_indicators or [])
    ids = tiles_136(values, has_aka_dora=red_inventory)
    hand_ids = ids[: len(request.tiles)]
    dora_ids = ids[len(request.tiles) : len(request.tiles) + len(request.dora_indicators)]
    ura_ids = ids[len(request.tiles) + len(request.dora_indicators) :]
    available: dict[str, list[int]] = {}
    for symbol, physical in zip(request.tiles, hand_ids, strict=True):
        available.setdefault(symbol, []).append(physical)
    allocated: list[dict[str, Any]] = []
    kan_count = 0
    if len(request.melds) > 4:
        raise OMIError("invalid_meld", "A winning hand has at most four declared melds")
    for meld in request.melds:
        if not isinstance(meld, dict) or set(meld) != {"type", "tiles"}:
            raise OMIError("invalid_meld", "A scoring meld has exactly type and tiles")
        kind, symbols = meld["type"], meld["tiles"]
        if not isinstance(kind, str) or kind not in _MELD_TYPES:
            raise OMIError("unsupported_meld", "Unsupported meld type")
        if not isinstance(symbols, list) or any(not isinstance(s, str) for s in symbols):
            raise OMIError("invalid_meld", "Meld tiles must be a tile list")
        if "?" in symbols:
            raise OMIError("unknown_tile", "Meld composition is incomplete")
        kinds = sorted(tile_kind(s) for s in symbols)
        is_kan = kind.endswith("kan")
        expected = 4 if is_kan else 3
        if len(kinds) != expected:
            raise OMIError("invalid_meld", "Incorrect meld tile count")
        if kind == "chi":
            if (
                kinds[0] >= 27
                or kinds[-1] // 9 != kinds[0] // 9
                or kinds != list(range(kinds[0], kinds[0] + 3))
            ):
                raise OMIError("invalid_meld", "Chi must contain consecutive same-suit tiles")
        elif len(set(kinds)) != 1:
            raise OMIError("invalid_meld", "Pon and kan must contain one tile kind")
        physicals = []
        for symbol in symbols:
            if not available.get(symbol):
                raise OMIError(
                    "invalid_meld", "Melds must be disjoint subsets of the complete hand"
                )
            physicals.append(available[symbol].pop())
        allocated.append({"type": kind, "tiles": sorted(physicals)})
        kan_count += int(is_kan)
    if len(request.tiles) != 14 + kan_count:
        raise OMIError("invalid_hand_size", "Complete tiles must contain 14 plus one per kan")
    if request.conditions and request.conditions["rinshan"] and kan_count == 0:
        raise OMIError("invalid_conditions", "Rinshan requires a declared kan in the winning hand")
    if not available.get(request.win_tile):
        raise OMIError("invalid_win_tile", "Winning tile must belong to the concealed remainder")
    return hand_ids, available[request.win_tile][0], allocated, dora_ids, ura_ids


class MahjongPythonProvider:
    """Adapter for the audited MIT-licensed mahjong 2.0.0 distribution."""

    def score(self, request: ScoreRequest) -> ScoreResult | NativeScoreResult:
        if not isinstance(request.rules, RuleSet):
            from omi.scoring_native import score_native

            return score_native(request)
        problem = _check_request(request)
        if problem:
            return problem
        try:
            tiles, win_tile, allocated, indicators, ura = _allocate(request)
        except OMIError as error:
            status = "unsupported" if error.code == "unsupported_meld" else "invalid_hand"
            if error.code == "unknown_tile":
                status = "insufficient_information"
            return _failure(request, status, error.code, error.message)
        try:
            installed = version("mahjong")
        except PackageNotFoundError:
            return _failure(
                request,
                "unsupported",
                "dependency_missing",
                "Install the optional scoring extra to use mahjong 2.0.0",
            )
        if installed != "2.0.0":
            return _failure(
                request,
                "unsupported",
                "unsupported_provider_version",
                "Only mahjong 2.0.0 has been audited",
            )
        from mahjong.hand_calculating.hand import HandCalculator
        from mahjong.hand_calculating.hand_config import HandConfig, OptionalRules
        from mahjong.meld import Meld

        conditions = request.conditions
        assert conditions is not None
        flags = {"is_" + key: value for key, value in conditions.items()}
        flags["is_daburu_riichi"] = flags.pop("is_double_riichi")
        options = dict(request.rules.scoring)
        options["kazoe_limit"] = HandConfig.KAZOE_LIMITED
        assert request.honba is not None and request.riichi_sticks is not None
        config = HandConfig(
            **flags,
            is_tsumo=request.win_method == "tsumo",
            player_wind=tile_kind(request.player_wind or "?"),
            round_wind=tile_kind(request.round_wind or "?"),
            tsumi_number=request.honba,
            kyoutaku_number=request.riichi_sticks,
            options=OptionalRules(**options),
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
        result = HandCalculator.estimate_hand_value(
            tiles,
            win_tile,
            melds=melds,
            dora_indicators=indicators,
            ura_dora_indicators=ura,
            config=config,
        )
        if result.error:
            status = "no_yaku" if result.error == "no_yaku" else "invalid_hand"
            return _failure(
                request, status, result.error, "Backend rejected the declared hand context"
            )
        if result.cost is not None and any(
            isinstance(value, int) and abs(value) > 9007199254740991
            for value in result.cost.values()
        ):
            return _failure(
                request,
                "invalid_hand",
                "unsafe_result_integer",
                "Declared counters produce payments outside the interoperable integer range",
            )
        yaku, bonuses = [], []
        yakuman_multiplier = 0
        for item in result.yaku or []:
            awarded = item.han_open if result.is_open_hand and item.han_open else item.han_closed
            entry = {
                "id": f"mahjong-python:2.0.0:yaku:{item.yaku_id}",
                "native_id": item.yaku_id,
                "name": item.name,
                "han": awarded,
            }
            if item.yaku_id in (120, 121, 122):
                bonuses.append(entry)
            else:
                multiplier = awarded // 13 if item.is_yakuman else 0
                entry["yakuman_multiplier"] = multiplier
                yakuman_multiplier += multiplier
                yaku.append(entry)
        native = {"han": result.han, "fu": result.fu, "cost": copy.deepcopy(result.cost)}
        is_yakuman = yakuman_multiplier > 0
        actual_multiplier = min(yakuman_multiplier, 6) if is_yakuman else 0
        fu_applicable = result.fu != 0
        knowledge = {
            "han": {"state": "not_applicable"}
            if is_yakuman
            else {"state": "known", "value": result.han},
            "fu": {"state": "known", "value": result.fu}
            if fu_applicable
            else {"state": "not_applicable"},
            "fu_details": {"state": "known", "value": copy.deepcopy(result.fu_details)}
            if result.fu_details is not None
            else {"state": "not_applicable"},
            "ura_indicators": {"state": "known", "value": request.ura_indicators}
            if conditions["riichi"] or conditions["double_riichi"]
            else {"state": "not_applicable"},
        }
        return ScoreResult(
            status="success",
            rules={"id": request.rules.id, "version": request.rules.version},
            han=None if is_yakuman else result.han,
            fu=result.fu if fu_applicable else None,
            yaku=yaku,
            bonuses=bonuses,
            yakuman_multiplier=actual_multiplier,
            payments=dict(result.cost) if result.cost is not None else None,
            fu_details=[dict(detail) for detail in result.fu_details]
            if result.fu_details is not None
            else None,
            knowledge=copy.deepcopy(knowledge),
            backend_result=native,
        )


def score(
    request: ScoreRequest, *, provider: ScoringProvider | None = None
) -> ScoreResult | NativeScoreResult:
    chosen = MahjongPythonProvider() if provider is None else provider
    return chosen.score(request)


def _check_enrichment_options(derive_conditions: bool, hand_value_only: bool) -> None:
    if type(derive_conditions) is not bool or type(hand_value_only) is not bool:
        raise OMIError("invalid_request", "Enrichment options require explicit boolean values")


def enrich_scores(
    record: Record | NativeRecord,
    *,
    provider: ScoringProvider | None = None,
    derive_conditions: bool = False,
    hand_value_only: bool = False,
) -> Record | NativeRecord:
    """Append analyses. Native records may opt into condition inference or value-only scoring."""
    from omi.replay import replay

    if not isinstance(record, Record):
        from omi.scoring_native import enrich_native_scores

        return enrich_native_scores(
            record,
            provider=provider,
            derive_conditions=derive_conditions,
            hand_value_only=hand_value_only,
        )
    _check_enrichment_options(derive_conditions, hand_value_only)
    if derive_conditions or hand_value_only:
        raise OMIError("unsupported_operation", "Enrichment options require a native record")

    enriched = copy.deepcopy(record)
    previous: Any = None
    try:
        for _ in replay(record):
            pass
        multi_win_refs: set[str] = set()
        hand_wins: list[str] = []
        for event in record.events:
            if event.type in ("start_hand", "end_hand"):
                if len(hand_wins) > 1:
                    multi_win_refs.update(hand_wins)
                hand_wins = []
            elif event.type == "win":
                hand_wins.append(event.event_id)
        if len(hand_wins) > 1:
            multi_win_refs.update(hand_wins)
        for event, frame in zip(record.events, replay(record), strict=True):
            if event.type == "win":
                data = event.data
                actor = data.get("actor")
                actual_hand = previous.hands[actor] if previous is not None else None
                tiles = copy.deepcopy(actual_hand)
                method = "tsumo" if data.get("target") == actor else "ron"
                tile = data.get("tile")
                if tile is None and previous is not None:
                    last = previous.last_draw if method == "tsumo" else previous.last_discard
                    tile = last.get("tile") if last else None
                if tiles is not None and method == "ron" and tile is not None:
                    tiles.append(tile)
                melds = None
                if previous is not None:
                    melds = [
                        {"type": meld["type"], "tiles": copy.deepcopy(meld["tiles"])}
                        for meld in previous.melds[actor]
                    ]
                    if tiles is not None:
                        for meld in melds:
                            tiles.extend(meld["tiles"])
                req = ScoreRequest(
                    record.rules,
                    tiles=tiles,
                    win_tile=tile,
                    melds=melds,
                    win_method=method,
                    player_wind="ESWN"[(actor - previous.dealer) % 4]
                    if previous is not None
                    else None,
                    round_wind=previous.round_wind if previous is not None else None,
                    conditions=copy.deepcopy(data.get("scoring_conditions")),
                    dora_indicators=copy.deepcopy(previous.indicators) if previous else None,
                    ura_indicators=copy.deepcopy(data.get("ura_indicators")),
                    honba=previous.honba if previous else None,
                    riichi_sticks=previous.riichi_sticks if previous else None,
                )
                result = (
                    _failure(
                        req,
                        "unsupported",
                        "multi_win_settlement",
                        "This provider does not adjudicate multiple-winner settlement",
                    )
                    if event.event_id in multi_win_refs
                    else score(req, provider=provider)
                )
                if not isinstance(result, ScoreResult):
                    result = _failure(
                        req,
                        "unsupported",
                        "provider_result_mismatch",
                        "Legacy request requires a legacy result",
                    )
                conflicts = []
                source = data.get("source_result", {})
                for name in ("han", "fu"):
                    known = source.get(name, {})
                    computed = getattr(result, name)
                    if (
                        result.status == "success"
                        and computed is not None
                        and known.get("state") == "known"
                        and known.get("value") != computed
                    ):
                        conflicts.append(
                            {
                                "field": name,
                                "source": copy.deepcopy(known["value"]),
                                "computed": computed,
                            }
                        )
                enriched.analyses.append(
                    {
                        "type": "scoring",
                        "event_ref": event.event_id,
                        "input": req.to_dict(),
                        "score": result.to_dict(),
                        "conflicts": conflicts,
                        "conflicts_checked": ["han", "fu"],
                        "provenance": {
                            "kind": "recomputed",
                            "provider": result.provider,
                            "rules": result.rules,
                            "input_basis": "causal_replay",
                        },
                    }
                )
            previous = frame
    except OMIError as error:
        for event in record.events:
            if event.type == "win":
                unavailable = _failure(
                    ScoreRequest(record.rules), "unsupported", error.code, error.message
                )
                enriched.analyses.append(
                    {
                        "type": "scoring",
                        "event_ref": event.event_id,
                        "score": unavailable.to_dict(),
                        "issues": [error.to_dict()],
                        "provenance": {"kind": "replay_unavailable"},
                    }
                )
    return enriched
