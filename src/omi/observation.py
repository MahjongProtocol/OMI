"""Conservative, causal riichi player views constructed through a field allowlist."""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

from omi.rules import RuleProfile, public_rule_context
from omi.tiles import normalize_tile, parse_tile
from omi.types import NativeRecord, OMIError, Record

OBSERVATION_PROFILE = "riichi4.conservative-player-view.v1"
NATIVE_PROFILES = {
    3: "riichi3.conservative-player-view.v1",
    4: "riichi4.conservative-player-view.v2",
}
HISTORY_LIMIT = 128
_PHASES = (
    "initial",
    "game_started",
    "awaiting_draw",
    "awaiting_discard",
    "settlement",
    "between_hands",
    "game_ended",
)


class FrameView(Protocol):
    """Only the replay fields the projection is permitted to read."""

    hands: list[list[str] | None]
    rivers: list[list[dict[str, Any]]]
    melds: list[list[dict[str, Any]]]
    scores: list[int] | None
    riichi_sticks: int | None
    indicators: list[str]
    phase: str
    current_actor: int | None
    last_draw: dict[str, Any] | None
    last_discard: dict[str, Any] | None
    riichi_declared: list[bool]
    riichi_accepted: list[bool]
    round_wind: str | None
    hand_number: int | None
    dealer: int | None
    honba: int | None
    visible_revisions: list[int]
    visible_history: list[list[dict[str, Any]]]


@dataclass(frozen=True)
class Observation:
    """Detached actor input; serializing it never aliases a replay frame."""

    _data: dict[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "_data", copy.deepcopy(self._data))

    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(self._data)


def _player(player: Any, players: int = 4) -> int:
    if type(players) is not int or players not in (3, 4):
        raise OMIError("invalid_observation", "Unsupported player count")
    if type(player) is not int or not 0 <= player < players:
        raise OMIError("invalid_player", "Player must be an integer seat in the declared table")
    return player


def _integer(value: Any) -> int:
    if type(value) is not int:
        raise OMIError("invalid_observation", "Expected an integer in a public view")
    return value


def _check_seats(values: Any, players: int) -> list[Any]:
    if not isinstance(values, list) or len(values) != players:
        raise OMIError("invalid_observation", "Public vector must match the declared player count")
    return values


def _vector(values: Any, players: int) -> list[int]:
    _check_seats(values, players)
    return [_integer(value) for value in values]


def _boolean(value: Any) -> bool:
    if type(value) is not bool:
        raise OMIError("invalid_observation", "Expected a boolean in a public view")
    return value


def _scores(values: list[int] | None, players: int) -> dict[str, Any]:
    if values is None:
        return {"state": "missing"}
    return {"state": "known", "value": _vector(values, players)}


def _metadata(value: Any, value_type: type, *, missing: str = "missing") -> dict[str, Any]:
    if isinstance(value, dict):
        state = value.get("state")
        if state in ("missing", "hidden", "not_applicable"):
            return {"state": state}
        if state != "known":
            raise OMIError("invalid_observation", "Invalid knowledge state")
        value = value.get("value")
    if value is None:
        return {"state": missing}
    if type(value) is not value_type:
        raise OMIError("invalid_observation", "Invalid public metadata value")
    return {"state": "known", "value": value}


def _seat(value: Any, players: int, *, missing: str = "missing") -> dict[str, Any]:
    result = _metadata(value, int, missing=missing)
    if result["state"] == "known":
        _player(result["value"], players)
    return result


def _wind(value: Any) -> dict[str, Any]:
    result = _metadata(value, str)
    if result["state"] == "known" and result["value"] not in ("E", "S", "W", "N"):
        raise OMIError("invalid_observation", "Invalid round wind")
    return result


