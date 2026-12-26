"""Compare first-turn actions under a single hidden state with RiichiEnv 0.4.12."""

from __future__ import annotations

import json
import random
from importlib.metadata import version
from typing import Any

import omi
from omi.adapters.riichienv import bind


def play_branch(
    root: Any, obs: Any, rules: omi.RuleProfile, objective: omi.Objective, index: int
) -> int:
    engine = root.clone()
    # Each policy receives its own simulator observation. No hand or wall is copied into a request.
    turn = bind(omi.RiichiSession(rules, 0, objective=objective), obs)
    turns = engine.step({0: turn.choose(index)})
    randomizers = [random.Random(3300 + seat) for seat in range(4)]
    for _ in range(10000):
        if engine.last_error:
            raise RuntimeError("Rejected rollout action")
        if engine.done():
            result = objective.evaluate(list(engine.scores()))["total_pt"]["value"]
            amount, remainder = divmod(result["amounts"][0] * 1000, result["scale"])
            assert remainder == 0
            return amount
        choices = {}
        for seat, visible in turns.items():
            moves = visible.legal_actions()
            wins = [m for m in moves if json.loads(m.to_mjai())["type"] == "hora"]
            choices[seat] = wins[0] if wins else randomizers[seat].choice(moves)
        turns = engine.step(choices)
    raise RuntimeError("Truncated games have no measured final return")


def main() -> None:
    if version("riichienv") != "0.4.12":
        raise RuntimeError("This example requires riichienv==0.4.12")
    from riichienv import GameRule, RiichiEnv

    rules = omi.riichi_rules(scoring=False, kan_dora="delayed_open", match={"length": "south"})
    objective = omi.Objective.builtin("15-5")
    engine = RiichiEnv(
        game_mode="4p-red-half", seed=37, rule=GameRule.default_tenhou(), validate_actions=True
    )
    obs = engine.reset()[0]
    record = omi.import_mjai(engine.mjai_log, dialect="riichilab-log-v1", rules=rules).record
    turn = bind(omi.RiichiSession(rules, 0, objective=objective), obs)
    evidence = turn.evidence("unresolved")
    options = turn.input["candidates"]
    entries = [
        {"action": choice, "amount": play_branch(engine, obs, rules, objective, i)}
        for i, choice in enumerate(options)
    ]
    record.analyses.extend(
        [
            evidence,
            {
                "type": "learning.branches.experimental.v1",
                "id": "example.pair",
                "event_ref": evidence["event_ref"],
                "actor": 0,
                "basis": "privileged",
                "world": "example.seed.37",
                "randomness": "example.seat-seeds.3300-3303",
                "engine_ref": {"id": "riichienv", "revision": "0.4.12"},
                "policy_ref": {"id": "example.win-or-random", "revision": "1"},
                "objective": objective.to_dict(),
                "horizon": "game",
                "scale": 1000,
                "entries": entries,
            },
        ]
    )
    omi.audit_learning(record).raise_for_errors()
    row = next(omi.iter_decisions(record))
    assert row["observation"] == turn.input["observation"] and "commit_ref" not in row
    assert not list(omi.iter_outcomes(record)) and len(engine.mjai_log) == 3
    print(json.dumps({"branches": len(entries), "root_unchanged": True, "committed": False}))


if __name__ == "__main__":
    main()
