# OMI roadmap

OMI aims to make one Mahjong record usable by independent clients,
reviewers, tournament tools and learning systems. Each rules community
keeps authority over its own vocabulary and game behavior. A reader should
be able to adopt the smallest useful part and measure its compatibility.

## 0.3 · Riichi edition

The [exchange suite](conformance/README.md) defines a short path for new
readers. A tool can preserve unfamiliar data and verify links without
executing the game. The reference SDK also supports a bounded riichi path
through replay, seat observations, scoring evidence and offline training.
The [Riichi SDK](docs/riichi-sdk.md) supports local policy exchange,
conditional objectives, simulator integration and paired rollout records.
See [current limits](docs/compatibility.md).

## Next milestones

These are proposed work packages. Each requires review and reproducible
evidence before it can enter the supported matrix.

| Priority | Work | Exit criteria |
| --- | --- | --- |
| 1 · Reader interoperability | Invite independently maintained readers and importers. Publish a compatibility report per operation. | An external team can reproduce the exchange cases from the specification alone. Resolve differences in numeric handling, names, unknown fields and loss reports. |
| 2 · Decision fidelity | Compare an event recorder and a rules engine on the same hands. Cover claim priority, temporary and riichi furiten, kuikae, robbed kan and North, delayed kan indicators, timeouts and multiple ron. | Each offered set, response, interruption and committed event is traceable. No inferred private passes or hidden-state-dependent actor inputs. |
| 3 · Match and settlement | Specify hand progression, bust and extension rules, residual deposits, ties, multiple winners, liability and optional transfer ledgers. | Reproduce per-seat balances and payment paths on independent fixtures. Revalue an optional chip policy without overwriting game points or doubling PT. |
| 4 · A second executable family | Work with a rules community on one named edition. Test flowers and replacements, or exchange, suit restrictions and play after a win. | A reviewed [profile proposal](docs/new-profile.md), an inventory, positive and negative cases, replay and an audited seat projection. Declare scoring separately. |
| 5 · Agent exchange at scale | Extend the local request/response binding with recovery, feature encoders and indexed datasets. Preserve versioned policies, seeds, simulation branches, truncation and rights metadata. | Two processes handle simultaneous prompts, duplicate replies, stale decisions and resume. Verify causal agreement, split isolation, memory and throughput on reproducible inputs. |

## What can become stable

The archive, a rule profile and a learning interface can mature separately.
A stable claim requires the evidence in [Governance](GOVERNANCE.md), including
independent implementations, sustained external use, public review and a
working security process. No number of local tests substitutes for those
conditions.

A useful contribution can be one failing synthetic example. State the
operation, versions, expected result, observed result and whether the
source can establish that expectation.
