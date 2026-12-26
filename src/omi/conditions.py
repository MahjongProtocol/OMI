"""Opt-in four-player win conditions over one replay-checked, complete hand prefix."""

from typing import Any

from omi.types import Event

_DRAW_BUDGET = 136 - 14 - 4 * 13
_KANS = {"open_kan", "closed_kan", "added_kan"}
_INTERRUPTIONS = {"chi", "pon"} | _KANS


def derive_win_conditions(
    prefix: list[Event], win: Event, *, kan_dora: str = "immediate"
) -> tuple[dict[str, bool] | None, dict[str, Any]]:
    """Require a validated native four-seat prefix from start_hand up to, excluding, win."""
    actor = win.data["actor"]
    tsumo = actor == win.data["target"]
    dealer = actor == prefix[0].data["dealer"]
    evidence: dict[str, Any] = {
        "kind": "derived",
        "method_ref": {"id": "omi.riichi4.win-conditions", "revision": "1"},
        "start_hand_ref": prefix[0].event_id,
    }

    def unavailable(reason: str) -> tuple[None, dict[str, Any]]:
        return None, {**evidence, "kind": "unavailable", "reason": reason}

    # A robbed upgrade never became a kan, so it cannot break ippatsu or add a marker.
    robbed = not tsumo and prefix[-1].type == "added_kan"
    if robbed:
        evidence["robbed_ref"] = prefix[-1].event_id
        prefix = prefix[:-1]
    if robbed or kan_dora != "immediate":
        evidence["method_ref"]["revision"] = "2"
        evidence["kan_dora"] = kan_dora
    last_kan = None
    draws = kans = extra_indicators = own_discards = 0
    pending_kan = replacement = False
    interrupted = declared = accepted = double = ippatsu = False
    for event in prefix[1:]:
        kind = event.type
        if kind == "draw":
            draws += 1
            replacement, pending_kan = pending_kan, False
            evidence["last_draw_ref"] = event.event_id
            if draws > _DRAW_BUDGET:
                return unavailable("draw_budget_exceeded")
        elif kind in _INTERRUPTIONS:
            if draws == _DRAW_BUDGET:
                return unavailable("call_after_final_draw")
            interrupted = True
            ippatsu = False
            evidence["last_interrupt_ref"] = event.event_id
            if kind in _KANS:
                last_kan = kind
                kans += 1
                pending_kan = True
        elif kind == "dora":
            extra_indicators += 1
            if extra_indicators > kans:
                return unavailable("indicator_without_kan")
        elif event.data.get("actor") == actor:
            if kind == "riichi_declared":
                declared = True
                double = own_discards == 0 and not interrupted
                ippatsu = True
                evidence["riichi_declared_ref"] = event.event_id
            elif kind == "riichi_accepted":
                accepted = True
                evidence["riichi_accepted_ref"] = event.event_id
            elif kind == "discard":
                own_discards += 1
                if accepted:
                    ippatsu = False

    evidence.update(draw_count=draws, kan_count=kans, winner_discard_count=own_discards)
    if declared != accepted:
        return unavailable("unresolved_riichi")
    delayed = (
        kan_dora == "delayed_open"
        and last_kan in ("open_kan", "added_kan")
        and tsumo
        and replacement
    )
    if kans > 4 or pending_kan or extra_indicators != kans - int(delayed):
        return unavailable("unresolved_kan")

    first = tsumo and not interrupted and own_discards == 0
    last = draws == _DRAW_BUDGET
    return {
        "riichi": accepted and not double,
        "double_riichi": accepted and double,
        "ippatsu": accepted and ippatsu,
        "rinshan": tsumo and replacement,
        "haitei": tsumo and last and not replacement,
        "houtei": not tsumo and last,
        "tenhou": first and dealer,
        "chiihou": first and not dealer,
        "chankan": robbed,
        # These awards are excluded by the selected hand-value module.
        "renhou": False,
        "nagashi_mangan": False,
        "open_riichi": False,
    }, evidence
