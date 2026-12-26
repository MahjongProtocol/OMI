# Native profiles and exchange — 0.2.0-draft.1

The native wire revision separates record transitions, hand value and settlement
modules. It is an experimental OMI contract, not an accredited standard or a
certified implementation of an organization's rulebook. The SDK also reads and
writes legacy `0.1.0-draft.1` records; reading never silently migrates them.

Use Python 3.11+ and the committed `uv.lock`. Node.js is needed only for the
separately implemented exchange/label reader. Install the optional local scoring
provider explicitly:

```sh
uv sync --extra scoring
uv run --locked --extra scoring python tools/verify_native.py
```

The verifier uses temporary files and runs CLI commands from an unrelated working
directory. A core-only installation can run `tools/verify_native.py --core-only`;
that mode requires the scoring extra to be absent and verifies typed dependency
unavailability without installing it.

## Inspect rule modules and stable identities

```sh
uv run omi rules list
uv run omi rules show riichi4-reference
uv run omi rules show riichi4-fu2
uv run omi rules show riichi4-no-open-tanyao
uv run omi rules show riichi3-reference
uv run omi catalog lookup omi.riichi.award.riichi
uv run omi catalog labels omi.riichi.award.riichi
uv run omi catalog labels omi.riichi.award.riichi --language ja
uv run omi catalog lookup --provider mahjong-python --provider-version 2.0.0 --native-id 1
```

`rules list` reports support separately for `record`, `hand_value` and
`settlement`. These are reviewed semantic dependencies, not an assertion that an
optional provider is installed or that complete game legality is implemented.
`capabilities` preserves the legacy `format_version` field and separately reports
`current_format_version` and `supported_format_versions`.

Concept IDs and definition references remain identical under Chinese, Japanese
and English labels. Native numeric IDs resolve only with their provider/version
and binding revision. Unknown native IDs return an unresolved result; display
names and aliases never identify executable rules.

## Convert or migrate explicitly

```sh
mkdir -p /tmp/omi-native-work
uv run omi convert fixtures/mjai/mortal-normal.jsonl --dialect mortal-event-v1 --rules builtin:riichi4-reference --output /tmp/omi-native-work/native.jsonl --report-output /tmp/omi-native-work/conversion.json
uv run omi validate /tmp/omi-native-work/native.jsonl
uv run omi observe /tmp/omi-native-work/native.jsonl --player 0
uv run omi export /tmp/omi-native-work/native.jsonl --dialect mortal-event-v1 --output /tmp/omi-native-work/events.jsonl
```

Every import requires a dialect and rule snapshot. The three other native preset
names are `builtin:riichi4-fu2`, `builtin:riichi4-no-open-tanyao` and
`builtin:riichi3-reference`. A player count does not identify a source dialect;
the original and Mortal dialects remain four-seat only. The
[Riichi SDK](riichi-sdk.md) supports `riichilab-log-v1` with three or four seats.

Event JSON can round trip through the supported same-dialect adapter. Its report
states that mjai does not carry the OMI profile snapshot and requires external
rules. Unrepresentable analyses/extensions still fail export by default; explicit
`--loss-policy allow` produces a loss report.

For an existing legacy OMI file:

```sh
uv run omi convert fixtures/mjai/mortal-normal.jsonl --dialect mortal-event-v1 --rules builtin:riichi4-standard --output /tmp/omi-native-work/legacy.json
uv run omi migrate /tmp/omi-native-work/legacy.json --output /tmp/omi-native-work/migrated.jsonl --report-output /tmp/omi-native-work/migration.json
```

Migration reports the original wire and rule snapshot. It preserves source
events, assertions and existing analyses. It does not reclassify old analyses as
native results or certify equivalent implementation algorithms. Selecting a
different rule meaning during migration is rejected. Output paths cannot replace
the input, rules input or another declared output, including filesystem aliases.

## Evaluate actual Fu policies and inspect evidence

```sh
uv run --extra scoring omi score fixtures/native-scoring/fu2-request.json
uv run --extra scoring omi score fixtures/native-scoring/fu4-request.json
uv run --extra scoring python examples/native_workflow.py --output-dir /tmp/omi-native-demo
```

The synthetic request exercises an actual double-wind-pair difference: Fu2
produces 40 fu and the reference Fu4 profile produces 50 fu. The adapter applies
the requested policy inside each candidate interpretation before selection.
Results carry stable awards, units, module/profile references, candidate evidence
and a Fu trace; they do not claim stock provider support for the altered policy.
The demo writes independent result files, a migrated archive, its migration
report and an enriched archive. Use an output directory without existing demo
files.

```sh
uv run omi report /tmp/omi-native-demo/enriched-native.json
uv run omi report /tmp/omi-native-demo/enriched-native.json --format markdown --output /tmp/omi-native-demo/report.md
```

Source han/fu/yaku assertions and settlement balances appear separately from
derived awards/totals, Fu evidence, missing reasons and conflicts. Enrichment adds
versioned analyses and preserves source scores. Missing conditions, unsupported
modules and missing provider dependencies remain typed failures without invented
zero values. Hand-value-only requests can explicitly request `operations:
["hand_value"]` without declaring a settlement module; no payment is fabricated.

## Three-player record projection

```sh
uv run omi validate fixtures/riichi3/nuki-source-settlement.json
uv run omi observe fixtures/riichi3/nuki-source-settlement.json --player 2 --event-index 3
uv run omi enrich fixtures/riichi3/nuki-source-settlement.json
```

