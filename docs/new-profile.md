# Adding a rules family

Start with one complete example and one ambiguity that the existing
modules cannot resolve. Write down the family, edition, sources and
explicit local overrides. Use only material you can share.

## Archive first

The [envelope](../spec/v0.2/core.md) can carry an unfamiliar game. Choose
a namespaced profile ID and a revision, an inventory reference, the player
count and the record module with its resolved parameters. Keep the required
`core.record` declaration. Attribute the source in archive metadata.

Try [a sixteen-tile setup](../conformance/flower-replacement.json),
[a game continuing after a win](../conformance/exchange-and-continue.json)
and [a two-seat wildcard exercise](../conformance/wildcard-study.json).
The archive checker verifies identity and order while leaving unfamiliar
event meanings to their author.

```sh
uv run omi validate conformance/flower-replacement.json --archive-only
node examples/interop/read_native.mjs conformance/flower-replacement.json
```

The ordinary replay validator must refuse these examples. Never import
them under a riichi profile to make validation succeed.

## Propose execution in small steps

| Topic | Include with the proposal |
| --- | --- |
| Inventory | Exact counts, red or special variants, wildcards, flowers, replacements and physical identity rules |
| State | Initial holdings, dealer, draw sources, active seats, simultaneous exchanges, direction changes, wins and continuation |
| Information | Public facts, each seat's own facts, private prompts, concealed pieces, delayed reveals and equivalent hidden-world tests |
| Choices | Trigger boundary, eligible seats, candidate identity, simultaneous claims, priority, explicit passes, timeouts and rejected replies |
| Value | Named patterns, overlapping definitions, thresholds, units, rounding and audit evidence |
| Settlement | Per-payer transfers, pools, penalties, repeated winners, final adjustments and invariants |
| AI | Which decisions were observed, forced or unavailable, objective and horizon, private teacher data, replay truncation and loss reports |

Attach a positive case, an impossible case, a partial record, a hidden-state
pair and a counterexample to an unsafe conversion. Discuss [the proposal](rfcs/template.md)
with implementers and people who play the named rules. Record variants
and disagreements. Add code only through a reviewed local module with its
own operation-specific capability declaration. The record itself cannot
load code or contact a service.

## Reference points

The [EMA competition rules](https://mahjong-europe.org/portal/images/docs/mcr_EN.pdf)
illustrate why flower replacement needs distinct treatment. A published
[regional game implementation](https://mahjongo.com/zh/sichuan) illustrates
choice of suit and continuation after a win. [RiichiLab's protocol](https://riichi.dev/docs/protocol)
distinguishes action requests, receipts and defaulted replies. These are
examples of requirements that different profiles might have. No OMI
example asserts certification by a rules body or source platform.
