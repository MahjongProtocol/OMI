"""Detached policy targets, final-score accounting and a four-seat chip ledger."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from importlib.resources import files
from math import lcm
from typing import Any

from omi.io import SAFE_INTEGER_MAX
from omi.tiles import tile_kind
from omi.types import NativeRecord, OMIError, Record


def _require(value: bool) -> None:
    if not value:
        raise OMIError("objective.invalid", "Inconsistent or incomplete objective inputs")


def _vector(values: list[Fraction]) -> dict[str, Any]:
    scale = lcm(*(v.denominator for v in values))
    amounts = [int(v * scale) for v in values]
    _require(scale <= SAFE_INTEGER_MAX and all(abs(v) <= SAFE_INTEGER_MAX for v in amounts))
    return {"state": "known", "value": {"scale": scale, "amounts": amounts}}


@dataclass(frozen=True, slots=True)
class Objective:
    """Direct placement adjustments. No additional implicit return bonus or Oka."""

    rank_pt: tuple[int, ...]
    score_basis: int
    score_rate: int = 1
    tie_policy: str = "seat_order"
    precision: str = "exact"
    chip_pt: int = 0
    top_pt: int = 0

    def __post_init__(self) -> None:
        _require(type(self.rank_pt) is tuple and len(self.rank_pt) in (3, 4))
        _require(all(type(x) is int and abs(x) <= 10000 for x in (*self.rank_pt, self.top_pt)))
        _require(type(self.score_basis) is int and 0 <= self.score_basis <= 1000000)
        _require(all(type(x) is int and 0 <= x <= 1000 for x in (self.score_rate, self.chip_pt)))
        _require(not self.chip_pt or len(self.rank_pt) == 4)
        _require(
            self.tie_policy in ("seat_order", "share")
            and self.precision in ("exact", "centi_toward_zero")
        )

    @classmethod
    def builtin(cls, name: str, *, chip_pt: int = 0) -> Objective:
        presets = json.loads(files("omi.resources").joinpath("objectives.json").read_text("utf-8"))
        if type(name) is not str or name not in presets:
            raise OMIError("objective.unknown", "Unknown objective preset")
        return cls.from_dict({**presets[name], "chip_pt": chip_pt})

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Objective:
        _require(
            type(data) is dict
            and set(data)
            == {
                "rank_pt",
                "score_basis",
                "score_rate",
                "tie_policy",
                "precision",
                "chip_pt",
                "top_pt",
            }
        )
        _require(type(data["rank_pt"]) is list)
        return cls(**{**data, "rank_pt": tuple(data["rank_pt"])})

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank_pt": list(self.rank_pt),
            "score_basis": self.score_basis,
            "score_rate": self.score_rate,
            "tie_policy": self.tie_policy,
            "precision": self.precision,
            "chip_pt": self.chip_pt,
            "top_pt": self.top_pt,
        }

    @property
    def ref(self) -> dict[str, str]:
        raw = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")).encode()
        return {"id": "omi.riichi.direct-pt." + hashlib.sha256(raw).hexdigest(), "revision": "1"}

    def evaluate(
        self, final_scores: list[int], *, net_chips_x2: list[int] | None = None
    ) -> dict[str, Any]:
        """Consume adjudicated scores in initial seat order. Two half-chip units equal one chip."""
        n = len(self.rank_pt)
        _require(
            type(final_scores) is list
            and len(final_scores) == n
            and all(type(v) is int and abs(v) <= SAFE_INTEGER_MAX for v in final_scores)
        )
        order = sorted(range(n), key=lambda i: (-final_scores[i], i))
        ranks = [order.index(i) + 1 for i in range(n)]
        placement = []
        base = []
        for i, score in enumerate(final_scores):
            places = (
                [i]
                if self.tie_policy == "seat_order"
                else [k for k in order if final_scores[k] == score]
            )
            bonus = sum(
                self.rank_pt[ranks[k] - 1] + (self.top_pt if ranks[k] == 1 else 0) for k in places
            )
            placement.append(Fraction(bonus, len(places)))
            diff = score - self.score_basis
            # Truncate the score component before applying its rate. Floor is wrong below zero.
            component = (
                Fraction(int(Fraction(diff, 10)), 100)
                if self.precision == "centi_toward_zero"
                else Fraction(diff, 1000)
            )
            base.append(self.score_rate * component)
        parts = [x + y for x, y in zip(placement, base, strict=True)]
        tied = self.tie_policy == "share" and len(set(final_scores)) != n
        result = {
            "final_scores": _vector(list(map(Fraction, final_scores))),
            "rank": {"state": "missing"} if tied else _vector(list(map(Fraction, ranks))),
            "score_pt": _vector(base),
            "placement_pt": _vector(placement),
        }
        if net_chips_x2 is not None:
            _require(
                self.chip_pt > 0
                and type(net_chips_x2) is list
                and len(net_chips_x2) == n
                and all(type(x) is int and abs(x) <= SAFE_INTEGER_MAX for x in net_chips_x2)
                and sum(net_chips_x2) == 0
            )
            chips = [Fraction(x, 2) for x in net_chips_x2]
            chip_pt = [x * self.chip_pt for x in chips]
            result["net_chips"] = _vector(chips)
            result["chip_pt"] = _vector(chip_pt)
            parts = [x + y for x, y in zip(parts, chip_pt, strict=True)]
        else:
            for key in ("net_chips", "chip_pt"):
                result[key] = {"state": "missing" if self.chip_pt else "not_applicable"}
        result["total_pt"] = (
            {"state": "missing"} if self.chip_pt and net_chips_x2 is None else _vector(parts)
        )
        return result

    def outcome(
        self,
        record: Record | NativeRecord,
        *,
        final_scores: list[int],
        net_chips_x2: list[int] | None = None,
    ) -> dict[str, Any]:
        from omi.replay import _preflight

        r = _preflight(record)
        _require(
            len(self.rank_pt) == r.rules.players
            and bool(r.events)
            and r.events[-1].type == "end_game"
        )
        return {
            "type": "learning.outcome.experimental.v1",
            "basis": "recomputed",
            "event_ref": r.events[-1].event_id,
            "policy_ref": self.ref,
            "measures": self.evaluate(final_scores, net_chips_x2=net_chips_x2),
        }


def chip_payment(
    *,
    winner: int,
    target: int,
    responsible: int | None,
    closed: bool,
    red: int,
    ura_hits: int,
    ippatsu: bool,
    true_yakuman: bool,
) -> dict[str, Any]:
    """One declared win under omi.riichi.closed-bonus@1. All amounts use half chips."""
    _require(all(type(i) is int and 0 <= i < 4 for i in (winner, target)))
    _require(
        responsible is None
        or (type(responsible) is int and 0 <= responsible < 4 and responsible != winner)
    )
    _require(all(type(v) is bool for v in (closed, ippatsu, true_yakuman)))
    _require(type(red) is int and 0 <= red <= 3 and type(ura_hits) is int and 0 <= ura_hits <= 20)
    _require(closed or not (ippatsu or ura_hits))
    tsumo = winner == target
    units = {
        "red": red if closed else 0,
        "ura": ura_hits,
        "ippatsu": int(ippatsu),
        "yakuman": (5 if tsumo else 10) if true_yakuman else 0,
    }
    share = sum(units.values())
    debits = [0] * 4
    if tsumo:
        if responsible is None:
            debits = [2 * share if i != winner else 0 for i in range(4)]
        else:
            debits[responsible] = 6 * share
    else:
        debits[target] += share
        debits[responsible if responsible is not None else target] += share
    net = [-v for v in debits]
    net[winner] = sum(debits)
    return {
        "winner": winner,
        "target": target,
        "responsible": responsible,
        "chips_per_share": units,
        "net_chips_x2": net,
    }


def _next_kind(tile: str) -> int:
    k = tile_kind(tile)
    base, period = (k // 9 * 9, 9) if k < 27 else ((27, 4) if k < 31 else (31, 3))
    return base + (k - base + 1) % period


def chip_ledger(
    record: NativeRecord, *, responsibility: Mapping[str, int | None]
) -> dict[str, Any]:
    """Audit a completed game. Explicit None means a known absence of liability for that win."""
    from omi.replay import _preflight
    from omi.scoring import enrich_scores

    _require(isinstance(record, NativeRecord) and record.rules.players == 4)
    r = _preflight(record)
    assert isinstance(r, NativeRecord)
    _require(bool(r.events) and r.events[-1].type == "end_game")
    wins = [e for e in r.events if e.type == "win"]
    _require(
        isinstance(responsibility, Mapping) and set(responsibility) == {e.event_id for e in wins}
    )
    consecutive = 0
    for event in r.events:
        consecutive = consecutive + 1 if event.type == "win" else 0
        if consecutive >= 3:
            _require(
                r.rules.modules.get("match", {}).get("parameters", {}).get("triple_ron") == "all"
            )
    computed = enrich_scores(r, hand_value_only=True, derive_conditions=True).analyses[
        len(r.analyses) :
    ]
    details = []
    net = [0] * 4
    for win, audit in zip(wins, computed, strict=True):
        if audit["score"]["status"] != "success":
            raise OMIError(
                "chips.insufficient_information",
                "Cannot verify chip inputs",
                event_ref=win.event_id,
            )
        inputs = audit["input"]
        flags = inputs["conditions"]
        kinds = [tile_kind(t) for t in inputs["tiles"]]
        ura = inputs.get("ura_indicators")
        if ura is None and (flags["riichi"] or flags["double_riichi"]):
            raise OMIError(
                "chips.insufficient_information", "Missing ura indicators", event_ref=win.event_id
            )
        payment = chip_payment(
            winner=win.data["actor"],
            target=win.data["target"],
            responsible=responsibility[win.event_id],
            closed=all(m["type"] == "closed_kan" for m in inputs["melds"]),
            red=sum(t.endswith("r") for t in inputs["tiles"]),
            ura_hits=sum(kinds.count(_next_kind(t)) for t in ura or []),
            ippatsu=flags["ippatsu"],
            true_yakuman=audit["score"]["totals"]["yakuman"]["value"] > 0,
        )
        details.append({"event_ref": win.event_id, **payment})
        net = [x + y for x, y in zip(net, payment["net_chips_x2"], strict=True)]
    return {
        "policy_ref": {"id": "omi.riichi.closed-bonus", "revision": "1"},
        "wins": details,
        "net_chips_x2": net,
    }
