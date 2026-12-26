# Synthetic mjai fixtures

These original fixtures were authored for OMI on 2026-10-02 and contain no real
player identities or platform logs. They use the repository's Apache-2.0 code and
fixture license. Tile assignments and events are test constructions, not an
upstream simulation run or proof of full hand legality.

- `mortal-normal.jsonl`: red tiles, hidden opponent hands/draws, riichi declaration
  and acceptance, and a synthetic terminal score transition. Intended for the CLI
  import, replay, actor projection, and semantic JSON round-trip demonstration.
- `mortal-calls-multi-ron.jsonl`: chi, pon, multiple source win deltas, and an
  explicit hand boundary. Winning hand legality cannot be verified from the
  deliberately concealed hands.
- `original-scoring.jsonl`: a dealer tsumo source assertion with two han, 30 fu,
  red bonus, an explicit empty ura list, and source score deltas. The source result
  is separate from any provider calculation. This fixture includes explicit
  initial scores required by the supported replay subset.
- `mortal-incomplete.jsonl`: a win without tile, scoring detail, or initialization;
  supports archival/missing-state tests and must not pass complete replay.
- `original-no-initial-scores.jsonl`: original-style initialization without scores;
  archival only, because OMI does not silently assume 25000 initial points.
- `mortal-unknown.jsonl`: an uninterpreted scoring extension and unknown event;
  preserved for archive round-trip, blocked for executable replay.

These examples are small transition/format fixtures. They are not a training
dataset, a rules benchmark, or complete conformance evidence for every upstream
dialect or variation.
