# Synthetic scoring requests

These fixtures were authored for OMI and contain no real player records. Fixture
data is dedicated under CC0-1.0. Expected JSON is an audited provider snapshot,
not independent certification of every rule implemented by that provider.

All requests use South as the seat wind and East as the round wind. The complete
hand is `123456m123p789s55z`, winning on `6m` by ron. It has four sequences,
a white-dragon pair, and a two-sided wait. The only declared yaku is riichi.
Its fu components are 30 for closed ron and 2 for the valued pair, rounded to 40.

- `riichi-ron.json` declares a North exposed indicator and a North ura indicator.
  Both point to East, which the hand does not contain. One han and 40 fu produce
  basic points `40 * 2^(2 + 1) = 320`, then ron `4 * 320`, rounded up to 1,300.
- `riichi-ron-ura.json` changes the actual ura indicator to `1m`. The hand contains
  one `2m`, so bonus han is one, separate from the riichi yaku. Two han and 40 fu
  produce basic points 640, then ron 2,560 rounded up to 2,600.
- `riichi-missing-ura.json` records missing actual ura indicators as null. It must
  return `insufficient_information`, with no payment or exact han result.

Run `omi score fixtures/scoring/riichi-ron.json` with the optional scoring extra
installed. Each matching `.expected.json` file records the current wire result.
The context flags are explicit assertions in these hand requests; the fixtures
do not prove that a riichi declaration or legal ron occurred in an actual game.

`explicit-context-record.json` exercises enrichment with asserted win conditions.
It is deliberately not a full legality proof. Its source result reports 99 han
to exercise conflict preservation: enrichment appends a recomputed analysis and
a han conflict without changing that source value. `conflicts_checked` identifies
the two compared scalar fields, han and fu; yaku and settlement reconciliation
are not implied by that list.