This profile declares a 108-tile inventory, no chi and an explicit North
extraction followed by the same actor's replacement draw. Views contain three
seats, public extractions and trusted semantic rule context. Source/player names,
profile naming/provenance, concealed opponents' hands and unexposed indicators
remain excluded from actor input. The profile defines only record semantics:
three-player hand value and payments are unsupported, and source balances are
preserved. These named revision-1 examples do not handle robbery. Use
the [revision-2 constructor](riichi-sdk.md) for recorded North or added-kan claims.

## Separately implemented exchange reader

```sh
node examples/interop/read_native.mjs /tmp/omi-native-demo/fu2-result.json --language zh-Hans
node examples/interop/read_native.mjs /tmp/omi-native-demo/fu2-result.json --language ja
node examples/interop/read_native.mjs /tmp/omi-native-demo/fu2-result.json --language en
node examples/interop/read_native.mjs /tmp/omi-native-demo/migrated-native.jsonl
```

The Node.js reader reads packaged JSON definitions directly and never imports or
invokes Python or a scoring engine. It checks native headers, references,
built-in identity consistency and canonical award/label exchange. It explicitly
reports `exchange-and-label-lookup-only` and `scoring_verified: false`. Unknown
native bindings stay unresolved. This is an independently authored implementation
within the OMI project, not evidence of external adoption or independent scoring
certification. Use `--resources DIR` to select an installed wheel's resource
directory when validating packaged resource exchange.

## Offline training

Use one original source game per split unit. Preserve the rule snapshot and
record the simulator, version and seed whenever a game is generated. Keep all
seats and duplicate source representations together. These examples use the
project's synthetic fixture and require no training framework.

```python
from pathlib import Path
from omi import (
    RuleProfile,
    import_mjai,
    iter_dataset,
    iter_decisions,
    iter_outcomes,
    iter_visible_events,
)

record = import_mjai(
    Path("fixtures/mjai/mortal-normal.jsonl"),
    dialect="mortal-event-v1",
    rules=RuleProfile.builtin("riichi4-reference"),
).record

for row in iter_dataset([record]):
    if row["type"] == "skipped":
        print(row["skipped"]["reason"])
        continue
    sample = row["sample"]
    inputs = sample["observation"]
    label = sample["action"]["tile"], sample["action"]["tsumogiri"]
    assert inputs["public_rules"]["players"] == 4

# The ordinal is local to this seat. Store each visible entry once.
seat = 0
stream = iter_visible_events(record, seat)
decision = next(d for d in iter_decisions(record, include_observation=False) if d["actor"] == seat)
prefix = [next(stream) for _ in range(decision["revision"])]
assert prefix[-1]["event"]["type"] == "draw"
assert decision["action"]["tile"] == "5mr"
assert decision["evidence"] == {"state": "missing"}
hand, game = iter_outcomes(record)
assert game["riichi_sticks"] == {"state": "known", "value": 1}
```

For sequential models, process each seat's stream once and align on the
pre-action revision. Only the **prefix** belongs in the actor input. Full
records, eligibility checks, evidence, outcome vectors and future labels are
private to the data pipeline. Missing responses stay missing. An incomplete
own hand can appear in a decision row. The discard exporter quarantines it.

To verify explicit response logs, attach an analysis to a copy of the
record. This synthetic example records an offered hand discard and a draw
discard. Its author supplies the choices and response.

```python
from copy import deepcopy

logged = deepcopy(record)
draw = {"type": "discard", "tile": "5mr", "tsumogiri": True}
held = {"type": "discard", "tile": "E", "tsumogiri": False}
logged.analyses.append(
    {
        "type": "learning.decision.experimental.v1",
        "event_ref": logged.events[2].event_id,
        "actor": 0,
        "basis": "simulation",
        "resolution": "applied",
        "candidates": {"state": "known", "value": [held, draw]},
        "response": {"state": "known", "value": draw},
    }
)
assert next(iter_decisions(logged))["evidence"]["value"]["response"]["value"] == draw
```

For a long export, use a new output directory. Inspect both counts in the
manifest. Each JSONL row contains either a sample or a quarantine reason.
The CLI publishes the completed directory together.

```sh
uv run omi export /tmp/omi-native-work/native.jsonl --format observed-discards-jsonl --output /tmp/omi-native-work/training
```

Use `omi validate FILE --shapes` for structural waits and wins, and
`omi validate FILE --copies` when [complete physical IDs](../spec/v0.2/rules.md#physical-copies)
are available. Neither is implied by ordinary validation. For a native game
whose full hand histories meet the [condition assumptions](../spec/v0.2/scoring.md#four-player-condition-derivation),
`uv run --extra scoring omi enrich FILE --derive-conditions --hand-value-only`
calculates each winner separately without assigning payments. Check every
analysis status. A record-only ruleset cannot supply hand value.


### Check a complete example

The controlled seven-of-characters pair in the [exchange cases](../conformance/README.md)
includes known starting hands, source copy identities and two explicitly
offered options. The first command checks all three optional layers.

```sh
uv run omi validate conformance/riichi-held.json --copies --shapes --learning
uv run --extra scoring omi enrich conformance/riichi-held.json --derive-conditions --hand-value-only
```

Use `iter_transitions(record, seat, scope="game")` for a return defined
over a whole match. An intermediate hand end contributes an outcome
without ending the episode. Use `scope="hand"` when each hand is a task.
An unfinished log has unknown termination status unless you have evidence
for an explicit cutoff. See [recorded transitions](../spec/v0.2/learning.md#recorded-transitions).

[Model estimates](../spec/v0.2/learning.md#model-predictions) are bound
to exact recorded candidates. A teacher with private information must
declare that perspective. Always pass just `transition["decision"]["observation"]`
to the policy, never the transition or prediction object.