def _tile(value: Any, *, hidden: bool = False) -> dict[str, Any]:
    if hidden:
        return {"state": "hidden"}
    if isinstance(value, dict):
        state = value.get("state")
        if state in ("missing", "hidden", "not_applicable"):
            return {"state": state}
        if state != "known":
            raise OMIError("invalid_observation", "Invalid tile knowledge state")
        value = value.get("value")
    if value is None or value == "?":
        return {"state": "missing"}
    if not isinstance(value, str):
        raise OMIError("invalid_observation", "Expected a tile symbol in a public view")
    parse_tile(value)
    return {"state": "known", "value": value}


def _tiles(values: Any) -> list[dict[str, Any]]:
    if not isinstance(values, list):
        raise OMIError("invalid_observation", "Expected tile slots in a public view")
    return [_tile(value) for value in values]


def _kan_kind(data: dict[str, Any]) -> dict[str, Any]:
    if "kind" in data:
        kind = _tile(data["kind"])
        if kind["state"] == "known":
            kind["value"] = normalize_tile(kind["value"])
        return kind
    # An ankan's kind is public, while its red composition is deliberately absent.
    values = data.get("consumed", data.get("tiles", []))
    known = [tile["value"] for tile in _tiles(values) if tile["state"] == "known"]
    kinds = {normalize_tile(tile) for tile in known}
    if len(kinds) == 1:
        return {"state": "known", "value": kinds.pop()}
    if len(kinds) > 1:
        raise OMIError("invalid_observation", "Concealed kan has conflicting tile kinds")
    return {"state": "missing"}


def _call(event_type: str, data: dict[str, Any], players: int = 4) -> dict[str, Any]:
    if event_type == "chi" and players == 3:
        raise OMIError("unsupported_observation_event", "Chi is not in this three-player view")
    result: dict[str, Any] = {"type": event_type, "actor": _player(data.get("actor"), players)}
    if event_type == "closed_kan":
        result.update(kind=_kan_kind(data), count=4)
        return result
    if "target" in data:
        result["target"] = _player(data["target"], players)
    if "tile" in data:
        result["tile"] = _tile(data["tile"])
    if "consumed" in data:
        result["consumed"] = _tiles(data["consumed"])
    return result


def _nuki(data: dict[str, Any], players: int) -> dict[str, Any]:
    if players != 3:
        raise OMIError("unsupported_observation_event", "Nuki is not in this four-player view")
    tile = _tile(data.get("tile"))
    if tile != {"state": "known", "value": "N"}:
        raise OMIError("invalid_observation", "North extraction must expose a known North")
    return {"actor": _player(data.get("actor"), players), "tile": tile}


def project_history(
    event_type: str,
    data: dict[str, Any],
    player: int,
    *,
    players: int = 4,
) -> dict[str, Any]:
    """Project one causal event, accepting raw data or an already projected entry.

    Archive payloads, identifiers, source results, and unexposed ura never enter
    the returned value. Reapplying this function preserves the same safe entry.
    """
    _player(player, players)
    if event_type in ("start_game", "end_hand", "end_game"):
        return {"type": event_type}
    if event_type == "start_hand":
        result: dict[str, Any] = {"type": event_type}
        if "round_wind" in data:
            result["round_wind"] = _wind(data["round_wind"])
        for key in ("hand_number", "honba", "riichi_sticks"):
            if key in data:
                result[key] = _metadata(data[key], int)
        if "dealer" in data:
            result["dealer"] = _seat(data["dealer"], players)
        if "scores" in data:
            result["scores"] = _vector(data["scores"], players)
        if "dora_indicator" in data:
            result["dora_indicator"] = _tile(data["dora_indicator"])
        return result
    if event_type in ("draw", "discard"):
        actor = _player(data.get("actor"), players)
        result = {
            "type": event_type,
            "actor": actor,
            "tile": _tile(data.get("tile"), hidden=event_type == "draw" and actor != player),
        }
        if event_type == "discard":
            result["tsumogiri"] = _boolean(data.get("tsumogiri"))
        return result
    if event_type in ("chi", "pon", "open_kan", "closed_kan", "added_kan"):
        return _call(event_type, data, players)
    if event_type == "nuki":
        return {"type": "nuki", **_nuki(data, players)}
    if event_type in ("riichi_declared", "riichi_accepted"):
        result = {"type": event_type, "actor": _player(data.get("actor"), players)}
        if event_type == "riichi_accepted":
            for key in ("scores", "deltas"):
                if key in data:
                    result[key] = _vector(data[key], players)
        return result
    if event_type == "dora":
        return {"type": event_type, "tile": _tile(data.get("tile"))}
    if event_type in ("win", "draw_end"):
        result = {"type": event_type}
        if event_type == "win":
            result["actor"] = _player(data.get("actor"), players)
            result["target"] = _player(data.get("target"), players)
            if "tile" in data:
                result["tile"] = _tile(data["tile"])
        for key in ("scores", "deltas"):
            if key in data:
                result[key] = _vector(data[key], players)
        return result
    raise OMIError("unsupported_observation_event", "Unsupported observation event")


