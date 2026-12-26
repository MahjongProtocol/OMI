"""Finite, offline native semantic rule profiles and operation dependencies."""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from types import MappingProxyType
from typing import Any

from omi.types import Issue, OMIError, _shape, native_integer

BUILTIN_PROFILES = (
    "riichi4-reference",
    "riichi4-fu2",
    "riichi4-no-open-tanyao",
    "riichi3-reference",
)
_INVENTORIES = {
    ("omi.tiles.riichi136.plain", "1"): "riichi136-plain.json",
    ("omi.tiles.riichi108.plain", "1"): "riichi108-plain.json",
    ("omi.tiles.riichi136.red3", "1"): "riichi136-red3.json",
    ("omi.tiles.riichi108.red2", "1"): "riichi108-red2.json",
}
_MODULES = {
    "record": ("omi.riichi.record", "1"),
    "hand_value": ("omi.riichi.hand-value", "1"),
    "settlement": ("omi.riichi.payments4", "1"),
}
_PARAMETERS: dict[str, dict[str, tuple[type, tuple[Any, ...]]]] = {
    "record": {
        "chi_allowed": (bool, (True, False)),
        "nuki": (str, ("none", "north-own-draw")),
        "riichi_deposit": (int, (1000,)),
        "closed_kan_visibility": (str, ("kind-only",)),
    },
    "hand_value": {
        "open_tanyao": (bool, (True, False)),
        "aka_dora": (bool, (True, False)),
        "double_yakuman": (bool, (True, False)),
        "kazoe_limit": (str, ("yakuman", "sanbaiman")),
        "kiriage": (bool, (True, False)),
        "double_wind_pair_fu": (int, (2, 4)),
        "open_no_fu_adjustment": (int, (2, 10)),
        "seven_pairs_fu": (int, (25,)),
        "pinfu_tsumo_fu": (int, (20,)),
        "fu_rounding": (int, (10,)),
        "yakuman_cap": (int, (6,)),
        "selection": (str, ("highest_base_points",)),
    },
    "settlement": {
        "honba_ron": (int, (300,)),
        "honba_tsumo_per_payer": (int, (100,)),
        "riichi_deposit": (int, (1000,)),
        "rounding": (int, (100,)),
    },
}


_RECORD_V2 = ("omi.riichi.record", "2")
_MATCH = ("omi.riichi.match-context", "1")
_RECORD_PARAMETERS = {
    **_PARAMETERS["record"],
    "rob_added_kan": (bool, (True, False)),
    "dealer_first_discard": (str, ("actual", "always_hand")),
    "rob_north": (bool, (True, False)),
    "kan_dora": (str, ("immediate", "delayed_open")),
}
_MATCH_CHOICES = {
    "length": ("single", "east", "south"),
    "bankruptcy": ("negative", "nonpositive", "disabled"),
    "dealer_repeat": ("tenpai", "win", "always"),
    "multi_ron": ("all", "head_bump"),
    "triple_ron": ("all", "abort", "head_bump"),
    "extension": ("none", "one_wind", "sudden_death"),
    "end_on_dealer_win": (True, False),
    "end_on_dealer_tenpai": (True, False),
    "pao": ("none", "dragons_winds", "dragons_winds_quads"),
    "kuikae": ("none", "same_tile", "same_tile_and_suji"),
    "riichi_sticks": ("first_winner", "split"),
    "honba": ("each_winner", "first_winner"),
}


def _valid_match(params: dict[str, Any], players: int) -> bool:
    if not params or (players == 3 and "triple_ron" in params):
        return False
    for key, value in params.items():
        if key in ("starting_points", "target_points"):
            if type(value) is not int or not 0 < value <= 1000000 or value % 100:
                return False
        else:
            choices = _MATCH_CHOICES.get(key)
            if not choices or type(value) is not type(choices[0]) or value not in choices:
                return False
    return not (params.get("multi_ron") == "head_bump" and params.get("triple_ron") == "all")


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value: Any) -> Any:
    if isinstance(value, MappingProxyType):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


