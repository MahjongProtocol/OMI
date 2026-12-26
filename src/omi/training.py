"""Compact offline interchange and explicitly separate privileged supervision."""

from __future__ import annotations

import json
from collections.abc import Iterator
from copy import deepcopy
from typing import Any

from omi.decisions import _check_learning_profiles, _index, _outcomes, _row, _validator
from omi.objective import Objective
from omi.observation import _visible_entry
from omi.replay import _frames, _preflight
from omi.rules import legacy_profile, resolve_module
from omi.shapes import _complete, _inventory
from omi.tiles import tile_kind, tiles_34
from omi.types import NativeRecord, OMIError, Record

FORECAST = "learning.forecast.experimental.v1"
BRANCHES = "learning.branches.experimental.v1"
_FACES = tuple(f"{k}{s}" for s in "mps" for k in range(1, 10)) + tuple("ESWNPFC")


def _require(ok: bool) -> None:
    if not ok:
        raise OMIError("learning.estimates", "Invalid or unbound estimate evidence")


def _token(item: Any) -> str:
    return json.dumps(item, sort_keys=True, separators=(",", ":"))


def _attach_estimates(
    record: Record | NativeRecord,
    positions: dict[str, int],
    slots: dict[int, dict[int, dict[str, Any]]],
) -> None:
    seen = set()
    for item in record.analyses:
        kind = item.get("type")
        if kind not in (FORECAST, BRANCHES):
            continue
        _require(_validator("forecast" if kind == FORECAST else "branches").is_valid(item))
        i = positions[item["event_ref"]]
        actor = item["actor"]
        _require(type(actor) is int and actor in slots.get(i, {}))
        slot = slots[i][actor]
        evidence = slot.get("evidence", {}).get("value", {})
        options = {_token(a) for a in evidence.get("candidates", {}).get("value", [])}
        _require(type(item["scale"]) is int)
        if "objective" in item:
            objective = Objective.from_dict(item["objective"])
            _require(len(objective.rank_pt) == record.rules.players)
        if kind == BRANCHES:
            entries = item["entries"]
            _require(
                len(entries) == len(options) and {_token(e["action"]) for e in entries} == options
            )
            _require(all(type(e["amount"]) is int for e in entries))
            key = _token({k: v for k, v in item.items() if k not in ("scale", "id", "entries")})
            field = "branches"
        else:
            target = item["target"]
            metric = item["metric"]
            _require(type(target) is int and 0 <= target < record.rules.players)
            _require(("tile" in item) == (metric in ("winning_tile", "concealed_count")))
            _require(("concept_id" in item) == (metric == "award"))
            if "action" in item:
                _require(_token(item["action"]) in options)
            capacity = 0
            if "tile" in item:
                profile = record.rules if isinstance(record, NativeRecord) else legacy_profile()
                capacity = resolve_module(profile, "record")["tile_counts"].get(item["tile"], 0)
                _require(capacity > 0)
            if "concept_id" in item:
                from omi.catalog import award_concept

                award_concept(item["concept_id"])
            dist = item["distribution"]
            bin_type = str if metric == "next_action" else int
            _require(
                all(
                    type(pair["amount"]) is int and type(pair["value"]) is bin_type for pair in dist
                )
            )
            values = {pair["value"] for pair in dist}
            _require(
                len(values) == len(dist) and sum(pair["amount"] for pair in dist) == item["scale"]
            )
            if metric in ("tenpai", "winning_tile", "win", "deal_in", "award"):
                _require(values <= {0, 1})
            elif metric == "concealed_count":
                _require(0 <= min(values) <= max(values) <= capacity)
            elif metric == "final_rank":
                _require(1 <= min(values) <= max(values) <= record.rules.players)
            elif metric not in ("final_score", "next_action"):
                _require(min(values) >= 0)
            key = _token({k: v for k, v in item.items() if k not in ("scale", "distribution")})
            field = "forecasts"
        _require(key not in seen)
        seen.add(key)
        slot.setdefault(field, []).append(deepcopy(item))


def training_bundle(
    record: Record | NativeRecord, *, objective: Objective | None = None
) -> dict[str, Any]:
    """Keep streams per seat once, with a separate offline index of decisions and results."""
    r = _preflight(record)
    _check_learning_profiles(r)
    if objective is not None and (
        type(objective) is not Objective or len(objective.rank_pt) != r.rules.players
    ):
        raise OMIError("objective.invalid", "Objective does not match table")
    slots = _index(r)
    streams: list[list[dict[str, Any]]] = [[] for _ in range(r.rules.players)]
    decisions = []
    for i, frame in enumerate(_frames(r, validated=True)):
        for actor, stream in enumerate(streams):
            stream.append(_visible_entry(frame, actor))
        for actor, slot in sorted(slots.get(i, {}).items()):
            decisions.append(_row(r, i, actor, slot, frame, False))
    return {
        "profile": "learning.seat-streams.experimental.v1",
        "record_ref": r.record_id,
        "objective": objective.to_dict() if objective else {"state": "missing"},
        "streams": streams,
        "decisions": decisions,
        "outcomes": list(_outcomes(r)),
    }


