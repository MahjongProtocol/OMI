"""Run an offline seeded integration check with riichienv==0.4.12 (installed separately)."""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from hashlib import sha256
from importlib.metadata import version
from typing import Any

import omi
from omi.adapters.riichienv import bind


def policy(data: dict[str, Any], rng: random.Random) -> int:
    """Exercise responses and replacement draws. This is not a playing-strength benchmark."""
    names = [action["type"] for action in data["candidates"]]
    priority = (
        "win",
        "riichi_declared",
        "nuki",
        "closed_kan",
        "added_kan",
        "open_kan",
        "pon",
        "chi",
        "abort_nine",
    )
    choice = next((names.index(k) for k in priority if k in names), rng.randrange(len(names)))
    if "pass" in names and "win" not in names and rng.random() < 0.35:
        return names.index("pass")
    return choice


def fingerprint(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def run(players: int, style: str, seed: int) -> dict[str, Any]:
    if version("riichienv") != "0.4.12":
        raise RuntimeError("This example requires riichienv==0.4.12")
    from riichienv import GameRule, RiichiEnv

    table = GameRule.default_mjsoul() if style == "mjsoul" else GameRule.default_tenhou()
    env = RiichiEnv(game_mode=f"{players}p-red-half", rule=table, seed=seed, validate_actions=True)
    # Only declare settings used here. Other platform rules stay with the engine.
    rules = omi.riichi_rules(
        players=players,
        scoring=False,
        rob_north=players == 3,
        kan_dora="delayed_open",
        dealer_first_discard="always_hand" if table.dealer_first_discard_is_tedashi else "actual",
        match={"length": "south"},
    )
    objective = (
        omi.Objective.builtin("1146", chip_pt=3)
        if players == 4
        else omi.Objective(rank_pt=(25, 0, -25), score_basis=35000)
    )
    sessions = [omi.RiichiSession(rules, i, objective=objective) for i in range(players)]
    observations = env.reset()
    receipts = []
    views = {}
    counts: Counter[str] = Counter()
    # Simultaneous prompts can arrive in any order. One seat's draw from
    # its random stream must not depend on another seat being prompted.
    randomizers = [random.Random(f"omi:{seed}:{seat}") for seat in range(players)]
    for _ in range(10000):
        if env.done():
            break
        moves = {}
        turns = {}
        selected = {}
        for seat, obs in sorted(observations.items()):
            turn = bind(sessions[seat], obs)
            data = turn.input
            index = policy(data, randomizers[seat])
            view = data["observation"]
            assert view["player"] == seat and view["revision"] == len(env.mjai_log)
            views[seat, view["revision"]] = fingerprint(view)
            kind = data["candidates"][index]["type"]
            counts[kind] += 1
            selected[seat] = kind
            moves[seat] = turn.choose(index)
            turns[seat] = turn
        before = len(env.mjai_log)
        observations = env.step(moves)
        if env.last_error:
            raise RuntimeError("Engine rejected a bound action")
        emitted = env.mjai_log[before:]
        for seat, turn in turns.items():
            kind = selected[seat]
            result = "passed" if kind == "pass" else "applied"
            if kind in ("pon", "chi", "open_kan", "win") and not any(
                x.get("actor") == seat and x["type"] in {"pon", "chi", "daiminkan", "hora"}
                for x in emitted
            ):
                if not any(
                    x["type"] in {"pon", "chi", "daiminkan", "hora", "ryukyoku"} for x in emitted
                ):
                    raise RuntimeError("No authoritative resolution for a claim")
                result = "preempted"
            receipts.append(turn.evidence(result))
    if not env.done():
        raise RuntimeError("Simulation did not terminate")
    r = omi.import_mjai(env.mjai_log, dialect="riichilab-log-v1", rules=rules).record
    r.analyses.extend(receipts)
    omi.audit_learning(r).raise_for_errors()
    for d in omi.iter_decisions(r):
        assert d["evidence"]["state"] == "known"
        assert fingerprint(d["observation"]) == views.pop((d["actor"], d["revision"]))
    assert not views
    return {
        "seats": players,
        "simulator_rule": style,
        "seed": seed,
        "trajectory_sha256": fingerprint(env.mjai_log),
        "verified_decisions": len(receipts),
        "actions": dict(counts),
        "visible_prefixes": "equal",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--players", type=int, choices=(3, 4), default=4)
    parser.add_argument("--rule", choices=("tenhou", "mjsoul"), default="tenhou")
    parser.add_argument("--seed", type=int, default=48)
    parser.add_argument(
        "--verify-repeat", action="store_true", help="Repeat and compare the full log"
    )
    args = parser.parse_args()
    result = run(args.players, args.rule, args.seed)
    if args.verify_repeat:
        if result != run(args.players, args.rule, args.seed):
            raise RuntimeError("The same seeded setup produced different games or decisions")
        result["repeat_verified"] = True
    print(json.dumps(result))
