"""Optional in-process bridge for RiichiEnv 0.4.12 legal actions and per-seat deltas.

No import or installation of the simulator occurs in OMI. The trusted host
owns the environment. Only BoundTurn.input should cross the policy boundary.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from omi.agent import RiichiSession, _key
from omi.io import MAX_LINE_BYTES, _decode
from omi.types import OMIError


def _parse(line: str) -> dict[str, Any]:
    if type(line) is not str or len(line.encode()) > MAX_LINE_BYTES:
        raise OMIError("environment.message", "Expected a bounded MJAI message")
    value = _decode(line.encode())
    if not isinstance(value, dict) or not isinstance(value.get("type"), str):
        raise OMIError("environment.message", "Expected an MJAI object")
    return value


def _normalize(move: Any, player: int, drawn: int | None, forced: bool) -> dict[str, Any]:
    raw = _parse(move.to_mjai())
    if type(raw.get("actor")) is not int or raw["actor"] != player:
        raise OMIError("environment.seat", "Action belongs to a different seat")
    kind = raw["type"]
    if kind == "dahai":
        if type(move.tile) is not int or not 0 <= move.tile < 136:
            raise OMIError("environment.origin", "Discard needs an explicit physical tile")
        return {
            "type": "discard",
            "tile": raw.get("pai"),
            "tsumogiri": not forced and move.tile == drawn,
        }
    if kind in ("chi", "pon", "daiminkan", "ankan"):
        mapped = {"daiminkan": "open_kan", "ankan": "closed_kan"}.get(kind, kind)
        tiles = raw.get("consumed")
        if not isinstance(tiles, list) or not all(isinstance(t, str) for t in tiles):
            raise OMIError("environment.meld", "Missing consumed tiles")
        return {"type": mapped, "consumed": sorted(tiles)}
    if kind == "kakan":
        return {"type": "added_kan", "tile": raw.get("pai")}
    if kind == "ryukyoku" and raw.get("reason") == "kyushu_kyuhai":
        return {"type": "abort_nine"}
    if kind == "kita" and raw.get("pai") == "N":
        return {"type": "nuki"}
    if kind in ("hora", "reach", "none"):
        return {"type": {"hora": "win", "reach": "riichi_declared", "none": "pass"}[kind]}
    raise OMIError("environment.action", "Unknown legal-action semantics")


class BoundTurn:
    """Opaque environment action handles stay on the host."""

    def __init__(
        self, session: RiichiSession, request: dict[str, Any], moves: dict[str, Any]
    ) -> None:
        self._session = session
        self._request = request
        self._moves = moves

    @property
    def input(self) -> dict[str, Any]:
        return deepcopy(self._request["input"])

    def choose(self, index: int) -> Any:
        action = self._session.submit(self._request["request_id"], index)
        return self._moves[_key(action)]

    def prediction(self, estimate: dict[str, Any]) -> dict[str, Any]:
        return self._session.prediction(self._request["request_id"], estimate)

    def evidence(self, resolution: str) -> dict[str, Any]:
        return self._session.evidence(
            self._request["request_id"], resolution=resolution, basis="simulation"
        )


def bind(session: RiichiSession, observation: Any) -> BoundTurn:
    """Consume a new observation exactly once and bind canonical choices to engine actions."""
    if type(observation.player_id) is not int or observation.player_id != session.player:
        raise OMIError("environment.seat", "Wrong observer")
    drawn = observation.drawn_tile
    forced = observation.forced_tedashi
    if type(forced) is not bool or (
        drawn is not None and (type(drawn) is not int or not 0 <= drawn < 136)
    ):
        raise OMIError("environment.origin", "Unknown draw identity or display policy")
    moves: dict[str, Any] = {}
    options = {}
    for move in observation.legal_actions():
        action = _normalize(move, session.player, drawn, forced)
        key = _key(action)
        moves.setdefault(key, move)
        options[key] = action
    session.feed_mjai(_parse(line) for line in observation.new_events())
    frame = session._machine.frame
    if any(a["type"] == "discard" for a in options.values()):
        if (frame.last_draw is None) != (drawn is None) or (
            drawn is not None and forced != frame.origin_masked(session.player)
        ):
            raise OMIError(
                "environment.origin",
                "Simulator draw or first-discard policy differs from the session",
            )
    return BoundTurn(session, session.request(list(options.values())), moves)
