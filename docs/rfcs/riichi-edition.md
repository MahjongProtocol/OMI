# RFC · Riichi record revision 2 and agent exchange

Status **Draft for public review** · Editor [Ruifeng-Zhang](https://github.com/Ruifeng-Zhang)
Target OMI 0.3 · Native envelope `0.2.0-draft.1`

## Problem

A single action can span a declaration, an opportunity for other seats to
respond and a committed outcome. A recorded tile may be a physical choice
or a display convention. Treating every event preceding a discard as known
before submission can also disclose a delayed kan indicator to a learner.

The [RiichiLab action protocol](https://riichi.dev/docs/protocol) distinguishes
offers, responses and defaulted actions. [RiichiEnv 0.4.12](https://github.com/smly/RiichiEnv/releases/tag/v0.4.12)
describes differences in indicator timing, North claims, seeded play and
observations. These sources motivate the problem. They do not certify OMI.

## Proposal

Retain the archive and existing record module. Opt into
[record revision 2](../../spec/v0.2/rules.md#record-module-omiriichirecord2)
to express the additional claims, inventories and timing. Keep declared
match context independent of the [policy objective](../../spec/v0.2/objectives.md).
Use a [local seat interface](../../spec/v0.2/agent.md) and explicit
[learning profiles](../../spec/v0.2/learning.md). No model weights,
executable rule payloads or online service are required.

A shared action index across all variants would constrain future options
and lose some physical choices. A private engine snapshot as a policy
input would reveal hidden state. A raw event index alone cannot express
the distinction between decision time and commitment time.

## Compatibility and review

Older readers must refuse execution of an unknown semantic revision.
Keep original records and rebuild derived caches under the selected
interpretation. See [migration](../migration.md) and
[interchange cases](../../conformance/README.md). Contributors must have
rights to shared examples. Use original synthetic fixtures, test hidden-world
invariance and disclose any shared engine in compatibility reports.

Public feedback is invited through [issues](https://github.com/MahjongProtocol/OMI/issues).
Review is pending. Priority questions include independent mask verification,
partial liability, robbed closed kan and cross-engine visibility at delayed
reveals. No vote, third-party adoption or stable status is asserted.