def _reference(ref: Any) -> tuple[str, str]:
    _shape(ref, {"id", "revision"})
    if any(not isinstance(ref[key], str) or not ref[key] for key in ("id", "revision")):
        raise OMIError("rules.invalid_reference", "Rule references require nonempty identifiers")
    return ref["id"], ref["revision"]


@dataclass(frozen=True, init=False)
class RuleProfile:
    """Detached immutable semantic snapshot; archive shape is not execution support."""

    id: str
    revision: str
    family: str
    players: int
    _inventory: Any
    _modules: Any
    _provenance: Any

    def __init__(
        self,
        id: str,
        revision: str,
        family: str,
        players: int,
        tile_inventory_ref: dict[str, Any],
        modules: dict[str, Any],
        provenance: dict[str, Any] | None = None,
    ) -> None:
        from omi.io import encode_json

        data = {
            "id": id,
            "revision": revision,
            "family": family,
            "players": players,
            "tile_inventory_ref": tile_inventory_ref,
            "modules": modules,
            "provenance": {} if provenance is None else provenance,
        }
        encode_json(data, compact=True)
        players = native_integer(players)
        if any(not isinstance(value, str) or not value for value in (id, revision, family)):
            raise OMIError("rules.invalid_profile", "Rule profiles require nonempty identifiers")
        if isinstance(players, bool) or not isinstance(players, (int, float)) or players < 1:
            raise OMIError("rules.invalid_profile", "Rule profiles require a positive player count")
        if isinstance(players, float) and not float(players).is_integer():
            raise OMIError("rules.invalid_profile", "Rule player count must be an integer")
        _reference(tile_inventory_ref)
        if not isinstance(modules, dict) or not isinstance(data["provenance"], dict):
            raise OMIError("rules.invalid_profile", "Modules and provenance must be JSON objects")
        for module in modules.values():
            _shape(module, {"id", "revision", "parameters"})
            _reference({key: module[key] for key in ("id", "revision")})
            if not isinstance(module["parameters"], dict):
                raise OMIError("rules.invalid_profile", "Module parameters must be a JSON object")
        modules = copy.deepcopy(modules)
        for slot, module in modules.items():
            if slot == "match" and (module["id"], module["revision"]) == _MATCH:
                for key in ("starting_points", "target_points"):
                    if key in module["parameters"]:
                        module["parameters"][key] = native_integer(module["parameters"][key])
            if slot in _MODULES and (module["id"], module["revision"]) == _MODULES[slot]:
                for key, (kind, _choices) in _PARAMETERS[slot].items():
                    if kind is int and key in module["parameters"]:
                        module["parameters"][key] = native_integer(module["parameters"][key])
        for name, value in (
            ("id", id),
            ("revision", revision),
            ("family", family),
            ("players", players),
            ("_inventory", _freeze(tile_inventory_ref)),
            ("_modules", _freeze(modules)),
            ("_provenance", _freeze(data["provenance"])),
        ):
            object.__setattr__(self, name, value)

    @property
    def tile_inventory_ref(self) -> dict[str, Any]:
        return _thaw(self._inventory)

    @property
    def modules(self) -> dict[str, Any]:
        return _thaw(self._modules)

    @property
    def provenance(self) -> dict[str, Any]:
        return _thaw(self._provenance)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "revision": self.revision,
            "family": self.family,
            "players": self.players,
            "tile_inventory_ref": self.tile_inventory_ref,
            "modules": self.modules,
            "provenance": self.provenance,
        }

    def __deepcopy__(self, memo: dict[int, Any]) -> RuleProfile:
        copied = RuleProfile.from_dict(self.to_dict())
        memo[id(self)] = copied
        return copied

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RuleProfile:
        _shape(
            data,
            {"id", "revision", "family", "players", "tile_inventory_ref", "modules", "provenance"},
        )
        return cls(**data)

    @classmethod
    def load(cls, path: Path) -> RuleProfile:
        from omi.io import read_json

        return cls.from_dict(read_json(path))

    @classmethod
    def builtin(cls, name: str) -> RuleProfile:
        profiles = _profiles()
        if name not in profiles:
            name = next((key for key, data in profiles.items() if data["id"] == name), "")
        if name not in profiles:
            raise OMIError("rules.unknown_profile", "Unknown built-in rule profile")
        return cls.from_dict(copy.deepcopy(profiles[name]))


