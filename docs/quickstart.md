# Local quickstart

This walkthrough uses the legacy wire `0.1.0-draft.1` with SDK `0.3.0b1`.
For current records see the [native quickstart](native-quickstart.md).
Use Python 3.11 or newer and `uv`. Run commands from this repository root.
This is a local source/wheel install, not a published package or hosted service.

## Install and examine capabilities

```sh
uv sync --frozen --all-extras
uv run omi capabilities
mkdir -p outputs/quickstart
```

Without scoring, use `uv sync --frozen`. The core dependency is JSON Schema;
MahjongRepository `mahjong==2.0.0` is installed only by the `scoring` extra.
Do not install the unrelated PyPI package named `omi`.

## Import, validate and project

The fixture below is newly authored synthetic data, including unknown opponent
tiles. It is a transition example, not a full-game legality benchmark.

```sh
uv run omi convert fixtures/mjai/mortal-normal.jsonl \
  --dialect mortal-event-v1 --rules builtin:riichi4-standard \
  --output outputs/quickstart/normal.omi.jsonl \
  --report-output outputs/quickstart/import-report.json
uv run omi validate outputs/quickstart/normal.omi.jsonl
uv run omi inspect outputs/quickstart/normal.omi.jsonl
uv run omi observe outputs/quickstart/normal.omi.jsonl --player 0 \
  --output outputs/quickstart/player-0.json
```

Validation names the checked layers: `schema`, `references`, `replay`. A passing
report does not establish full game legality. Source/unknown fields remain in
the privileged archive; player observations are new allowlisted objects. They
include own information and public state, hide opponents' concealed hands,
exclude raw source/analysis/IDs/ura, and retain at most 128 recent visible events.

## Score a complete request and inspect missing information

```sh
uv run --extra scoring omi score fixtures/scoring/riichi-ron.json
uv run --extra scoring omi score fixtures/scoring/riichi-ron-ura.json
uv run --extra scoring omi score fixtures/scoring/riichi-missing-ura.json
```

Expected results: respectively 1 han/40 fu/1300 points, 2 han/40 fu/2600 points,
and `insufficient_information`. The third command deliberately exits nonzero
and reports `missing_ura`; it is a successful demonstration of missing handling.
See the [request contract](../spec/scoring.md) and the full fixture JSON for
explicit conditions, winds, indicators, melds and counters.

## Add independent analyses and view an offline report

```sh
uv run omi convert fixtures/mjai/original-scoring.jsonl \
  --dialect mjai-original-v1 --rules builtin:riichi4-standard \
  --output outputs/quickstart/original.omi.json
uv run --extra scoring omi enrich outputs/quickstart/original.omi.json \
  --output outputs/quickstart/original.enriched.json
uv run omi report outputs/quickstart/original.enriched.json --format markdown \
  --output outputs/quickstart/report.md
uv run --extra scoring omi enrich fixtures/scoring/explicit-context-record.json \
  --output outputs/quickstart/conflict.enriched.json
uv run omi report outputs/quickstart/conflict.enriched.json
```

Ordinary imported logs often omit complete special-win flags. Enrichment then
stores an incomplete analysis; it does not guess every missing flag to false.
The explicitly contextualized conflict fixture demonstrates an exact calculation
and separate source disagreement. Reports show source knowledge, derived yaku,
bonus han, fu details/payments when available, and missing reasons. They omit
privileged raw payloads and analysis inputs. The original events remain intact.

## Export and experimental data samples

```sh
uv run omi export outputs/quickstart/normal.omi.jsonl \
  --dialect mortal-event-v1 --output outputs/quickstart/roundtrip.mjai.jsonl
uv run omi export outputs/quickstart/normal.omi.jsonl --format observed-discards \
  --output outputs/quickstart/discards.json
```

Same-dialect shared event fields round trip; mjai cannot embed the complete OMI
rule definition, so keep the external rule preset and conversion report. An
enriched record has extra analyses and normally cannot round trip without loss:

```sh
uv run omi export outputs/quickstart/original.enriched.json \
  --dialect mjai-original-v1 --loss-policy allow \
  --output outputs/quickstart/downgraded.mjai.jsonl \
  --report-output outputs/quickstart/export-report.json
```

Without explicit `allow`, unrepresentable additions fail. The report identifies
`dropped_with_consent`; this is not a universal lossless conversion claim.
Discard samples are experimental imitation inputs before **recorded** discards.
Missing own tiles are quarantined. There are no invented passes, legal-action
masks, RL rewards or termination labels. Group source games and deduplicate
cross-format copies before constructing any train/test split.

## Python API

```python
from pathlib import Path
import omi
from omi.io import read_json

imported = omi.import_mjai(
    Path("fixtures/mjai/mortal-normal.jsonl"),
    dialect="mortal-event-v1",
    rules=omi.RuleSet.default(),
)
omi.validate(imported.record).raise_for_errors()
dataset = omi.build_dataset([imported.record])
assert dataset.samples
scored = omi.score(omi.ScoreRequest.from_dict(read_json(Path("fixtures/scoring/riichi-ron.json"))))
assert scored.status == "success" and scored.payments["main"] == 1300
```

Stream `omi.replay(record)` instead of collecting every internal Frame.
Frames are privileged internal state; give models `omi.observe(frame,
player).to_dict()`. Entire-record acceptance requires consuming replay to its end.

## Verify examples

```sh
uv run --extra scoring python tools/verify_quickstart.py
uv run python examples/inspect_record.py outputs/quickstart/normal.omi.jsonl
uv run --extra scoring python examples/scoring_report.py fixtures/scoring/riichi-ron.json
uv run python examples/export_observations.py outputs/quickstart/normal.omi.jsonl
```

The scripted quickstart uses temporary outputs and checks actual CLI exit codes
and results. Output conflicts with the input, rules file or another output are
rejected. Machine JSON goes to stdout; diagnostic JSON goes to stderr.
