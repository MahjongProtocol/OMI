# Riichi SDK

Use this guide for a policy, simulator, replay viewer or training loader.
The commands run from an OMI checkout with Python 3.11+ and uv.
Install the scoring extra for hand values, shanten and ledgers.

```sh
uv sync --locked --all-extras
uv run omi validate conformance/double-chankan.json --copies --shapes --learning
uv run omi validate conformance/north-claim.json --shapes
```

## Choose the game and the objective independently

Specify what the table allows. Separately specify what a policy values.
The [rule contract](../spec/v0.2/rules.md) lists supported parameters.
The presets below are examples and make no platform certification claim.

```python
from pathlib import Path
import omi

rules = omi.riichi_rules(
    players=4,
    red_fives=True,
    hand={"open_tanyao": True, "kiriage": False, "double_wind_pair_fu": 2},
    match={"length": "south", "starting_points": 25000, "multi_ron": "all", "triple_ron": "abort"},
    kan_dora="delayed_open",
)
plain = omi.Objective.builtin("1146")
bonus = omi.Objective.builtin("1146", chip_pt=3)
assert plain.ref != bonus.ref
assert rules.modules["record"]["revision"] == "2"
```

For a three-seat record use `omi.riichi_rules(players=3, rob_north=True)`
only when the rules permit that claim. Set `red_fives=False` for a
plain inventory. `scoring=False` omits both scoring modules. Use
`dealer_first_discard="always_hand"` only for sources that force this
display before any call, kan or North extraction.

Write a resolved profile to use with a local RiichiLab-style log.

```sh
uv run omi rules compose --players 4 --kan-dora delayed_open --output rules.json
uv run omi convert game.jsonl --dialect riichilab-log-v1 --rules rules.json --output game.omi.json
uv run omi export game.omi.json --format seat-streams --objective 1146 --chip-pt 3 --output training.json
```

Use a directory with unused filenames. Replace `game.jsonl` with a log
you have permission to use. For custom settings, `--hand` and `--match`
accept local JSON parameter objects. An objective can be a preset or a
complete [JSON snapshot](../schemas/0.2.0-draft.1/objective.schema.json).

## Connect a policy to one seat

This example uses a controlled two-choice exercise. In production the
environment supplies all offered actions. Keep the host, tickets and
private archive outside the policy process.

```python
game = omi.read_record(Path("conformance/riichi-held.json"))
host = omi.RiichiSession(game.rules, 0, objective=bonus)
host.feed(game.events[:3])
ticket = host.request(
    [
        {"type": "discard", "tile": "7m", "tsumogiri": True},
        {"type": "discard", "tile": "7m", "tsumogiri": False},
    ]
)
inputs = ticket["input"]
assert inputs["remaining_draws"] == 69
assert inputs["objective"]["chip_pt"] == 3
selection = next(i for i, action in enumerate(inputs["candidates"]) if not action["tsumogiri"])
proposal = host.submit(ticket["request_id"], selection)
assert proposal["tile"] == "7m" and not proposal["tsumogiri"]
```

Submitting a proposal leaves the table unchanged. Save the engine's
actual response status before feeding subsequent events. For example,
the synthetic exercise applied the chosen action.

```python
receipt = host.evidence(ticket["request_id"], basis="simulation", resolution="applied")
assert receipt == game.analyses[0]
host.feed(game.events[3:])
omi.audit_learning(game).raise_for_errors()
```

The [local agent binding](../spec/v0.2/agent.md) also works over stdin
and stdout. With Node.js installed, run the same exercise from JavaScript.

```sh
uv run node examples/interop/local_policy.mjs python
```

## Compare the same policy under different objectives

For each objective, ask the policy to evaluate the same offers again. The
example uses illustrative distributions. In a model integration, pass
only `turn["input"]` to the policy and return amounts in the candidate
order it received. Only the trusted host has the ticket.

