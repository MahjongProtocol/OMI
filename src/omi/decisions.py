"""Offline action evidence and balance labels. Only observation is actor input."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from copy import deepcopy
from functools import lru_cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator

from omi.io import SAFE_INTEGER_MAX
from omi.observation import observe
from omi.replay import Frame, _frames, _preflight
from omi.rules import legacy_profile, resolve_module
from omi.tiles import tile_kind
from omi.types import Event, Issue, NativeRecord, OMIError, Record, ValidationReport

PROFILE = "learning.decision.experimental.v1"
OUTCOME_PROFILE = "learning.outcome.experimental.v1"
PREDICTION_PROFILE = "learning.prediction.experimental.v1"
CONDITIONED_PREDICTION = "learning.prediction.experimental.v2"
_CALLS = {"chi", "pon", "open_kan"}
_OWN = {"discard", "closed_kan", "added_kan", "nuki", "riichi_declared"}
_ACTIONS = _CALLS | _OWN | {"win"}


def _knowledge(value: Any) -> dict[str, Any]:
    return {"state": "missing"} if value is None else {"state": "known", "value": value}


@lru_cache(maxsize=6)
def _validator(name: str) -> Draft202012Validator:
    resource = files("omi.resources").joinpath("nativeSchemas", f"{name}.schema.json")
    return Draft202012Validator(json.loads(resource.read_text("utf-8")))


def _action(event: Event) -> dict[str, Any]:
    action: dict[str, Any] = {"type": event.type}
    if event.type == "discard":
        action["tsumogiri"] = event.data["tsumogiri"]
    if event.type in {"discard", "added_kan"}:
        action["tile"] = event.data["tile"]
    if event.type in _CALLS | {"closed_kan"}:
        action["consumed"] = sorted(event.data["consumed"])
    return action


def _require(valid: bool) -> None:
    if not valid:
        raise OMIError("decision.conflict", "Inconsistent or unsupported decision evidence")


def _check_option(
    frame: Frame, actor: int, action: dict[str, Any], inventory: dict[str, int]
) -> None:
    """Check offered tiles against the decision prefix, never a future outcome."""
    kind = action["type"]
    consumed = action.get("consumed", [])
    _require(consumed == sorted(consumed))
    required = list(consumed)
    if "tile" in action:
        required.append(action["tile"])
    if kind == "nuki":
        required.append("N")
        _require(frame.players == 3)
    _require(all(tile in inventory for tile in required))
    hand = frame.hands[actor]
    draw = frame.last_draw
    if kind == "discard":
        if frame.origin_masked(actor):
            _require(not action["tsumogiri"])
        elif action["tsumogiri"]:
            _require(draw is not None and draw["tile"] in {"?", action["tile"]})
            return
        _require(not frame.riichi_accepted[actor])
        if draw is not None and not frame.origin_masked(actor):
            if hand is not None:
                hand = hand[:-1]
            if draw["tile"] == action["tile"]:
                _require(inventory[action["tile"]] > 1)
    elif kind == "added_kan":
        _require(
            any(
                m["type"] == "pon" and tile_kind(m["tile"]) == tile_kind(action["tile"])
                for m in frame.melds[actor]
            )
        )
    elif kind == "riichi_declared":
        _require(not frame.riichi_declared[actor])
        _require(all(m["type"] == "closed_kan" for m in frame.melds[actor]))
    elif kind == "abort_nine":
        _require(not frame.rivers[actor] and not any(frame.melds) and not any(frame.nuki))
        if hand is not None:
            kinds = {tile_kind(t) for t in hand if t != "?"}
            _require(sum(k >= 27 or k % 9 in {0, 8} for k in kinds) + hand.count("?") >= 9)
    elif kind in _CALLS or kind == "closed_kan":
        group = list(required)
        if kind in _CALLS:
            last = frame.last_discard
            assert last is not None
            _require(not frame.riichi_declared[actor])
            group.append(last["tile"])
            if kind == "chi":
                _require(frame.players == 4 and actor == (last["actor"] + 1) % 4)
        _require(not (Counter(group) - Counter(inventory)))
        kinds_sorted = sorted(tile_kind(t) for t in group)
        if kind == "chi":
            low = kinds_sorted[0]
            _require(low < 27 and low % 9 <= 6 and kinds_sorted == [low, low + 1, low + 2])
        else:
            _require(len(set(kinds_sorted)) == 1)
    if hand is not None:
        _require((Counter(required) - Counter(hand)).total() <= hand.count("?"))


def _check(
    item: dict[str, Any],
    anchor: Event,
    commit: dict[str, Any] | None,
    frame: Frame,
    inventory: dict[str, int],
) -> None:
    actor = item["actor"]
    _require(type(actor) is int and 0 <= actor < frame.players)
    reaction = anchor.type in ("discard", "added_kan", "nuki")
    if reaction:
        _require(actor != anchor.data["actor"])
        allowed = {"pass", "win"}
        if anchor.type == "discard":
            allowed |= _CALLS
        else:
            _require(frame.claim_tile is not None)
    else:
        _require(anchor.type in {"draw", "riichi_declared", "chi", "pon", "dora"})
        _require(frame.phase == "awaiting_discard" and frame.current_actor == actor)
        allowed = {"discard"}
        if frame.last_draw and not (
            frame.riichi_declared[actor] and not frame.riichi_accepted[actor]
        ):
            allowed = _OWN | {"win", "abort_nine"}
    options = item["candidates"].get("value")
    choice = item["response"].get("value")
    outcome = item["resolution"]
    for action in options or []:
        _require(action["type"] in allowed)
        _check_option(frame, actor, action, inventory)
    if choice and outcome != "rejected" and options is None:
        _require(choice["type"] in allowed)
        _check_option(frame, actor, choice, inventory)
    if options is not None:
        _require((options == []) == (outcome == "unavailable"))
        if choice and outcome != "rejected":
            _require(choice in options)
        if commit:
            _require(commit in options)
    if outcome == "applied":
        _require(commit is not None and choice == commit)
    elif outcome == "passed":
        _require(commit is None and choice == {"type": "pass"})
    elif outcome == "preempted":
        _require(reaction and commit is None and choice is not None and choice["type"] != "pass")
    elif outcome == "unavailable":
        _require(commit is None and choice is None and options == [])
    elif outcome == "timeout":
        _require(choice is None)
    elif outcome == "unresolved":
        _require(commit is None)


def _prediction_key(item: dict[str, Any], players: int) -> tuple[Any, ...]:
    from omi.objective import Objective

    conditioned = item["type"] == CONDITIONED_PREDICTION
    if not _validator("prediction-v2" if conditioned else "prediction").is_valid(item):
        raise OMIError("prediction.conflict", "Invalid model estimate")
    objective = item.get("objective")
    if conditioned:
        goal = Objective.from_dict(item["objective"])
        if len(goal.rank_pt) != players:
            raise OMIError("prediction.conflict", "Objective does not match table")
        objective = goal.ref
    amounts = [e["amount"] for e in item["entries"]]
    if (
        type(item["actor"]) is not int
        or type(item["scale"]) is not int
        or not all(type(v) is int for v in amounts)
        or (
            item["metric"] == "selection_probability"
            and (min(amounts) < 0 or sum(amounts) != item["scale"])
        )
    ):
        raise OMIError("prediction.conflict", "Invalid model amounts or distribution")
    return (
        item["event_ref"],
        item["actor"],
        item["metric"],
        item["perspective"],
        item.get("unit"),
        item.get("horizon"),
        json.dumps(item["model_ref"], sort_keys=True),
        json.dumps(objective, sort_keys=True),
    )


def _attach_predictions(
    record: Record | NativeRecord,
    positions: dict[str, int],
    slots: dict[int, dict[int, dict[str, Any]]],
) -> None:
    def require(ok: bool) -> None:
        if not ok:
            raise OMIError("prediction.conflict", "Invalid or unbound model estimate")

    seen = set()
    for item in record.analyses:
        if item.get("type") not in (PREDICTION_PROFILE, CONDITIONED_PREDICTION):
            continue
        key = _prediction_key(item, record.rules.players)
        actor = item["actor"]
        require(key not in seen)
        seen.add(key)
        slot = slots.get(positions[item["event_ref"]], {}).get(actor, {})
        options = slot.get("evidence", {}).get("value", {}).get("candidates", {}).get("value", [])
        # Match exact actions, not candidate order or Python's int/bool equivalence.
        expected = Counter(json.dumps(a, sort_keys=True) for a in options)
        provided = Counter(json.dumps(e["action"], sort_keys=True) for e in item["entries"])
        require(expected == provided)
        slot.setdefault("predictions", []).append(deepcopy(item))


def _index(record: Record | NativeRecord) -> dict[int, dict[int, dict[str, Any]]]:
    # Every winner of the same discard sees the same pre-settlement boundary.
    slots: dict[int, dict[int, dict[str, Any]]] = defaultdict(dict)
    positions = {event.event_id: i for i, event in enumerate(record.events)}
    delayed = (
        isinstance(record, NativeRecord)
        and record.rules.modules["record"]["parameters"].get("kan_dora") == "delayed_open"
    )
    claim_anchor = -1
    for i, event in enumerate(record.events):
        if event.type not in _ACTIONS:
            continue
        actor = event.data["actor"]
        claim = event.type in _CALLS or (event.type == "win" and actor != event.data["target"])
        boundary = claim_anchor if claim else i - 1
        # In delayed-reveal logs the engine emits a marker on submission,
        # before the committed discard. It was absent from the actor's prompt.
        if delayed and event.type == "discard" and record.events[boundary].type == "dora":
            while boundary > 0 and record.events[boundary].type == "dora":
                boundary -= 1
            _require(record.events[boundary].type == "draw")
        _require(boundary >= 0 and actor not in slots[boundary])
        slots[boundary][actor] = {"commit_ref": event.event_id, "action": _action(event)}
        if event.type in ("discard", "added_kan", "nuki"):
            claim_anchor = i

    evidence: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item in record.analyses:
        if item.get("type") == PROFILE:
            _require(_validator("decision").is_valid(item))
            evidence[positions[item["event_ref"]]].append(item)
    if evidence:
        profile = record.rules if isinstance(record, NativeRecord) else legacy_profile()
        inventory = resolve_module(profile, "record")["tile_counts"]
        for i, frame in enumerate(_frames(record, validated=True)):
            for item in evidence.get(i, []):
                slot = slots[i].setdefault(item["actor"], {})
                _require("evidence" not in slot)
                # A draw_end by itself does not identify a voluntary abort.
                if item["resolution"] == "applied" and item["response"].get("value") == {
                    "type": "abort_nine"
                }:
                    _require(i + 1 < len(record.events) and record.events[i + 1].type == "draw_end")
                    slot.update(
                        commit_ref=record.events[i + 1].event_id, action={"type": "abort_nine"}
                    )
                _check(item, record.events[i], slot.get("action"), frame, inventory)
                slot["evidence"] = _knowledge(
                    {
                        key: deepcopy(item[key])
                        for key in ("basis", "resolution", "response", "candidates")
                    }
                )

    from omi.training import _attach_estimates

    _attach_predictions(record, positions, slots)
    _attach_estimates(record, positions, slots)
    upcoming: dict[int, str] = {}
    complete = False
    for i in reversed(range(len(record.events))):
        event = record.events[i]
        if event.type in {"start_hand", "end_hand"}:
            upcoming.clear()
            complete = event.type == "end_hand"
        for actor, slot in slots.get(i, {}).items():
            slot.setdefault("evidence", _knowledge(None))
            slot["next_recorded"] = (
                {"state": "not_applicable"}
                if complete and actor not in upcoming
                else _knowledge(upcoming.get(actor))
            )
            upcoming[actor] = event.event_id
    return slots


def _origin(frame: Frame, actor: int, slot: dict[str, Any]) -> dict[str, Any]:
    """Only a recorded response and both offered origins establish a choice of copy."""
    action = slot["action"]
    if frame.origin_masked(actor):
        return {"recorded": _knowledge(None), "choice": "display_only"}
    evidence = slot["evidence"].get("value", {})
    options = evidence.get("candidates", {}).get("value")
    draw = frame.last_draw
    choice = "unverified"
    if evidence.get("resolution") in ("timeout", "rejected"):
        choice = "fallback"
    elif frame.riichi_accepted[actor] or draw is None or draw["tile"] not in ("?", action["tile"]):
        choice = "fixed"
    elif options is not None:
        both = dict(action, tsumogiri=not action["tsumogiri"]) in options
        if not both:
            choice = "fixed"
        elif evidence.get("resolution") == "applied":
            choice = "explicit"
    return {"recorded": _knowledge("draw" if action["tsumogiri"] else "held"), "choice": choice}


def _row(
    record: Record | NativeRecord,
    index: int,
    actor: int,
    slot: dict[str, Any],
    frame: Frame,
    include_observation: bool,
) -> dict[str, Any]:
    row = {
        "profile": PROFILE,
        "record_ref": record.record_id,
        "event_ref": record.events[index].event_id,
        "actor": actor,
        "revision": frame.visible_revisions[actor],
        **slot,
    }
    if slot.get("action", {}).get("type") == "discard":
        row["discard_origin"] = _origin(frame, actor, slot)
    if include_observation:
        row["observation"] = observe(frame, actor).to_dict()
    return row


def iter_decisions(
    record: Record | NativeRecord, *, include_observation: bool = True
) -> Iterator[dict[str, Any]]:
    """One row per recorded seat/boundary. Never derive a private reply from play."""
    snapshot = _preflight(record)
    slots = _index(snapshot)
    for index, frame in enumerate(_frames(snapshot, validated=True)):
        for actor, slot in sorted(slots.get(index, {}).items()):
            yield _row(snapshot, index, actor, slot, frame, include_observation)


def _require_result(valid: bool) -> None:
    if not valid:
        raise OMIError("outcome.conflict", "Inconsistent or unsupported outcome evidence")


def _results(record: Record | NativeRecord) -> dict[str, list[dict[str, Any]]]:
    ends = {
        event.event_id: event.type
        for event in record.events
        if event.type in {"end_hand", "end_game"}
    }
    results: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen = set()
    for item in record.analyses:
        if item.get("type") != OUTCOME_PROFILE:
            continue

        _require_result(_validator("outcome").is_valid(item))
        ref, policy = item["event_ref"], item["policy_ref"]
        key = (ref, item["basis"], policy["id"], policy["revision"])
        _require_result(ref in ends and key not in seen)
        seen.add(key)
        for measure, wrapper in item["measures"].items():
            if ends[ref] == "end_hand":
                _require_result(measure in {"net_chips", "chip_pt"})
            if wrapper["state"] != "known":
                continue
            vector = wrapper["value"]
            scale, amounts = vector["scale"], vector["amounts"]
            _require_result(type(scale) is int and all(type(v) is int for v in amounts))
            _require_result(len(amounts) == record.rules.players)
            if measure in {"final_scores", "rank"}:
                _require_result(scale == 1)
            if measure == "rank":
                _require_result(sorted(amounts) == list(range(1, record.rules.players + 1)))
        results[ref].append(deepcopy(item))
    return results


def _outcomes(snapshot: Record | NativeRecord) -> Iterator[dict[str, Any]]:
    results = _results(snapshot)
    start: list[int] | None = None
    for event, frame in zip(snapshot.events, _frames(snapshot, validated=True), strict=True):
        if event.type == "start_hand":
            start = event.data["scores"]
        elif event.type in {"end_hand", "end_game"}:
            result = {
                "type": event.type,
                "event_ref": event.event_id,
                "record_ref": snapshot.record_id,
                "results": results.get(event.event_id, []),
                "table_scores": _knowledge(None if frame.scores is None else list(frame.scores)),
                "riichi_sticks": _knowledge(frame.riichi_sticks),
            }
            if event.type == "end_hand":
                assert start is not None
                deltas = (
                    None
                    if frame.scores is None
                    else [b - a for a, b in zip(start, frame.scores, strict=True)]
                )
                if deltas and any(abs(delta) > SAFE_INTEGER_MAX for delta in deltas):
                    raise OMIError("unsafe_integer", "Point delta exceeds the safe integer range")
                result["point_deltas"] = _knowledge(deltas)
            yield result


def iter_outcomes(record: Record | NativeRecord) -> Iterator[dict[str, Any]]:
    """Yield table balances at explicit boundaries, without allocating residual sticks."""
    yield from _outcomes(_preflight(record))


def _check_learning_profiles(snapshot: Record | NativeRecord) -> None:
    from omi.training import BRANCHES, FORECAST

    for item in snapshot.analyses:
        kind = item.get("type")
        if (
            isinstance(kind, str)
            and kind.startswith("learning.")
            and kind
            not in (
                PROFILE,
                OUTCOME_PROFILE,
                PREDICTION_PROFILE,
                CONDITIONED_PREDICTION,
                BRANCHES,
                FORECAST,
            )
        ):
            raise OMIError("learning.unsupported", "Unrecognized learning evidence profile")


def audit_learning(record: Record | NativeRecord) -> ValidationReport:
    """Check optional learning profiles without inferring complete responses or rewards."""
    report = ValidationReport()
    try:
        snapshot = _preflight(record)
        report.checked_levels.extend(["schema", "references", "replay", "learning"])
        _check_learning_profiles(snapshot)
        _index(snapshot)
        for _ in _outcomes(snapshot):
            pass
    except OMIError as exc:
        report.issues.append(Issue(exc.code, exc.message, exc.path, event_ref=exc.event_ref))
    return report


def iter_transitions(
    record: Record | NativeRecord, actor: int, *, scope: str, cutoff: str | None = None
) -> Iterator[dict[str, Any]]:
    """Link recorded decisions of one seat within a hand or across an entire game.

    Only decision.observation belongs to the current actor. A log may omit
    prompts, so the next recorded boundary is not a guarantee of completeness.
    """
    if type(actor) is not int or not 0 <= actor < record.rules.players:
        raise OMIError("invalid_player", "Actor must be an integer seat on this table")
    if scope not in ("hand", "game") or cutoff not in (
        None,
        "time_limit",
        "data_cut",
        "external_stop",
    ):
        raise OMIError("transition.options", "Invalid episode scope or cutoff")
    snapshot = _preflight(record)
    _check_learning_profiles(snapshot)
    end = "end_" + scope
    if cutoff and (not snapshot.events or snapshot.events[-1].type in (end, "end_game")):
        raise OMIError("transition.cutoff", "Cutoff requires an unfinished final episode")
    slots = _index(snapshot)
    ends = {item["event_ref"]: item for item in _outcomes(snapshot)}
    pending: dict[str, Any] | None = None
    for i, frame in enumerate(_frames(snapshot, validated=True)):
        event = snapshot.events[i]
        terminal = event.type == end
        slot = slots.get(i, {}).get(actor)
        if slot and slot["evidence"].get("value", {}).get("resolution") == "unavailable":
            slot = None
        if pending and event.event_id in ends:
            pending["outcomes"].append(ends[event.event_id])
        if pending and (terminal or slot):
            pending.update(
                next_observation=_knowledge(observe(frame, actor).to_dict()),
                terminated=_knowledge(terminal),
                truncated=_knowledge(False),
            )
            yield pending
            pending = None
        if slot:
            decision = _row(snapshot, i, actor, slot, frame, True)
            # The per-hand link in a raw decision has a different scope.
            decision.pop("next_recorded")
            pending = {
                "profile": "learning.recorded-transition.experimental.v1",
                "scope": scope,
                "decision": decision,
                "outcomes": [],
            }
    if pending:
        pending.update(
            next_observation=_knowledge(observe(frame, actor).to_dict() if cutoff else None),
            terminated=_knowledge(False if cutoff else None),
            truncated=_knowledge(True if cutoff else None),
        )
        if cutoff:
            pending["cutoff"] = cutoff
        yield pending
