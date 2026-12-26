# OMI interchange cases

All examples here are synthetic, project-authored and covered by the
[Apache-2.0 license](../LICENSE). They contain no external game logs.
The names starting with `example.` are illustrative and have no executable
registry entry.

Use [cases.json](cases.json) as a test index. Paths are relative to that
file inside the distribution. Each case declares its highest expected
operation for the reference implementation. Do not infer a pass for an
operation you did not implement.

| Scope | Required behavior |
| --- | --- |
| `invalid` | Reject the archive. The index names the reference error. Compare the violated invariant if your implementation uses different codes. |
| `archive` | Accept the envelope and references. Preserve all payloads during JSON and JSONL round trips. Refuse to infer riichi transitions or seat views. |
| `replay` | Accept the archive and declared transitions. A projection implementation should also reproduce `first_view` for the actor before the first decision. |

## Cases worth checking first

- [Drawn copy](riichi-draw.json) and [held copy](riichi-held.json) share the
  same [decision-time view](riichi-before-discard.json). The controlled
  simulator offered two distinct sevens. The committed discard and the
  winner's copy reference must agree. The hand has seven pairs. Under the
  reference assumptions its value is 2 han, 25 fu and 1,600 points on ron.
- [North extraction](../fixtures/riichi3/nuki-source-settlement.json) uses
  three seats and a replacement draw. The [first view](sanma-before-nuki.json)
  contains no future replacement tile.
- [Flower replacement](flower-replacement.json) carries a sixteen-tile
  setup and distinguishes a hidden draw from a missing discard origin.
  [Exchange and continue](exchange-and-continue.json) has a simultaneous
  transfer and further play after a win. [Wildcard study](wildcard-study.json)
  separates a physical face from its chosen role in a two-seat exercise.
  These short archives demonstrate transport only.
- The four negative cases isolate a duplicate event, invalid seat set,
  sequence gap and dangling analysis reference.

Compare parsed JSON values, keeping array order and knowledge states exact.
Do not compare pretty printing or hash an observer's hidden state.
The index is a minimum exchange suite. It does not establish full game
legality, scoring accuracy across rulebooks or independent certification.

## Report an implementation

Include your language and implementation version, supported operations,
wire and rule revisions, case names and actual results. Mark unimplemented
operations as skipped. Disclose any shared reader or scoring engine. Use
only synthetic inputs in public reports.

## Riichi record revision 2

[Two winners on a proposed upgrade](double-chankan.json) share one red
five. The first seat in claim order earns 12,000 points plus a 1,000
deposit. The second earns 8,000. The payer loses 20,000. The original pon
remains, the proposed kan adds no indicator and the winners' observations
share the same boundary. With no responsible seat, the separate closed-hand
bonus ledger reports `[0, -10, 8, 2]` half-chips.

[Robbed North](north-claim.json) uses a plain three-player inventory.
The next win refers to the extraction proposal. No replacement is drawn.
The source's scores remain assertions. An implementation must not invent
four-player payments for this case.

Both are original synthetic examples under explicit profiles. In an archive
reader without these operations, require envelope preservation and report
the missing execution support.
