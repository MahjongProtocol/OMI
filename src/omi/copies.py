"""Optional archive-only consistency checks for hand-local physical tile IDs."""

from __future__ import annotations

from typing import Any

from omi.replay import _preflight
from omi.rules import legacy_profile, load_inventory
from omi.types import Event, Issue, NativeRecord, OMIError, Record, ValidationReport

_FIELDS = {"hands", "dora_indicator", "tile", "consumed", "ura_indicators"}


def _check_shape(symbols: Any, ids: Any) -> None:
    if isinstance(symbols, list):
        if not isinstance(ids, list) or len(ids) != len(symbols):
            raise OMIError("invalid_tile_ids", "Copy arrays must match their tile arrays")
        for symbol, key in zip(symbols, ids, strict=True):
            _check_shape(symbol, key)
    elif not isinstance(symbols, str) or symbols == "?":
        raise OMIError("missing_tile_ids", "Copy audit requires known tile faces")
    elif not isinstance(ids, str) or not ids.strip() or len(ids) > 64:
        raise OMIError("invalid_tile_ids", "Expected a nonblank copy ID of at most 64 characters")


def _evidence(event: Event) -> dict[str, Any]:
    ids = (event.source or {}).get("tile_ids", {})
    fields = _FIELDS.intersection(event.data)
    if event.type == "start_hand":
        fields.update(("hands", "dora_indicator"))
    elif event.type == "win":
        fields.add("tile")
    if not isinstance(ids, dict) or ids.keys() - fields:
        raise OMIError("invalid_tile_ids", "Unexpected copy evidence shape or field")
    if fields - ids.keys() or fields - event.data.keys():
        raise OMIError("missing_tile_ids", "Copy audit requires every recorded tile and its ID")
    for key in sorted(fields):
        _check_shape(event.data[key], ids[key])
    return ids


class _Hand:
    def __init__(self, counts: dict[str, int], display_only: bool) -> None:
        self.display_only = display_only
        self.remaining = counts.copy()
        self.faces: dict[str, str] = {}
        self.held: dict[str, int] = {}
        self.pons: set[tuple[int, frozenset[str]]] = set()
        self.latest: str | None = None
        self.ura: list[str] = []

    def introduce(self, key: str, symbol: str, actor: int | None = None) -> None:
        if key in self.faces or not self.remaining.get(symbol):
            raise OMIError("tile_id_conflict", "Copy was already introduced or exceeds inventory")
        self.remaining[symbol] -= 1
        self.faces[key] = symbol
        if actor is not None:
            self.held[key] = actor

    def consume(self, actor: int, key: str, symbol: str) -> None:
        if self.held.get(key) != actor or self.faces[key] != symbol:
            raise OMIError("tile_id_conflict", "Actor does not hold this copy with this face")
        del self.held[key]

    def apply(self, event: Event, ids: dict[str, Any]) -> None:
        kind, data = event.type, event.data
        if kind == "start_hand":
            self.introduce(ids["dora_indicator"], data["dora_indicator"])
            for seat, hand in enumerate(data["hands"]):
                for key, face in zip(ids["hands"][seat], hand, strict=True):
                    self.introduce(key, face, seat)
        elif kind == "dora":
            self.introduce(ids["tile"], data["tile"])
        elif kind == "draw":
            self.introduce(ids["tile"], data["tile"], data["actor"])
            self.latest = ids["tile"]
        elif kind == "discard":
            self.consume(data["actor"], ids["tile"], data["tile"])
            if not self.display_only and data["tsumogiri"] != (ids["tile"] == self.latest):
                raise OMIError("tile_id_conflict", "Discard origin contradicts the drawn copy")
            self.latest = ids["tile"]
            self.display_only = False
        elif kind in ("chi", "pon", "open_kan", "closed_kan"):
            self.display_only = False
            if kind != "closed_kan" and ids["tile"] != self.latest:
                raise OMIError("tile_id_conflict", "Call must use the discarded copy")
            for key, face in zip(ids["consumed"], data["consumed"], strict=True):
                self.consume(data["actor"], key, face)
            if kind == "pon":
                self.pons.add((data["actor"], frozenset([ids["tile"], *ids["consumed"]])))
            self.latest = None
        elif kind in ("added_kan", "nuki"):
            self.display_only = False
            if kind == "added_kan":
                # The three consumed IDs refer to the old pon, not the concealed hand.
                pon = (data["actor"], frozenset(ids["consumed"]))
                if (
                    pon not in self.pons
                    or [self.faces[k] for k in ids["consumed"]] != data["consumed"]
                ):
                    raise OMIError("tile_id_conflict", "Added kan must identify the existing pon")
                self.pons.remove(pon)
            self.consume(data["actor"], ids["tile"], data["tile"])
            self.latest = ids["tile"]
        elif kind == "win":
            if ids["tile"] != self.latest:
                raise OMIError("tile_id_conflict", "Win must reference the last draw or discard")
            # All winners referring to the same exposed ura slots share physical copies.
            ura = ids.get("ura_indicators", [])
            if ura and self.ura:
                if ura != self.ura or [self.faces[k] for k in ura] != data["ura_indicators"]:
                    raise OMIError("tile_id_conflict", "Winners disagree on revealed ura copies")
            elif ura:
                for key, face in zip(ura, data["ura_indicators"], strict=True):
                    self.introduce(key, face)
                self.ura = ura


def audit_copies(record: Record | NativeRecord) -> ValidationReport:
    """Check all recorded copies after replay preflight, reporting the first failure."""
    report = ValidationReport(checked_levels=["copies"])
    event = None
    try:
        snapshot = _preflight(record)
        profile = snapshot.rules if isinstance(snapshot, NativeRecord) else legacy_profile()
        counts = load_inventory(profile.tile_inventory_ref)["symbol_counts"]
        hand = None
        for event in snapshot.events:
            ids = _evidence(event)
            if event.type == "start_hand":
                hand = _Hand(
                    counts,
                    profile.modules["record"]["parameters"].get("dealer_first_discard")
                    == "always_hand",
                )
            if hand is not None:
                hand.apply(event, ids)
        if hand is None:
            raise OMIError("missing_tile_ids", "Copy audit requires a hand", "/events")
    except OMIError as exc:
        path, ref = exc.path, exc.event_ref
        if event is not None and not path:
            path, ref = f"/events/{event.seq}/source/tile_ids", event.event_id
        report.issues.append(Issue(exc.code, exc.message, path, event_ref=ref))
    return report