```python
import copy

comparison = copy.deepcopy(game)
for goal, amounts in [
    (plain, [40, 60]),
    (omi.Objective.builtin("2246"), [55, 45]),
    (bonus, [51, 49]),
]:
    session = omi.RiichiSession(game.rules, 0, objective=goal)
    session.feed(game.events[:3])
    turn = session.request(inputs["candidates"])
    prediction = session.prediction(
        turn["request_id"],
        {
            "model_ref": {"id": "example.shared", "revision": "1"},
            "perspective": "actor",
            "metric": "selection_probability",
            "scale": 100,
            "amounts": amounts,
        },
    )
    comparison.analyses.append(prediction)
omi.audit_learning(comparison).raise_for_errors()
row = next(omi.iter_decisions(comparison))
assert len(row["predictions"]) == 3
assert row["observation"] == inputs["observation"]
```

The recorded response is unchanged. For an expected return, use
`metric="action_value"`, `horizon="game"` and a unit such as `total_pt`.
The simulator's `BoundTurn.prediction(estimate)` exposes the same operation.
Keep the original lossless outputs separately if scaling loses precision.

## Train from a recorded game

```python
pack = omi.training_bundle(game, objective=bonus)
sample = pack["decisions"][0]
visible = pack["streams"][sample["actor"]][: sample["revision"]]
assert visible[-1]["event"]["type"] == "draw"
assert sample["discard_origin"]["choice"] == "explicit"
step = next(omi.iter_transitions(game, 0, scope="game"))
assert step["terminated"]["value"] is True
```

The bundle contains every seat. Select one seat and its causal prefix.
Commitments, response labels, future outcomes and predictions stay separate.
Use the `explicit` label for a voluntary choice between identical faces.
Unobserved responses cannot establish a pass or a full legal set.

With the scoring extra, `omi.hand_features(view, discard="7m")` on a
fourteen-tile equivalent returns regular, seven-pair and orphan distances
plus improving faces. A thirteen-tile equivalent needs no discard argument.
Unseen counts exclude visible copies. They include tiles that might be in
opponents' hands or the dead wall. They cannot predict the live wall exactly.
An incomplete visible tile needed for this calculation blocks the feature.

`omi.iter_teacher_targets(game, 0)` exposes privileged labels for auxiliary
supervision only. Keep its output in a separate training branch, inaccessible
at inference. Branch estimates and probability distributions use the
[learning contract](../spec/v0.2/learning.md#riichi-training-interfaces).

## Recompute ordinary ron and chip transfers

```python
claims = omi.read_record(Path("conformance/double-chankan.json"))
charges = omi.ron_ledger(claims)["hands"][0]
assert charges["computed_deltas"] == [0, -20000, 13000, 8000]
assert charges["matches_source"]
ledger = omi.chip_ledger(claims, responsibility={"e16": None, "e17": None})
assert ledger["net_chips_x2"] == [0, -10, 8, 2]
scores = [25000, 5000, 37000, 33000]
outcome = bonus.outcome(claims, final_scores=scores, net_chips_x2=ledger["net_chips_x2"])
assert outcome["policy_ref"] == bonus.ref
```

Here each `None` explicitly declares no responsible seat. The example's
terminal scores are supplied as adjudicated input, with the accepted
deposit included once. The CLI accepts the same seat-ordered final scores
and integer half-chip counts.

```sh
uv run omi settle conformance/double-chankan.json --objective 1146 --chip-pt 3 --final-scores 25000 5000 37000 33000 --net-chips-x2 0 -10 8 2
```

## Run a separate simulator

The optional [RiichiEnv 0.4.12](https://github.com/smly/RiichiEnv/releases/tag/v0.4.12)
bridge maps the environment's own legal actions to canonical OMI options.
The simulator is installed only for the example command. The reference
SDK contains no simulator, trained model or online connector.

```sh
uv run --with riichienv==0.4.12 python examples/riichienv_loop.py --players 4 --rule tenhou --seed 48 --verify-repeat
uv run --with riichienv==0.4.12 python examples/riichienv_loop.py --players 3 --rule mjsoul --seed 88
uv run --with riichienv==0.4.12 python examples/paired_rollout.py
```

The first two commands compare each policy's decision-time observation with
the replayed view. Each seat has its own seeded random stream. Compare
`trajectory_sha256` across repeated runs of the same setup to detect changes
in the full simulated log. The first command checks this automatically.
The last command clones one starting position and plays each candidate
through the game under a simple continuation policy. It keeps
the alternatives apart from the unmodified root. A single world cannot
establish a strategy's strength. Pin engine version, initial state source,
continuation policy, objective and randomization plan before comparing runs.