@lru_cache(maxsize=1)
def _profiles() -> dict[str, dict[str, Any]]:
    return {
        name: json.loads(
            files("omi.resources").joinpath(f"rules/native/{name}.json").read_text("utf-8")
        )
        for name in BUILTIN_PROFILES
    }


def legacy_profile() -> RuleProfile:
    return RuleProfile.builtin("riichi4-reference")


def load_inventory(ref: dict[str, Any]) -> dict[str, Any]:
    identity = _reference(ref)
    if identity not in _INVENTORIES:
        raise OMIError("rules.unknown_inventory", "Inventory is not in the trusted local registry")
    resource = files("omi.resources").joinpath("inventories", _INVENTORIES[identity])
    return json.loads(resource.read_text("utf-8"))


def _semantic(data: dict[str, Any]) -> str:
    return json.dumps(
        {key: value for key, value in data.items() if key != "provenance"},
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _configured_id(data: dict[str, Any]) -> str:
    snapshot = {**data, "id": "omi.riichi.configured"}
    return "omi.riichi.configured." + hashlib.sha256(_semantic(snapshot).encode()).hexdigest()


def _identity_issues(profile: RuleProfile) -> list[Issue]:
    if profile.id.startswith("omi.riichi.configured.") and profile.id != _configured_id(
        profile.to_dict()
    ):
        return [
            Issue(
                "rules.identity_conflict",
                "Configured profile identity does not match its settings",
                "/rules",
            )
        ]

    for builtin in _profiles().values():
        if (profile.id, profile.revision) == (builtin["id"], builtin["revision"]):
            if _semantic(profile.to_dict()) != _semantic(builtin):
                return [
                    Issue(
                        "rules.identity_conflict",
                        "Built-in identity has conflicting semantics",
                        "/rules",
                    )
                ]
    return []


def _module_issues(profile: RuleProfile, slot: str) -> list[Issue]:
    modules = profile.modules
    path = f"/rules/modules/{slot}"
    if slot not in modules:
        return [Issue("rules.missing_module", "Requested operation module is not defined", path)]
    module = modules[slot]
    identity = (module["id"], module["revision"])
    record = modules.get("record", {})
    v2 = (record.get("id"), record.get("revision")) == _RECORD_V2
    if slot == "match":
        if not v2 or identity != _MATCH or not _valid_match(module["parameters"], profile.players):
            return [Issue("rules.unsupported_parameters", "Invalid riichi match context", path)]
        return []
    if identity != _MODULES[slot] and not (slot == "record" and v2):
        return [Issue("rules.unsupported_module", "Unknown semantic module cannot execute", path)]
    parameters = module["parameters"]
    expected = _RECORD_PARAMETERS if slot == "record" and v2 else _PARAMETERS[slot]
    if set(parameters) != set(expected) or any(
        type(parameters[key]) is not kind or parameters[key] not in choices
        for key, (kind, choices) in expected.items()
        if key in parameters
    ):
        return [Issue("rules.unsupported_parameters", "Module parameters are not supported", path)]
    if profile.family != "riichi" or type(profile.players) is not int:
        return [
            Issue("rules.unsupported_profile", "Module requires supported riichi context", "/rules")
        ]
    identity = _reference(profile.tile_inventory_ref)
    four = identity == ("omi.tiles.riichi136.red3", "1") or (
        v2 and identity == ("omi.tiles.riichi136.plain", "1")
    )
    three = identity == ("omi.tiles.riichi108.red2", "1") or (
        v2 and identity == ("omi.tiles.riichi108.plain", "1")
    )
    if slot == "record":
        valid = (
            profile.players == 4
            and four
            and not parameters.get("rob_north")
            and parameters["chi_allowed"] is True
            and parameters["nuki"] == "none"
        ) or (
            profile.players == 3
            and three
            and parameters["chi_allowed"] is False
            and parameters["nuki"] == "north-own-draw"
        )
    else:
        valid = profile.players == 4 and four
        if identity == ("omi.tiles.riichi136.plain", "1") and parameters.get("aka_dora"):
            valid = False
    if not valid:
        return [
            Issue(
                "rules.unsupported_profile",
                "Module and inventory combination is unsupported",
                "/rules",
            )
        ]
    return []


def operation_issues(profile: RuleProfile, operation: str) -> list[Issue]:
    if operation not in _MODULES:
        return [Issue("rules.unsupported_operation", "Unknown rule operation")]
    issues = _identity_issues(profile)
    if issues:
        return issues
    try:
        load_inventory(profile.tile_inventory_ref)
    except OMIError:
        return [Issue("rules.unknown_inventory", "Unknown inventory cannot execute", "/rules")]
    if set(profile.modules) - set(_MODULES) - {"match"}:
        return [
            Issue(
                "rules.unsupported_module", "Unknown module slot cannot execute", "/rules/modules"
            )
        ]
    dependencies = set(profile.modules) | {operation}
    if operation == "settlement":
        dependencies.add("hand_value")
    for slot in sorted(dependencies):
        issues.extend(_module_issues(profile, slot))
    return issues


def resolve_module(profile: RuleProfile, operation: str) -> dict[str, Any]:
    issues = operation_issues(profile, operation)
    if issues:
        issue = issues[0]
        raise OMIError(issue.code, issue.message, issue.path)
    module = profile.modules[operation]
    return {
        **module,
        "family": profile.family,
        "players": profile.players,
        "tile_inventory_ref": profile.tile_inventory_ref,
        "tile_counts": load_inventory(profile.tile_inventory_ref)["symbol_counts"],
    }


def public_rule_context(profile: RuleProfile) -> dict[str, Any]:
    resolve_module(profile, "record")
    return {
        "family": profile.family,
        "players": profile.players,
        "tile_inventory_ref": profile.tile_inventory_ref,
        "modules": profile.modules,
    }


def riichi_rules(
    *,
    players: int = 4,
    red_fives: bool = True,
    scoring: bool | None = None,
    rob_added_kan: bool = True,
    dealer_first_discard: str = "actual",
    rob_north: bool = False,
    kan_dora: str = "immediate",
    hand: dict[str, Any] | None = None,
    match: dict[str, Any] | None = None,
) -> RuleProfile:
    """Compose a revision-2 riichi profile. Match declarations condition the actor."""
    if type(players) is not int or players not in (3, 4) or type(red_fives) is not bool:
        raise OMIError(
            "rules.unsupported_profile", "Choose three or four seats and a red-five policy"
        )
    if scoring is None:
        scoring = players == 4
    if (
        type(scoring) is not bool
        or (players == 3 and scoring)
        or (not scoring and hand is not None)
    ):
        raise OMIError("rules.unsupported_profile", "Hand overrides require four-player scoring")
    if hand is not None and not isinstance(hand, dict):
        raise OMIError("rules.unsupported_parameters", "Expected hand parameters")
    base = RuleProfile.builtin(f"riichi{players}-reference")
    modules = base.modules
    record = modules["record"]
    record["revision"] = "2"
    record["parameters"].update(
        dealer_first_discard=dealer_first_discard,
        rob_added_kan=rob_added_kan,
        rob_north=rob_north,
        kan_dora=kan_dora,
    )
    if not scoring:
        modules = {"record": record}
    else:
        modules["hand_value"]["parameters"]["aka_dora"] = red_fives
        modules["hand_value"]["parameters"].update(hand or {})
    if match is not None:
        modules["match"] = {"id": _MATCH[0], "revision": _MATCH[1], "parameters": match}
    inventory = base.tile_inventory_ref
    if not red_fives:
        inventory["id"] = (
            "omi.tiles.riichi136.plain" if players == 4 else "omi.tiles.riichi108.plain"
        )
    profile = RuleProfile("omi.riichi.configured", "1", "riichi", players, inventory, modules)
    resolve_module(profile, "record")
    data = profile.to_dict()
    # Names identify resolved settings without involving provenance in model input.
    data["id"] = _configured_id(data)
    return RuleProfile.from_dict(data)