def _river(entry: dict[str, Any], players: int = 4) -> dict[str, Any]:
    return {
        "actor": _player(entry.get("actor"), players),
        "tile": _tile(entry.get("tile")),
        "tsumogiri": _boolean(entry.get("tsumogiri")),
        "called": _boolean(entry.get("called", False)),
    }


def _meld(entry: dict[str, Any], players: int = 4) -> dict[str, Any]:
    event_type = entry.get("type")
    if event_type not in ("chi", "pon", "open_kan", "closed_kan", "added_kan"):
        raise OMIError("unsupported_observation_event", "Unsupported observation meld")
    result = _call(event_type, entry, players)
    if event_type != "closed_kan" and "tiles" in entry:
        result["tiles"] = _tiles(entry["tiles"])
    return result


def _last_action(
    action: dict[str, Any] | None,
    player: int,
    *,
    draw: bool,
    players: int = 4,
) -> dict[str, Any]:
    if action is None:
        return {"state": "not_applicable"}
    actor = _player(action.get("actor"), players)
    result: dict[str, Any] = {
        "actor": actor,
        "tile": _tile(action.get("tile"), hidden=draw and actor != player),
    }
    if not draw:
        result["tsumogiri"] = _boolean(action.get("tsumogiri"))
    return {"state": "known", "value": result}


@lru_cache(maxsize=32)
def _resolved_rules(snapshot: str) -> str:
    # Cache only verified, immutable public semantics across decisions, never frame identities.
    profile = RuleProfile(id="omi.observation", revision="1", **json.loads(snapshot))
    return json.dumps(public_rule_context(profile), sort_keys=True)


def _public_rules(context: Any, players: int) -> dict[str, Any]:
    # Frames are mutable. Drop descriptive fields, but resolve every slot and parameter.
    try:
        inventory = context["tile_inventory_ref"]
        snapshot = {
            "family": context["family"],
            "players": context["players"],
            "tile_inventory_ref": {key: inventory[key] for key in ("id", "revision")},
            "modules": {
                slot: {key: module[key] for key in ("id", "revision", "parameters")}
                for slot, module in context["modules"].items()
            },
        }
        key = json.dumps(snapshot, allow_nan=False, sort_keys=True)
    except (KeyError, TypeError, AttributeError, RecursionError, ValueError) as exc:
        raise OMIError("invalid_observation", "Malformed public rule context") from exc
    if snapshot["players"] != players:
        raise OMIError("invalid_observation", "Rule context conflicts with the table size")
    return json.loads(_resolved_rules(key))


