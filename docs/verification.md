# Verifying an OMI implementation

Report the [wire revision and operations](../CONFORMANCE.json) you checked.
The [interchange cases](../conformance/README.md) include the expected
success level and failure code for each record. The specification bundle
is sufficient to run those cases in a reader of your own.

## Reference toolkit

Run from the source tree with Python 3.11 or newer, uv and Node.js.

```sh
uv sync --locked --all-extras
uv run --locked --all-extras pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src/omi
uv run --locked --all-extras python tools/verify_native.py
uv run --locked --all-extras python tools/verify_quickstart.py
uv build
```

The [Riichi SDK guide](riichi-sdk.md) includes a local client exercise,
an optional seeded simulator check, and a shared-root rollout. The
simulator is a separate installation. Compare each seat's live input with
its reconstruction after the hand, especially when a kan indicator becomes
visible only as a discard commits.

The CI workflow exercises Python 3.11, 3.13 and 3.14 on Linux. See
[workflow results](https://github.com/MahjongProtocol/OMI/actions) for
the result on a particular commit. The reference reader is tested with
and without the optional scoring dependency. The JavaScript reader
checks native archive links and catalog identity independently of the
Python implementation. Both are developed within the project.

## What to compare

| Operation | Evidence |
| --- | --- |
| Archive | Strict JSON and JSONL, seat sets, event order, identity, opaque fields and analysis links |
| Replay | Impossible tile origins, turn order, melds, declarations, deposits and score continuity |
| Physical identity | Source ID continuity through acquisition, transfer, discard, upgrade and multiple wins |
| Visibility | Unchanged observations when only hidden state, later events, metadata or teacher estimates change |
| Scoring | Complete inputs, rule differences, fu evidence, missing conditions, unsupported payments and conflicts |
| Learning | Action origins, responses, model estimates, episode boundaries, missing outcomes and shard order |

Passing a subset warrants a claim only for that subset. Neither the local
test suite nor a second reader from the same project establishes independent
external adoption or complete game legality.