def _structural_waits(
    hand: list[str], melds: list[dict[str, Any]], inventory: list[int]
) -> list[str] | None:
    if len(hand) != 13 - 3 * len(melds):
        return None
    counts = tiles_34(hand)
    fixed = tiles_34(tile for m in melds for tile in m["tiles"])
    waits = []
    for k, limit in enumerate(inventory):
        if counts[k] + fixed[k] < limit:
            counts[k] += 1
            if _complete(counts, len(melds)):
                waits.append(_FACES[k])
            counts[k] -= 1
    return waits


def iter_teacher_targets(record: Record | NativeRecord, actor: int) -> Iterator[dict[str, Any]]:
    """Privileged offline labels only. Never feed this iterator to the acting policy."""
    if type(actor) is not int or not 0 <= actor < record.rules.players:
        raise OMIError("invalid_player", "Expected a seat")
    r = _preflight(record)
    _check_learning_profiles(r)
    slots = _index(r)
    inventory = _inventory(r)
    for i, frame in enumerate(_frames(r, validated=True)):
        if actor not in slots.get(i, {}):
            continue
        targets = []
        for seat, hand in enumerate(frame.hands):
            if seat == actor:
                targets.append({"state": "not_applicable"})
                continue
            target: dict[str, Any] = {
                k: {"state": "missing"} for k in ("concealed", "structural_waits", "tenpai")
            }
            if hand is not None and "?" not in hand:
                target["concealed"] = {"state": "known", "value": sorted(hand)}
                waits = _structural_waits(hand, frame.melds[seat], inventory)
                if waits is not None:
                    target["structural_waits"] = {"state": "known", "value": waits}
                    target["tenpai"] = {"state": "known", "value": bool(waits)}
            targets.append(target)
        yield {
            "profile": "learning.privileged-teacher.experimental.v1",
            "actor": actor,
            "event_ref": r.events[i].event_id,
            "revision": frame.visible_revisions[actor],
            "opponents": targets,
        }


def hand_features(view: dict[str, Any], *, discard: str | None = None) -> dict[str, Any]:
    """Structural distances and unseen improving copies from one conservative view only."""
    from importlib.metadata import PackageNotFoundError, version

    from omi.observation import NATIVE_PROFILES, OBSERVATION_PROFILE

    try:
        if version("mahjong") != "2.0.0":
            raise OMIError("unsupported_provider_version", "Expected mahjong 2.0.0")
        from mahjong.shanten import Shanten
    except (ImportError, PackageNotFoundError) as exc:
        raise OMIError(
            "dependency_missing", "Install the optional scoring extra for shanten"
        ) from exc

    def tile_value(wrapper: Any) -> str:
        if not isinstance(wrapper, dict) or wrapper.get("state") != "known":
            raise OMIError("features.missing", "Tile evidence is incomplete")
        value = wrapper.get("value")
        if not isinstance(value, str):
            raise OMIError("features.missing", "Expected a known tile")
        tile_kind(value)
        return value

    try:
        n = view.get("players", 4)
        player = view["player"]
        if type(n) is not int or n not in (3, 4) or type(player) is not int or not 0 <= player < n:
            raise OMIError("invalid_player", "Expected a seat in the projected table")
        if not (
            view["profile"] == NATIVE_PROFILES[n]
            or (n == 4 and view["profile"] == OBSERVATION_PROFILE)
        ):
            raise OMIError("features.view", "Unsupported view")
        own = view["hands"][player]
        if own.get("state") != "known":
            raise OMIError("features.missing", "Missing own hand")
        hand = [tile_value(t) for t in own["value"]]
        seen = list(hand)
        if discard is not None:
            if discard not in hand:
                raise OMIError("features.discard", "Discard absent from hand")
            hand.remove(discard)
        meld_count = len(view["melds"][player])
        if len(hand) != 13 - 3 * meld_count:
            raise OMIError("features.shape", "Supply a thirteen-tile equivalent after any discard")
        for river in view["rivers"]:
            seen.extend(tile_value(t["tile"]) for t in river if not t["called"])
        for melds in view["melds"]:
            for m in melds:
                if m["type"] == "closed_kan":
                    seen.extend([tile_value(m["kind"])] * 4)
                else:
                    seen.extend(tile_value(t) for t in m["tiles"])
        for stack in view.get("nuki", []):
            seen.extend(tile_value(t["tile"]) for t in stack)
        seen.extend(tile_value(t) for t in view["indicators"])
    except (TypeError, IndexError, KeyError, AttributeError) as exc:
        raise OMIError("features.view", "Malformed conservative view") from exc
    counts = tiles_34(hand)
    visible = tiles_34(seen)
    regular = Shanten.calculate_shanten_for_regular_hand(counts)
    pairs = Shanten.calculate_shanten_for_chiitoitsu_hand(counts) if not meld_count else None
    orphans = Shanten.calculate_shanten_for_kokushi_hand(counts) if not meld_count else None
    minimum = min(x for x in (regular, pairs, orphans) if x is not None)
    improving = {}
    for k, face in enumerate(_FACES):
        if visible[k] == 4 or (n == 3 and 1 <= k <= 7):
            continue
        counts[k] += 1
        if Shanten.calculate_shanten(counts, not meld_count, not meld_count) < minimum:
            improving[face] = 4 - visible[k]
        counts[k] -= 1
    return {
        "regular": regular,
        "seven_pairs": pairs if pairs is not None else {"state": "not_applicable"},
        "orphans": orphans if orphans is not None else {"state": "not_applicable"},
        "minimum": minimum,
        "improving": improving,
        "unseen_count": sum(improving.values()),
    }
