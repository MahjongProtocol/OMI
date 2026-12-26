"""Finite riichi event replay; this is not a complete game-legality engine."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any, NoReturn

from omi.io import SAFE_INTEGER_MAX
from omi.tiles import normalize_tile, parse_tile
from omi.types import Event, OMIError, Record

if TYPE_CHECKING:
    from omi.rules import RuleProfile
    from omi.types import NativeRecord


@dataclass
class Frame:
    """An independent after-event snapshot containing archive-private state."""

    hands: list[list[str] | None] = field(default_factory=lambda: [None] * 4)
    unknown_hand_counts: list[int] = field(default_factory=lambda: [0] * 4)
    rivers: list[list[dict[str, Any]]] = field(default_factory=lambda: [[] for _ in range(4)])
    melds: list[list[dict[str, Any]]] = field(default_factory=lambda: [[] for _ in range(4)])
    scores: list[int] | None = None
    source_scores: list[int] | None = None
    riichi_sticks: int | None = None
    indicators: list[str] = field(default_factory=list)
    phase: str = "initial"
    current_actor: int | None = None
    last_draw: dict[str, Any] | None = None
    last_discard: dict[str, Any] | None = None
    riichi_declared: list[bool] = field(default_factory=lambda: [False] * 4)
    riichi_accepted: list[bool] = field(default_factory=lambda: [False] * 4)
    round_wind: str | None = None
    hand_number: int | None = None
    dealer: int | None = None
    honba: int | None = None
    visible_revisions: list[int] = field(default_factory=lambda: [0] * 4)
    visible_history: list[list[dict[str, Any]]] = field(
        default_factory=lambda: [[] for _ in range(4)]
    )
    settlement_knowledge: str = "not_applicable"
    players: int = 4
    nuki: list[list[dict[str, Any]]] = field(default_factory=lambda: [[] for _ in range(4)])
    public_rules: dict[str, Any] | None = None
    claim_tile: dict[str, Any] | None = None

    @classmethod
    def for_players(cls, players: int, public_rules: dict[str, Any] | None = None) -> Frame:
        return cls(
            hands=[None] * players,
            unknown_hand_counts=[0] * players,
            rivers=[[] for _ in range(players)],
            melds=[[] for _ in range(players)],
            riichi_declared=[False] * players,
            riichi_accepted=[False] * players,
            visible_revisions=[0] * players,
            visible_history=[[] for _ in range(players)],
            players=players,
            nuki=[[] for _ in range(players)],
            public_rules=deepcopy(public_rules),
        )

    def origin_masked(self, actor: int) -> bool:
        params = (
            (self.public_rules or {}).get("modules", {}).get("record", {}).get("parameters", {})
        )
        return (
            params.get("dealer_first_discard") == "always_hand"
            and actor == self.dealer
            and not any(self.rivers)
            and not any(self.melds)
            and not any(self.nuki)
        )

    @property
    def pool(self) -> int | None:
        return self.riichi_sticks

    def to_dict(self) -> dict[str, Any]:
        result = deepcopy(asdict(self))
        if self.claim_tile is None:
            result.pop("claim_tile")
        if self.public_rules is None:
            for key in ("players", "nuki", "public_rules"):
                result.pop(key)
        return result


_EVENTS = {
    "start_game",
    "start_hand",
    "draw",
    "discard",
    "chi",
    "pon",
    "open_kan",
    "closed_kan",
    "added_kan",
    "riichi_declared",
    "riichi_accepted",
    "dora",
    "win",
    "draw_end",
    "end_hand",
    "end_game",
    "nuki",
}


class _Replay:
    def __init__(
        self,
        players: int = 4,
        parameters: dict[str, Any] | None = None,
        tile_counts: dict[str, int] | None = None,
        public_rules: dict[str, Any] | None = None,
    ) -> None:
        self.players = players
        self.parameters = parameters or {
            "chi_allowed": True,
            "nuki": "none",
            "riichi_deposit": 1000,
            "closed_kan_visibility": "kind-only",
        }
        self.tile_counts = tile_counts
        self.deposit = self.parameters["riichi_deposit"]
        self.frame = Frame.for_players(players, public_rules)
        self.event: Event | None = None
        self.declaration_discarded: set[int] = set()
        self.winners: set[int] = set()
        self.win_target: int | None = None
        self.ura: list[str] = []
        self.total_budget: int | None = None
        self.last_known_pool: int | None = None
        self.known_in_missing_hands: list[list[str]] = [[] for _ in range(players)]
        self.pending_kan_actor: int | None = None
        self.pending_nuki_actor: int | None = None
        self.prior_pon: tuple[int, dict[str, Any]] | None = None
        self.match = (public_rules or {}).get("modules", {}).get("match", {}).get("parameters", {})

    def fail(self, code: str, message: str) -> NoReturn:
        raise OMIError(code, message, event_ref=self.event.event_id if self.event else None)

    def integer(self, value: Any, label: str, *, minimum: int | None = None) -> int:
        if type(value) is not int or (minimum is not None and value < minimum):
            self.fail("invalid_value", f"Invalid {label}")
        if abs(value) > SAFE_INTEGER_MAX:
            self.fail("unsafe_integer", f"{label} exceeds the interoperable integer range")
        return int(value)

    def seat(self, value: Any) -> int:
        seat = self.integer(value, "seat", minimum=0)
        if seat >= self.players:
            self.fail("invalid_seat", "Seat is outside the declared player count")
        return seat

    def tile(self, value: Any, *, known: bool = False) -> str:
        if not isinstance(value, str):
            self.fail("invalid_tile", "Tile must be an OMI symbol")
        result = parse_tile(value)
        if not result.unknown and self.tile_counts is not None and value not in self.tile_counts:
            self.fail("tile_inventory_conflict", "Known tile is absent from the rule inventory")
        if known and result.unknown:
            self.fail("missing_tile", "This event requires an exposed known tile")
        return str(value)

    def phase(self, *phases: str) -> None:
        if self.frame.phase not in phases:
            self.fail("phase_conflict", f"Event is invalid in phase {self.frame.phase}")

    def turn(self, actor: int) -> None:
        if actor != self.frame.current_actor:
            self.fail("turn_conflict", "Event actor conflicts with the current turn")

    def vector(self, value: Any, label: str) -> list[int]:
        if not isinstance(value, list) or len(value) != self.players:
            self.fail("invalid_value", f"{label} must match the declared player count")
        return [self.integer(item, label) for item in value]

    def consume(self, actor: int, tile: str, *, keep_draw: str | None = None) -> None:
        # Tedashi can consume only a slot held before this draw, even for a "?" draw.
        hand = self.frame.hands[actor]
        if hand is None:
            slots = self.frame.unknown_hand_counts[actor] - int(keep_draw is not None)
            if slots <= 0:
                self.fail("tile_not_held", "No unknown concealed slot remains to consume")
            known = self.known_in_missing_hands[actor]
            available = known[:-1] if keep_draw not in (None, "?") else known
            if tile in available:
                known.remove(tile)
            elif len(available) == slots:
                self.fail("tile_not_held", "All remaining slots have conflicting known tiles")
            self.frame.unknown_hand_counts[actor] -= 1
            return
        available = hand[:-1] if keep_draw is not None else hand
        if tile in available:
            if keep_draw == tile:
                # The retained copy replaces the old one in place, preserving symbol order.
                hand.pop()
            else:
                hand.remove(tile)
        elif "?" in available:
            hand.remove("?")
        else:
            self.fail("tile_not_held", f"Actor {actor} does not hold the recorded tile")
        self.frame.unknown_hand_counts[actor] = hand.count("?")

    def consumed(self, data: dict[str, Any], length: int) -> list[str]:
        value = data.get("consumed")
        if not isinstance(value, list) or len(value) != length:
            self.fail("meld_conflict", f"Expected exactly {length} consumed tiles")
        return [self.tile(tile, known=True) for tile in value]

    def counts(self, revealed_draw: str | None = None) -> None:
        """Count each known physical location once, including called discards."""
        values = self.frame.indicators + self.ura
        if self.frame.claim_tile and self.frame.phase in (
            "settlement",
            "between_hands",
            "game_ended",
        ):
            values.append(self.frame.claim_tile["tile"])
        if revealed_draw is not None:
            values.append(revealed_draw)
        for hand in self.frame.hands:
            if hand is not None:
                values.extend(hand)
        for known in self.known_in_missing_hands:
            values.extend(known)
        for river in self.frame.rivers:
            values.extend(item["tile"] for item in river if not item["called"])
        for melds in self.frame.melds:
            for meld in melds:
                values.extend(meld["tiles"])
        for extractions in self.frame.nuki:
            values.extend(extraction["tile"] for extraction in extractions)
        base = Counter(normalize_tile(tile) for tile in values if tile != "?")
        exact = Counter(tile for tile in values if tile != "?")
        if any(count > 4 for count in base.values()):
            self.fail("tile_count_conflict", "More than four known copies of a tile kind")
        if self.tile_counts is not None:
            if any(count > self.tile_counts.get(tile, 0) for tile, count in exact.items()):
                self.fail("tile_count_conflict", "Known tile counts exceed the rule inventory")
        elif any(exact[f"5{suit}r"] > 1 or exact[f"5{suit}"] > 3 for suit in "mps"):
            self.fail("tile_count_conflict", "Impossible red/normal-five physical multiplicity")

    def start_hand(self, data: dict[str, Any]) -> None:
        self.phase("game_started", "between_hands")
        previous = self.frame
        frame = Frame.for_players(self.players, previous.public_rules)
        frame.visible_revisions = list(previous.visible_revisions)
        frame.visible_history = deepcopy(previous.visible_history)
        frame.round_wind = self.tile(data.get("round_wind"), known=True)
        if frame.round_wind not in "ESWN":
            self.fail("invalid_value", "Round wind must be E/S/W/N")
        frame.hand_number = self.integer(data.get("hand_number"), "hand number", minimum=1)
        if frame.hand_number > self.players:
            self.fail("invalid_value", "Hand number exceeds the declared player count")
        frame.honba = self.integer(data.get("honba"), "honba", minimum=0)
        frame.riichi_sticks = self.integer(data.get("riichi_sticks"), "riichi sticks", minimum=0)
        frame.dealer = self.seat(data.get("dealer"))
        frame.scores = self.vector(data.get("scores"), "scores")
        frame.source_scores = list(frame.scores)
        budget = sum(frame.scores) + frame.riichi_sticks * self.deposit
        if self.total_budget is not None and budget != self.total_budget:
            self.fail("score_conservation", "Hand-start balances conflict with the game's total")
        if previous.settlement_knowledge == "known" and (
            frame.scores != previous.scores or frame.riichi_sticks != previous.riichi_sticks
        ):
            self.fail("score_conflict", "Hand-start balances disagree with the last settlement")
        self.total_budget = budget
        self.last_known_pool = frame.riichi_sticks
        supplied_hands = data.get("hands")
        if supplied_hands is not None:
            if not isinstance(supplied_hands, list) or len(supplied_hands) != self.players:
                self.fail("hand_shape", "Hands must match the declared player count")
            for actor, hand in enumerate(supplied_hands):
                if hand is None or hand == {"state": "missing"} or hand == {"state": "hidden"}:
                    frame.unknown_hand_counts[actor] = 13
                elif isinstance(hand, list) and len(hand) == 13:
                    frame.hands[actor] = [self.tile(tile) for tile in hand]
                    frame.unknown_hand_counts[actor] = hand.count("?")
                else:
                    self.fail("hand_shape", "A known starting hand must have thirteen slots")
        else:
            frame.unknown_hand_counts = [13] * self.players
        frame.indicators = [
            self.tile(data.get("dora_indicator"), known=previous.public_rules is None)
        ]
        frame.current_actor = frame.dealer
        frame.phase = "awaiting_draw"
        self.frame = frame
        self.declaration_discarded.clear()
        self.winners.clear()
        self.win_target = None
        self.ura.clear()
        self.known_in_missing_hands = [[] for _ in range(self.players)]
        self.pending_kan_actor = None
        self.pending_nuki_actor = None
        self.prior_pon = None
        self.frame.claim_tile = None

    def draw(self, data: dict[str, Any]) -> None:
        self.phase("awaiting_draw")
        actor = self.seat(data.get("actor"))
        self.turn(actor)
        if self.declaration_discarded - {
            i for i, accepted in enumerate(self.frame.riichi_accepted) if accepted
        }:
            self.fail(
                "riichi_order_conflict", "A declared deposit must resolve before the next draw"
            )
        tile = self.tile(data.get("tile"))
        hand = self.frame.hands[actor]
        if hand is None:
            self.frame.unknown_hand_counts[actor] += 1
            if tile != "?":
                self.known_in_missing_hands[actor].append(tile)
        else:
            hand.append(tile)
            self.frame.unknown_hand_counts[actor] = hand.count("?")
        self.frame.last_draw = {"actor": actor, "tile": tile}
        self.frame.last_discard = None
        self.frame.phase = "awaiting_discard"
        self.pending_kan_actor = None
        self.pending_nuki_actor = None
        self.prior_pon = None
        self.frame.claim_tile = None

    def discard(self, data: dict[str, Any]) -> None:
        self.phase("awaiting_discard")
        actor = self.seat(data.get("actor"))
        self.turn(actor)
        tile = self.tile(data.get("tile"), known=True)
        tsumogiri = data.get("tsumogiri")
        if type(tsumogiri) is not bool:
            self.fail("invalid_value", "tsumogiri must be boolean")
        draw = self.frame.last_draw
        masked = self.frame.origin_masked(actor)
        if masked and tsumogiri:
            self.fail(
                "draw_discard_conflict", "Dealer first discard must carry the table display flag"
            )
        if tsumogiri and (
            draw is None or draw["actor"] != actor or draw["tile"] not in (tile, "?")
        ):
            self.fail("draw_discard_conflict", "Tsumogiri conflicts with the preceding draw")
        if tsumogiri:
            hand = self.frame.hands[actor]
            if hand is None:
                self.frame.unknown_hand_counts[actor] -= 1
                if draw is not None and draw["tile"] != "?":
                    self.known_in_missing_hands[actor].pop()
            else:
                hand.pop()
                self.frame.unknown_hand_counts[actor] = hand.count("?")
        else:
            if self.frame.riichi_accepted[actor]:
                self.fail("riichi_order_conflict", "Accepted riichi requires a drawn-tile discard")
            self.consume(
                actor, tile, keep_draw=draw["tile"] if draw is not None and not masked else None
            )
        discarded = {"actor": actor, "tile": tile, "tsumogiri": tsumogiri, "called": False}
        self.frame.rivers[actor].append(discarded)
        self.frame.last_discard = deepcopy(discarded)
        self.frame.last_draw = None
        if self.frame.riichi_declared[actor] and not self.frame.riichi_accepted[actor]:
            self.declaration_discarded.add(actor)
        self.frame.current_actor = (actor + 1) % self.players
        self.frame.phase = "awaiting_draw"

    def call(self, kind: str, data: dict[str, Any]) -> None:
        if kind == "chi" and not self.parameters["chi_allowed"]:
            self.fail("rule_event_conflict", "Chi is not allowed by the supported record module")
        self.phase("awaiting_draw")
        actor = self.seat(data.get("actor"))
        target = self.seat(data.get("target"))
        tile = self.tile(data.get("tile"), known=True)
        last = self.frame.last_discard
        if actor == target or last is None or last["actor"] != target or last["tile"] != tile:
            self.fail("call_conflict", "Call must reference the latest unclaimed discard")
        if self.frame.riichi_declared[actor]:
            self.fail("riichi_order_conflict", "A declared riichi hand cannot open")
        if kind == "chi" and actor != (target + 1) % self.players:
            self.fail("turn_conflict", "Chi must come from the next seat")
        consumed = self.consumed(data, 3 if kind == "open_kan" else 2)
        tiles = [*consumed, tile]
        bases = [normalize_tile(item) for item in tiles]
        if kind == "chi":
            if any(len(item) != 2 for item in bases) or len({item[1] for item in bases}) != 1:
                self.fail("meld_conflict", "Chi must be a same-suit sequence")
            ranks = sorted(int(item[0]) for item in bases)
            if ranks != list(range(ranks[0], ranks[0] + 3)):
                self.fail("meld_conflict", "Chi must contain three consecutive ranks")
        elif len(set(bases)) != 1:
            self.fail("meld_conflict", "Pon and kan must use one tile kind")
        for held in consumed:
            self.consume(actor, held)
        self.frame.rivers[target][-1]["called"] = True
        self.frame.melds[actor].append(
            {
                "type": kind,
                "actor": actor,
                "target": target,
                "tile": tile,
                "consumed": consumed,
                "tiles": tiles,
            }
        )
        self.frame.last_discard = None
        self.frame.last_draw = None
        self.frame.current_actor = actor
        self.frame.phase = "awaiting_draw" if kind == "open_kan" else "awaiting_discard"

    def kan(self, kind: str, data: dict[str, Any]) -> None:
        self.phase("awaiting_discard")
        actor = self.seat(data.get("actor"))
        self.turn(actor)
        draw = self.frame.last_draw
        if draw is None or draw["actor"] != actor:
            self.fail(
                "kan_order_conflict", "Concealed/added kan requires the actor's preceding draw"
            )
        consumed = self.consumed(data, 4 if kind == "closed_kan" else 3)
        if len({normalize_tile(tile) for tile in consumed}) != 1:
            self.fail("meld_conflict", "Kan must use one tile kind")
        if kind == "closed_kan":
            for tile in consumed:
                self.consume(actor, tile)
            self.frame.melds[actor].append(
                {
                    "type": kind,
                    "actor": actor,
                    "consumed": consumed,
                    "tiles": consumed,
                }
            )
        else:
            tile = self.tile(data.get("tile"), known=True)
            candidates = [
                meld
                for meld in self.frame.melds[actor]
                if meld["type"] == "pon" and sorted(meld["tiles"]) == sorted(consumed)
            ]
            if len(candidates) != 1 or normalize_tile(tile) != normalize_tile(consumed[0]):
                self.fail("meld_conflict", "Added kan must reference an existing exact pon")
            self.consume(actor, tile)
            meld = candidates[0]
            if self.parameters.get("rob_added_kan"):
                self.prior_pon = (self.frame.melds[actor].index(meld), deepcopy(meld))
                self.frame.claim_tile = {"type": kind, "actor": actor, "tile": tile}
            meld["type"] = kind
            meld["tiles"].append(tile)
            meld["tile"] = tile
            meld["consumed"] = consumed
            meld["added_tile"] = tile
        self.frame.last_draw = None
        self.frame.last_discard = None
        self.frame.phase = "awaiting_draw"
        self.pending_kan_actor = actor

    def extract_north(self, data: dict[str, Any]) -> None:
        if self.parameters["nuki"] != "north-own-draw":
            self.fail("unsupported_event", "Nuki is not defined by this record module")
        self.phase("awaiting_discard")
        actor = self.seat(data.get("actor"))
        self.turn(actor)
        if self.frame.last_draw is None or self.frame.last_draw["actor"] != actor:
            self.fail("nuki_order_conflict", "North extraction requires the actor's preceding draw")
        tile = self.tile(data.get("tile"), known=True)
        if tile != "N":
            self.fail("rule_event_conflict", "This record module extracts only North")
        self.consume(actor, tile)
        self.frame.nuki[actor].append({"actor": actor, "tile": tile})
        self.frame.last_draw = None
        self.frame.last_discard = None
        self.frame.phase = "awaiting_draw"
        self.pending_nuki_actor = actor
        if self.parameters.get("rob_north"):
            self.frame.claim_tile = {"type": "nuki", "actor": actor, "tile": tile}

    def resolve_robbery(self, target: int) -> None:
        claim = self.frame.claim_tile
        if claim is None or claim["actor"] != target:
            self.fail("unsupported_transition", "No supported robbery window is open")
        # The shared winning copy leaves the proposed meld exactly once, including multi-ron.
        if claim["type"] == "added_kan":
            assert self.prior_pon is not None
            position, pon = self.prior_pon
            self.frame.melds[target][position] = pon
        else:
            self.frame.nuki[target].pop()

    def accept_riichi(self, data: dict[str, Any]) -> None:
        self.phase("awaiting_draw")
        actor = self.seat(data.get("actor"))
        if self.frame.riichi_accepted[actor]:
            self.fail("riichi_order_conflict", "Riichi deposit was already accepted")
        if actor not in self.declaration_discarded:
            self.fail("riichi_order_conflict", "Riichi acceptance requires declaration and discard")
        assert self.frame.scores is not None and self.frame.riichi_sticks is not None
        deltas = [-self.deposit if player == actor else 0 for player in range(self.players)]
        scores = self.frame.scores.copy()
        scores[actor] = self.integer(scores[actor] - self.deposit, "score")
        if "deltas" in data and self.vector(data["deltas"], "deltas") != deltas:
            self.fail("score_conflict", "Riichi acceptance delta must express exactly one deposit")
        if "scores" in data:
            if self.vector(data["scores"], "scores") != scores:
                self.fail("score_conflict", "Riichi acceptance scores conflict with its deposit")
            self.frame.source_scores = list(scores)
        self.frame.scores = scores
        self.frame.riichi_sticks = self.integer(self.frame.riichi_sticks + 1, "riichi sticks")
        self.last_known_pool = self.frame.riichi_sticks
        self.frame.riichi_accepted[actor] = True

    def settle(self, kind: str, data: dict[str, Any]) -> None:
        before = self.frame.scores
        deltas = self.vector(data["deltas"], "deltas") if "deltas" in data else None
        scores = self.vector(data["scores"], "scores") if "scores" in data else None
        if before is not None and deltas is not None:
            expected = [
                self.integer(score + delta, "score")
                for score, delta in zip(before, deltas, strict=True)
            ]
            if scores is not None and expected != scores:
                self.fail("score_conflict", "Source scores and deltas disagree")
            scores = expected
        elif before is not None and scores is not None:
            deltas = [after - old for after, old in zip(scores, before, strict=True)]
        assert self.total_budget is not None and self.last_known_pool is not None
        if deltas is not None:
            awarded = sum(deltas)
            if (kind == "draw_end" and awarded != 0) or awarded < 0 or awarded % self.deposit:
                self.fail(
                    "score_conservation", "Settlement does not conserve scores plus riichi pool"
                )
            if awarded > self.last_known_pool * self.deposit:
                self.fail("score_conservation", "Settlement awards more deposits than available")
            # After a missing winner's settlement, only an upper bound on the pool remains.
            self.last_known_pool -= awarded // self.deposit
        if scores is None:
            self.frame.settlement_knowledge = "missing"
            self.frame.scores = None
            self.frame.riichi_sticks = None
            return
        remainder = self.total_budget - sum(scores)
        if (
            remainder < 0
            or remainder % self.deposit
            or remainder > self.last_known_pool * self.deposit
        ):
            self.fail(
                "score_conservation", "Current source scores conflict with the conserved pool"
            )
        self.frame.riichi_sticks = remainder // self.deposit
        self.last_known_pool = self.frame.riichi_sticks
        self.frame.scores = scores
        if "scores" in data:
            self.frame.source_scores = deepcopy(scores)
        self.frame.settlement_knowledge = "known"

    def apply(self, event: Event) -> None:
        self.event = event
        kind, data = event.type, event.data
        revealed_draw = None
        if kind not in _EVENTS:
            self.fail("unsupported_event", f"Replay does not support event type {kind!r}")
        if kind == "start_game":
            self.phase("initial")
            self.frame.phase = "game_started"
        elif kind == "start_hand":
            self.start_hand(data)
        elif kind == "draw":
            self.draw(data)
        elif kind == "discard":
            self.discard(data)
        elif kind in ("chi", "pon", "open_kan"):
            self.call(kind, data)
        elif kind in ("closed_kan", "added_kan"):
            self.kan(kind, data)
        elif kind == "nuki":
            self.extract_north(data)
        elif kind == "riichi_declared":
            self.phase("awaiting_discard")
            actor = self.seat(data.get("actor"))
            self.turn(actor)
            if self.frame.riichi_declared[actor]:
                self.fail("riichi_order_conflict", "Duplicate riichi declaration")
            if any(meld["type"] != "closed_kan" for meld in self.frame.melds[actor]):
                self.fail("riichi_order_conflict", "Riichi requires a closed hand")
            self.frame.riichi_declared[actor] = True
        elif kind == "riichi_accepted":
            self.accept_riichi(data)
        elif kind == "dora":
            self.phase("awaiting_draw", "awaiting_discard")
            self.frame.indicators.append(self.tile(data.get("tile"), known=True))
            self.frame.claim_tile = None
        elif kind == "win":
            self.phase("awaiting_draw", "awaiting_discard", "settlement")
            actor, target = self.seat(data.get("actor")), self.seat(data.get("target"))
            if actor in self.winners:
                self.fail("settlement_order_conflict", "The same actor cannot win twice in a hand")
            if self.winners:
                if target != self.win_target or target == actor or target in self.winners:
                    self.fail(
                        "settlement_order_conflict", "Multiple wins require the same discard target"
                    )
            elif actor == target:
                self.phase("awaiting_discard")
                self.turn(actor)
                if self.frame.last_draw is None:
                    self.fail("win_order_conflict", "Self-draw win requires a preceding draw")
            else:
                self.phase("awaiting_draw")
                if target in (self.pending_kan_actor, self.pending_nuki_actor):
                    self.resolve_robbery(target)
                else:
                    last = self.frame.last_discard
                    if last is None or last["actor"] != target:
                        self.fail(
                            "win_order_conflict", "Discard win requires the latest discard target"
                        )
            if self.winners and self.match.get("multi_ron") == "head_bump":
                self.fail("rule_event_conflict", "Head bump permits only one winner")
            if len(self.winners) == 2 and self.match.get("triple_ron") in ("abort", "head_bump"):
                self.fail("rule_event_conflict", "Declared rules exclude three committed winners")
            last_tile = (
                self.frame.last_draw
                if actor == target
                else self.frame.claim_tile or self.frame.last_discard
            )
            if "tile" in data:
                tile = self.tile(data["tile"], known=True)
                if last_tile is not None and last_tile["tile"] not in (tile, "?"):
                    self.fail(
                        "win_tile_conflict", "Winning tile conflicts with the preceding event"
                    )
                if actor == target and last_tile is not None and last_tile["tile"] == "?":
                    revealed_draw = tile
            # Nonempty ura reports refer to the same physical slots across all winners.
            # Keep this ledger private, independent of the exposed frame indicators.
            ura = data.get("ura_indicators", [])
            if not isinstance(ura, list):
                self.fail("invalid_value", "Ura indicators must be a list")
            if ura:
                if self.ura and self.ura != ura:
                    self.fail("ura_conflict", "Winners disagree on shared ura indicators")
                self.ura = [self.tile(value, known=True) for value in ura]
            self.settle(kind, data)
            self.winners.add(actor)
            self.win_target = target
            self.frame.phase = "settlement"
            self.frame.current_actor = None
        elif kind == "draw_end":
            self.phase("awaiting_draw", "awaiting_discard")
            self.frame.claim_tile = None
            self.settle(kind, data)
            self.frame.phase = "settlement"
            self.frame.current_actor = None
        elif kind == "end_hand":
            self.phase("settlement")
            self.frame.phase = "between_hands"
            self.frame.current_actor = None
            self.frame.last_draw = None
            self.frame.last_discard = None
        elif kind == "end_game":
            self.phase("between_hands", "game_started")
            self.frame.phase = "game_ended"
        self.counts(revealed_draw)


def replay(record: Record | NativeRecord) -> Iterator[Frame]:
    """Yield copied snapshots; unknown semantics never receive a replay pass."""
    for frame in _frames(record):
        yield deepcopy(frame)


def _preflight(record: Record | NativeRecord) -> Record | NativeRecord:
    """Freeze the input and check its entire suffix before releasing training data."""
    from omi.validation import validate

    snapshot = deepcopy(record)
    validate(snapshot, levels=("schema", "references")).raise_for_errors()
    for _ in _frames(snapshot, validated=True):
        pass
    return snapshot


def _checked_frames(record: Record | NativeRecord) -> Iterator[Frame]:
    yield from _frames(_preflight(record), validated=True)


def _frames(record: Record | NativeRecord, *, validated: bool = False) -> Iterator[Frame]:
    """Borrow mutable state until the next step. Never expose it through public APIs."""
    from omi.types import NativeRecord
    from omi.validation import supported_rules, validate

    if record.extensions:
        raise OMIError("unsupported_extension", "Replay has no registered extension semantics")

    if isinstance(record, NativeRecord):
        if not validated:
            validate(record, levels=("schema", "references")).raise_for_errors()
        machine = _native_machine(record.rules)
    else:
        if not supported_rules(record.rules):
            raise OMIError(
                "unsupported_rules", "Replay only executes the exact riichi4-standard preset"
            )
        machine = _Replay()
    for event in record.events:
        _advance(machine, event)
        yield machine.frame


def _native_machine(rules: RuleProfile) -> _Replay:
    from omi.rules import public_rule_context, resolve_module

    module = resolve_module(rules, "record")
    return _Replay(
        players=module["players"],
        parameters=module["parameters"],
        tile_counts=module["tile_counts"],
        public_rules=public_rule_context(rules),
    )


def _advance(machine: _Replay, event: Event) -> None:
    from omi.observation import HISTORY_LIMIT, project_history

    machine.apply(event)
    for player in range(machine.players):
        visible = project_history(event.type, event.data, player, players=machine.players)
        machine.frame.visible_history[player].append(visible)
        del machine.frame.visible_history[player][:-HISTORY_LIMIT]
        machine.frame.visible_revisions[player] += 1