def project(frame: FrameView, player: int) -> dict[str, Any]:
    """Return only the allowlisted current view, without revision or history."""
    players = getattr(frame, "players", 4)
    _player(player, players)
    rules = getattr(frame, "public_rules", None)
    if players == 3 and rules is None:
        raise OMIError("invalid_observation", "Three-player views require public rules")
    if frame.phase not in _PHASES and not (rules is None and frame.phase == "await_discard"):
        raise OMIError("invalid_observation", "Unsupported public phase")
    for vector in (
        frame.hands,
        frame.rivers,
        frame.melds,
        frame.riichi_declared,
        frame.riichi_accepted,
    ):
        _check_seats(vector, players)
    hands: list[dict[str, Any]] = []
    for seat, hand in enumerate(frame.hands):
        if seat != player:
            hands.append({"state": "hidden"})
        elif hand is None:
            hands.append({"state": "missing"})
        else:
            hands.append({"state": "known", "value": _tiles(hand)})
    view: dict[str, Any] = {
        "profile": OBSERVATION_PROFILE if rules is None else NATIVE_PROFILES[players],
        "player": player,
        "hands": hands,
        "rivers": [[_river(entry, players) for entry in river] for river in frame.rivers],
        "melds": [[_meld(entry, players) for entry in melds] for melds in frame.melds],
        "scores": _scores(frame.scores, players),
        "riichi_sticks": _metadata(frame.riichi_sticks, int),
        "indicators": _tiles(frame.indicators),
        "phase": frame.phase,
        "current_actor": _seat(frame.current_actor, players, missing="not_applicable"),
        "last_draw": _last_action(frame.last_draw, player, draw=True, players=players),
        "last_discard": _last_action(frame.last_discard, player, draw=False, players=players),
        "riichi_declared": [_boolean(value) for value in frame.riichi_declared],
        "riichi_accepted": [_boolean(value) for value in frame.riichi_accepted],
        "round_wind": _wind(frame.round_wind),
        "hand_number": _metadata(frame.hand_number, int),
        "dealer": _seat(frame.dealer, players),
        "honba": _metadata(frame.honba, int),
    }
    if rules is not None:
        view["players"] = players
        view["public_rules"] = _public_rules(rules, players)
        nuki = _check_seats(getattr(frame, "nuki", None), players)
        if players == 3:
            extractions = [[_nuki(entry, players) for entry in entries] for entries in nuki]
            for seat, entries in enumerate(extractions):
                if any(entry["actor"] != seat for entry in entries):
                    raise OMIError("invalid_observation", "North extraction seat mismatch")
            view["nuki"] = extractions
        elif any(nuki):
            raise OMIError("unsupported_observation_event", "Nuki is not in this four-player view")
    return view


def observe(frame: FrameView, player: int) -> Observation:
    """Return a detached current view with its per-player causal history."""
    view = project(frame, player)
    players = view.get("players", 4)
    _check_seats(frame.visible_revisions, players)
    _check_seats(frame.visible_history, players)
    revision = _integer(frame.visible_revisions[player])
    if revision < 0:
        raise OMIError("invalid_observation", "Visible revision cannot be negative")
    view["revision"] = revision
    view["history_limit"] = HISTORY_LIMIT
    view["history_scope"] = "recent-visible-events"
    view["history"] = [
        project_history(entry["type"], entry, player, players=players)
        for entry in frame.visible_history[player][-HISTORY_LIMIT:]
    ]
    return Observation(view)


def iter_visible_events(record: Record | NativeRecord, player: int) -> Iterator[dict[str, Any]]:
    """Stream detached, after-event actor facts across all hands of one checked record.

    Use only strictly earlier rows to predict a choice. EOF alone is not a game result.
    """
    from omi.replay import _checked_frames

    _player(player, record.rules.players)
    for frame in _checked_frames(record):
        yield _visible_entry(frame, player)


def _visible_entry(frame: FrameView, player: int) -> dict[str, Any]:
    entry = frame.visible_history[player][-1]
    kind = entry["type"]
    row: dict[str, Any] = {
        "revision": frame.visible_revisions[player],
        "event": project_history(kind, entry, player, players=getattr(frame, "players", 4)),
    }
    if kind == "start_game":
        row["context"] = project(frame, player)
    elif kind == "start_hand":
        row["own_hand"] = project(frame, player)["hands"][player]
    return row
