"""Optional riichi hand-structure audit. No yaku, furiten, or live-wait inference."""

from __future__ import annotations

from omi.replay import Frame, _frames, _preflight
from omi.rules import resolve_module
from omi.tiles import tile_kind, tiles_34
from omi.types import Event, Issue, NativeRecord, OMIError, Record, ValidationReport

_ORPHANS = (0, 8, 9, 17, 18, 26, *range(27, 34))


def _groups(counts: list[int]) -> bool:
    # The lowest remaining kind is either a triplet or the first tile of a run.
    first = next((k for k, n in enumerate(counts) if n), None)
    if first is None:
        return True
    if counts[first] >= 3:
        rest = counts.copy()
        rest[first] -= 3
        if _groups(rest):
            return True
    if first >= 27 or first % 9 > 6 or not counts[first + 1] or not counts[first + 2]:
        return False
    rest = counts.copy()
    for k in range(first, first + 3):
        rest[k] -= 1
    return _groups(rest)


def _complete(counts: list[int], meld_count: int) -> bool:
    if sum(counts) != 14 - 3 * meld_count:
        return False
    if not meld_count and (
        counts.count(2) == 7
        or (all(counts[k] for k in _ORPHANS) and sum(counts[k] for k in _ORPHANS) == 14)
    ):
        return True
    for k, n in enumerate(counts):
        if n >= 2:
            rest = counts.copy()
            rest[k] -= 2
            if _groups(rest):
                return True
    return False


def _inventory(record: Record | NativeRecord) -> list[int]:
    if isinstance(record, Record):
        return [4] * 34
    counts = [0] * 34
    for symbol, n in resolve_module(record.rules, "record")["tile_counts"].items():
        counts[tile_kind(symbol)] += n
    return counts


def _matches(event: Event, frame: Frame, inventory: list[int]) -> bool | None:
    actor = event.data["actor"]
    hand = frame.hands[actor]
    if hand is None:
        return None
    tiles = hand.copy()
    melds = frame.melds[actor]
    if event.type == "win":
        if actor != event.data["target"]:
            claim = frame.claim_tile or frame.last_discard
            assert claim is not None
            tiles.append(claim["tile"])
        elif tiles[-1] == "?":
            tiles[-1] = event.data.get("tile", "?")
    if "?" in tiles:
        return None
    counts = tiles_34(tiles)
    if event.type == "win":
        return _complete(counts, len(melds))

    # A kan forms one group but uses four physical tiles. Ignore other players,
    # indicators, rivers and extracted Norths when considering structural waits.
    fixed = tiles_34(tile for meld in melds for tile in meld["tiles"])
    for k, limit in enumerate(inventory):
        if counts[k] + fixed[k] < limit:
            counts[k] += 1
            if _complete(counts, len(melds)):
                return True
            counts[k] -= 1
    return False


def _missing(event: Event) -> Issue:
    return Issue(
        "shape.insufficient_information",
        "The record lacks evidence needed to check this hand shape",
        f"/events/{event.seq}",
        event_ref=event.event_id,
    )


def audit_shapes(record: Record | NativeRecord) -> ValidationReport:
    """Check each declaration discard and win after successful whole-record replay."""
    try:
        snapshot = _preflight(record)
    except OMIError as exc:
        issue = Issue(exc.code, exc.message, exc.path, event_ref=exc.event_ref)
        return ValidationReport(issues=[issue])
    report = ValidationReport(checked_levels=["schema", "references", "replay"])
    inventory = _inventory(snapshot)
    pending = None
    found = False
    for event, frame in zip(snapshot.events, _frames(snapshot, validated=True), strict=True):
        if event.type == "riichi_declared":
            pending = event
            found = True
            continue
        if event.type == "end_hand" and pending is not None:
            report.issues.append(_missing(pending))
            pending = None
            continue
        if event.type == "discard" and pending is not None:
            pending = None
            code, message = "shape.not_tenpai", "Declaration discard leaves no structural wait"
        elif event.type == "win":
            found = True
            code, message = "shape.not_complete", "Winning hand has no complete structure"
        else:
            continue
        result = _matches(event, frame, inventory)
        if result is None:
            report.issues.append(_missing(event))
        elif not result:
            report.issues.append(
                Issue(code, message, f"/events/{event.seq}", event_ref=event.event_id)
            )
    if pending is not None:
        report.issues.append(_missing(pending))
    if found:
        report.checked_levels.append("shapes")
    else:
        report.issues.append(Issue("shape.no_targets", "No declarations or wins", severity="info"))
    return report
