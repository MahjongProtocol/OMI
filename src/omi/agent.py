"""Local, single-seat protocol boundary. A trusted host supplies authoritative legal moves."""

from __future__ import annotations

import json
from collections.abc import Iterable
from copy import deepcopy
from typing import Any
from uuid import uuid4

from omi.decisions import (
    CONDITIONED_PREDICTION,
    PROFILE,
    _check,
    _knowledge,
    _prediction_key,
    _validator,
)
from omi.io import MAX_FILE_BYTES, encode_json
from omi.objective import Objective
from omi.observation import _visible_entry, observe
from omi.replay import _advance, _native_machine
from omi.rules import RuleProfile
from omi.types import Event, NativeRecord, OMIError
from omi.validation import validate


def _key(action: dict[str, Any]) -> str:
    return json.dumps(action, sort_keys=True, separators=(",", ":"), allow_nan=False)


class RiichiSession:
    """Host-side state for one seat and one game. Only request()['input'] is actor data."""

    def __init__(
        self, rules: RuleProfile, player: int, *, objective: Objective | None = None
    ) -> None:
        if (
            not isinstance(rules, RuleProfile)
            or type(player) is not int
            or not 0 <= player < rules.players
        ):
            raise OMIError("invalid_player", "Choose a native rule profile and an integer seat")
        if objective is not None and (
            type(objective) is not Objective or len(objective.rank_pt) != rules.players
        ):
            raise OMIError("objective.invalid", "Objective must match the table")
        self._machine = _native_machine(rules)
        self._rules = rules
        self._player = player
        self._objective = objective
        self._pending: dict[str, Any] | None = None
        self._choice: int | None = None
        self._resolution: tuple[str, str] | None = None
        self._delta: list[dict[str, Any]] = []
        self._ids: set[str] = set()
        self._hands: set[str] = set()
        self._remaining: int | None = None

    @property
    def player(self) -> int:
        return self._player

    def feed(self, events: Iterable[Event]) -> None:
        """Apply one contiguous, checked batch atomically. Any advancement expires the request."""
        batch = []
        size = 0
        for position, event in enumerate(events):
            if (
                not isinstance(event, Event)
                or type(event.seq) is not int
                or event.seq != len(self._ids) + position
            ):
                raise OMIError("reference.sequence", "Session requires contiguous native events")
            size += len(encode_json(event.to_dict(), compact=True))
            if size > MAX_FILE_BYTES:
                raise OMIError("file_size_limit", "Session batch exceeds the size limit")
            batch.append(Event(event.event_id, position, event.type, event.data, event.source))
        if not batch:
            return
        packet = NativeRecord(
            "session", self._rules, [{"seat": i} for i in range(self._rules.players)], batch, {}
        )
        validate(packet, levels=("references",)).raise_for_errors()
        ids = {e.event_id for e in packet.events}
        hands = {e.data["hand_id"] for e in packet.events if e.type == "start_hand"}
        if self._ids.intersection(ids) or self._hands.intersection(hands):
            raise OMIError("session.duplicate", "Event or hand identifier already seen")
        # History entries never mutate after projection. Clone only the per-seat lists.
        history = self._machine.frame.visible_history
        staged = deepcopy(self._machine, {id(history): [list(entries) for entries in history]})
        delta = []
        remaining = self._remaining
        for event in packet.events:
            event.seq += len(self._ids)
            _advance(staged, event)
            if event.type == "start_hand":
                remaining = (
                    (136 if self._rules.players == 4 else 108) - 14 - 13 * self._rules.players
                )
            elif event.type == "draw" and remaining is not None:
                remaining -= 1
                if remaining < 0:
                    raise OMIError("session.wall", "Draw count exceeds the inventory")
            delta.append(_visible_entry(staged.frame, self.player))
        self._remaining = remaining
        self._ids.update(ids)
        self._hands.update(hands)
        self._machine = staged
        self._pending = None
        self._choice = None
        self._resolution = None
        self._delta.extend(delta)

    def feed_mjai(self, events: Iterable[dict[str, Any]]) -> None:
        """Ingest a RiichiLab-compatible log delta. Do not mix native and mjai ordinals."""
        from omi import import_mjai

        r = import_mjai(
            events, dialect="riichilab-log-v1", rules=self._rules, preserve_source=False
        ).record
        hand = len(self._hands)
        for e in r.events:
            e.seq += len(self._ids)
            e.event_id = f"event-{e.seq:06d}"
            if e.type == "start_hand":
                hand += 1
                e.data["hand_id"] = f"hand-{hand:04d}"
        self.feed(r.events)

    def request(self, candidates: list[dict[str, Any]]) -> dict[str, Any]:
        """Number exact options independently of incoming ordering and any future answer."""
        anchor = self._machine.event
        if (
            anchor is None
            or type(candidates) is not list
            or not candidates
            or len(candidates) > 256
        ):
            raise OMIError("session.options", "Expected a decision boundary and one to 256 options")
        options = deepcopy(candidates)
        item = {
            "type": PROFILE,
            "event_ref": anchor.event_id,
            "actor": self.player,
            "basis": "simulation",
            "resolution": "unresolved",
            "candidates": _knowledge(options),
            "response": _knowledge(None),
        }
        if not _validator("decision").is_valid(item):
            raise OMIError("session.options", "Expected distinct, typed options")
        frame = self._machine.frame
        assert self._machine.tile_counts is not None
        _check(item, anchor, None, frame, self._machine.tile_counts)
        canonical = json.loads(json.dumps(sorted(options, key=_key), sort_keys=True))
        if self._pending is not None:
            if canonical != self._pending["input"]["candidates"]:
                raise OMIError("session.conflict", "Cannot replace options on an active boundary")
            return deepcopy(self._pending)
        actor_input = {
            "observation": observe(frame, self.player).to_dict(),
            "new_events": self._delta,
            "candidates": canonical,
            "remaining_draws": self._remaining,
            "objective": self._objective.to_dict() if self._objective else {"state": "missing"},
        }
        if len(encode_json(actor_input, compact=True)) > MAX_FILE_BYTES:
            raise OMIError("output_size_limit", "Request exceeds the supported size limit")
        self._pending = {"request_id": uuid4().hex, "input": actor_input}
        self._delta = []
        return deepcopy(self._pending)

    def _options(self, request_id: str) -> list[dict[str, Any]]:
        if self._pending is None or request_id != self._pending["request_id"]:
            raise OMIError("session.stale", "Unknown or expired request")
        return self._pending["input"]["candidates"]

    def submit(self, request_id: str, index: int) -> dict[str, Any]:
        """Return a proposal. The environment alone commits an event."""
        options = self._options(request_id)
        if type(index) is not int or not 0 <= index < len(options):
            raise OMIError("session.index", "Select an offered index")
        if (self._choice is not None or self._resolution is not None) and self._choice != index:
            raise OMIError("session.conflict", "A different choice was already submitted")
        self._choice = index
        return deepcopy(options[index])

    def prediction(self, request_id: str, estimate: dict[str, Any]) -> dict[str, Any]:
        """Attach a model output to exact offered actions without selecting or committing one."""
        options = self._options(request_id)
        if self._objective is None:
            raise OMIError("prediction.conflict", "A conditioned estimate needs an objective")
        fields = {"model_ref", "perspective", "metric", "scale", "amounts", "unit", "horizon"}
        if (
            type(estimate) is not dict
            or not set(estimate) <= fields
            or type(estimate.get("amounts")) is not list
            or len(estimate["amounts"]) != len(options)
        ):
            raise OMIError("prediction.conflict", "Expected one model amount per offered action")
        anchor = self._machine.event
        assert anchor is not None
        item = deepcopy(estimate)
        amounts = item.pop("amounts")
        item.update(
            type=CONDITIONED_PREDICTION,
            event_ref=anchor.event_id,
            actor=self.player,
            objective=self._objective.to_dict(),
            entries=[
                {"action": deepcopy(action), "amount": amount}
                for action, amount in zip(options, amounts, strict=True)
            ],
        )
        _prediction_key(item, self._rules.players)
        return item

    def evidence(self, request_id: str, *, resolution: str, basis: str) -> dict[str, Any]:
        """Record the host's explicit resolution before advancing the session."""
        options = self._options(request_id)
        choice = None if self._choice is None else options[self._choice]
        anchor = self._machine.event
        assert anchor is not None and self._machine.tile_counts is not None
        item = {
            "type": PROFILE,
            "event_ref": anchor.event_id,
            "actor": self.player,
            "basis": basis,
            "candidates": _knowledge(options),
            "response": _knowledge(choice),
            "resolution": resolution,
        }
        if not _validator("decision").is_valid(item):
            raise OMIError("session.resolution", "Invalid response evidence")
        _check(
            item,
            anchor,
            choice if resolution == "applied" else None,
            self._machine.frame,
            self._machine.tile_counts,
        )
        if self._resolution is not None and self._resolution != (basis, resolution):
            raise OMIError("session.conflict", "Resolution is already final")
        if resolution != "unresolved":
            self._resolution = (basis, resolution)
        return deepcopy(item)
