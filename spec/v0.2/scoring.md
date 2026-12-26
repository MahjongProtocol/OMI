# Native hand value, settlement and evidence

Revision: `0.2.0-draft.1`. Status: **Experimental Draft**.
The BCP 14 conventions in [core.md](core.md) apply.

## Operation boundary and inputs

Hand value and settlement are separate operations. A native score request
contains a resolved [RuleProfile](rules.md) and OPTIONAL `operations` selecting
`hand_value` or `settlement` in a unique, nonempty JSON array. Omission requests
both. An explicit hand-value-only
request MAY succeed without a settlement module or known honba/deposit pool.
An unknown operation or an unresolved requested module MUST fail as unsupported,
not silently omit the requested calculation. Settlement requires the declared
four-player payment module and a supported hand-value basis.

The implemented hand module accepts complete four-player riichi contexts. The
request MUST supply known tiles, winning tile, explicit melds (including `[]`),
ron/tsumo method, player/round winds, exposed indicators and every required
Boolean condition. All tiles include declared meld tiles and the winning tile;
physical multiplicities MUST respect the resolved inventory. The winning tile
MUST remain outside meld allocations. Unknown tiles, missing conditions or needed
actual ura MUST NOT be replaced by false, zero or a guessed tile.

The closed condition vocabulary is `riichi`, `double_riichi`, `ippatsu`,
`rinshan`, `chankan`, `haitei`, `houtei`, `tenhou`, `chiihou`, `renhou`,
`nagashi_mangan`, and `open_riichi`. All are required Boolean assertions.
The last three must be false for this provider. Unknown keys or unsupported
true conditions MUST fail. Known contradictory conditions and impossible known
tile/meld composition MUST return `invalid_hand`. Condition assertions do not
prove furiten, reaction eligibility or their truth in the original game.

Actual ura indicators are required for riichi/double-riichi and MUST match the
exposed indicator count. Missing actual ura is insufficient information; an
explicit empty or wrong-length list is invalid. Non-riichi input MUST NOT supply
nonempty ura. There is no lower-bound or conditional scoring API in this revision.
Settlement additionally requires explicit nonnegative honba and riichi sticks,
including known zero. Three-player records do not inherit four-player hand-value
or payment mechanics and MUST return unsupported for those absent modules.

## Result envelope and knowledge

Native output is a `hand_value_result` with `format_version="0.2.0-draft.1"`.
Its envelope contains:

| Field | Meaning |
| --- | --- |
| `status` | `success`, `invalid_hand`, `no_yaku`, `insufficient_information`, or `unsupported`. |
| `profile_ref` | Requested rule profile identity/revision. |
| `provider` | Provider identity/version and adapter identity/revision. |
| `module_refs` | Resolved operation module references. |
| `units_ref` | Measurement-catalog reference. |
| `awards` | Canonical concept/definition/amount/unit/role entries with native provenance. |
| `totals` | Knowledge-wrapped `han`, `fu`, `yakuman`, and `base_points`. |
| `fu_trace` | Available method, interpretation and stage evidence with completeness. |
| `payments` | Supported settlement output, or absent calculation represented by `null`. |
| `issues` | Explicit failures/limitations. |
| `native_evidence` | Provider-native values and candidate evidence, independent of canonical totals. |
| `profile_evidence` | Full requested snapshot, effective operation semantic context, and explicit substitution status. |

An exact success MUST use the requested semantics. The provider MUST NOT silently
substitute another profile; `profile_evidence.substitution` is false for this
revision. Unsupported output MUST NOT invent numeric zeros or a successful
payment. A successful hand-value-only output MUST NOT imply settlement success.
Generic result envelopes do not require riichi measures for another family.

Canonical award identity, localized name and native code are separate. Award
amounts use the [unit catalog](catalog.md). Ordinary han includes qualifying
yaku and bonus, excluding bazoro. Actual yakuman uses a multiplier; ordinary
han is inapplicable, not the native yakuman han sentinel. Counted yakuman remains
an ordinary-han calculation with its declared limit policy. Inapplicable fu MUST
remain inapplicable even when a backend represents it as zero. Native values
MUST be retained separately and MUST NOT override canonical units.

Success means calculation for a supported complete asserted context. It does
not establish complete legal win eligibility, pao, all optional awards,
multi-winner allocation, rulebook certification or source-rights permission.

## Candidate evaluation and rule policy

The bound implementation uses the reviewed `mahjong-python@2.0.0` recognition
boundary and an OMI adapter/kernel for the declared finite policies. Dependency,
version or ABI mismatch MUST produce unsupported, never a closest-version result.
Core record IO MUST remain usable without the optional provider.

Fu policy MUST be applied inside each candidate interpretation before comparison.
An implementation MUST NOT calculate stock-backend winners and adjust only the
selected response: another candidate can become optimal under the requested
policy. Collect eligible candidates and select the highest rule-defined base
points. Equivalent value ties use ascending canonical group tuples, then winning
group tuple, then canonical award tuples. The choice MUST NOT depend on display
language, and the evidence retains the co-optimal candidate count.

Per-call adaptation MUST be isolated. It MUST NOT mutate installed global
provider modules or execute source-provided code. Fresh options and explicit
version/ABI checks are required. Evidence MUST distinguish native provider
behavior from OMI-adjusted candidate evaluation; adapting fu2 does not prove
stock-backend support for that rule.

## Fu method and captured trace

The declared method separates recognized native details from canonical
components, subtotal, special/minimum steps, rounding and final fu. The trace
MUST identify its algorithm/module revision, selected interpretation and winning
group where captured. Components MUST identify a stable reason/definition,
amount/unit and resolvable subject or justified context. A pair, triplet, kan or
wait component needs the actual contributing group/context; duplicated reason
strings MUST NOT stand in for group references.

Completeness is independent of exact numeric coverage:

- `complete` requires captured selected decomposition, required winning-group
  and context evidence, resolvable component subjects and every applicable stage.
- `partial` preserves useful captured numeric/reason evidence while required
  interpretation/subject/stage evidence is absent.
- `missing` means the calculation supplies no applicable trace evidence.

A provider that has not captured actual group attribution MUST NOT fabricate
references or label its trace complete. Reconstructing a plausible explanation
after selecting a result is not proof of the actual candidate. Native evidence
and unresolved reason bindings MUST remain visible in the analysis.

The captured thirteen-orphans exception is a specific applicability case:
`complete_scope="exception_applicability"` MAY accompany `complete` only with
the actual exception path and input/winning tiles, `final_fu=not_applicable`,
and empty ordinary components. This does not assert a complete ordinary fu
decomposition and MUST NOT invent ordinary groups or a winning-group reference.

The implementation trace uses `algorithm_ref`, `module_ref`, `unit_catalog_ref`,
`interpretation`/`interpretation_ref`, `winning_group`, `components`,
`special_cases`, `subtotal_before_rounding`, `rounding`, and `final_fu` where
applicable. Components have `reason_id`, `definition_ref`, `amount`, `unit`,
`subject_refs`, and `context_refs`. The subtotal is explicitly the sum of
policy-adjusted canonical components. Calculated fu retained for a yakuman
interpretation MUST NOT be confused with applicable payment fu.

The method MUST define the subtotal stage precisely. Native base30 MUST NOT be
split or normalized before backend recognition; justified canonical normalization
occurs after candidate evaluation. Seven pairs has fixed 25 fu, pinfu tsumo has
20 fu, and applicable ordinary additive hands round as declared. A universal
round-to-ten step MUST NOT be applied to these fixed cases. Yakuman fu
applicability and whether fu is used for payment MUST be explicit.

For ordinary additive candidates, the module defines double-wind pair as two or
four fu and the declared open-no-fu adjustment. A changed component can alter
the winning candidate even when some hands round to the same final fu. A total
match MUST NOT be advertised as trace equivalence. Selection evidence and
rounding input/output MUST retain the calculation actually performed.

## Settlement and enrichment

The four-player settlement module provides ordinary single-winner payments with
100-point rounding, declared honba charges and one deposit pool allocation.
It is not a complete tournament ledger. Pao and multi-winner payment enrichment
remain unsupported; separate winner calculations MUST NOT each award the same
pool. Missing settlement modules MUST remain missing/unsupported rather than
borrowing another player-count formula.

The payment object declares game-point `unit` and `main`, `additional`,
`main_bonus`, `additional_bonus`, `kyoutaku_bonus`, and `total`. For ron `main`
is the discarder charge before honba; for tsumo it is the dealer charge or each
charge for a dealer winner, with `additional` the other charge. Raw provider
candidate cost evidence uses a neutral zero-counter context for hand-value
evaluation; it MUST NOT be represented as source counter truth or the requested
settlement. Actual payment allocation uses the explicit requested counters.

Native enrichment MUST preflight replay of the complete record before appending
exact analyses. A later unsupported semantic event/extension MUST NOT leave
earlier results described as successful full-record enrichment. The new record
MUST preserve source results, balances, events and prior analyses.

A scoring analysis has `type="scoring"`, native `format_version`, `event_ref`,
`score` and `provenance`. When preflight succeeds, it also carries serialized
`input`, `conflicts` and `conflicts_checked`. Record discrepancies between
comparable known han or fu values without altering the source. Old unversioned
analyses MUST NOT be relabelled as native v0.2 output.

Use the frame immediately before the win. A tsumo hand already includes
its draw. An explicit `win.tile` MAY resolve a missing face on that draw
alone for scoring. A ron hand adds the shared discard exactly once. Actual
ura MUST come from that winner's payload. Known indicator faces count
against inventory. Multiple nonempty ura lists for the same discard MUST
agree and refer to the same physical indicators. A missing list MUST NOT
be filled from another winner. These checks MUST NOT change earlier views.

The SDK's `enrich_scores` accepts two independent native Boolean options.
Both default to `false`. A non-Boolean value produces `invalid_request`.
Enabling either on a legacy record produces `unsupported_operation`.

- `hand_value_only=true` requests only `hand_value` and requires no payment
  module. For multiple ron winners, use the same frame and history prefix
  before the **first** win for each calculation. Each winner retains their
  own hand, win event and condition evidence. `payments` MUST be null even
  with known counter values. By default, multi-winner payment enrichment
  returns `unsupported` with `multi_win_settlement`.
- `derive_conditions=true` enables the method below. Otherwise only explicit
  `win.scoring_conditions` can supply the flags. A present object, including
  a partial object, MUST be used as supplied. Derivation MUST NOT fill
  individual keys, alter the event or create a missing rule module.

## Four-player condition derivation

Selecting `omi.riichi4.win-conditions@1` asserts that the committed hand
history is complete from `start_hand` to the pre-win boundary under these
assumptions. Replay alone cannot establish source completeness. The method
uses the full hand prefix, independent of the observation window.

| Condition | Derivation |
| --- | --- |
| `riichi`, `double_riichi` | Require acceptance for either flag. A declaration before the winner's first discard and before any chi, pon or kan selects double riichi alone. Other accepted declarations select riichi alone. |
| `ippatsu` | Requires accepted riichi. Any chi, pon or kan after declaration, or the winner's next discard after acceptance, closes the window. |
| `rinshan` | Tsumo on a kan replacement draw. |
| `haitei`, `houtei` | Count all draws, including replacements, against 70 slots (136 tiles less 14 dead-wall tiles and four initial hands of 13). Haitei requires tsumo on the last ordinary draw. Houtei requires ron on the discard after draw 70. |
| `tenhou`, `chiihou` | Tsumo before the winner's first discard and any chi, pon or kan. The dealer selects tenhou, another seat chiihou. |
| `chankan` | False on supported draws and ordinary discards. Revision 2 can also establish an interrupted upgrade. |
| `renhou`, `nagashi_mangan`, `open_riichi` | Excluded by the selected hand module and false within this method. |

For an attempted derivation, `provenance.conditions` records `kind`
(`derived` or `unavailable`), `method_ref`, `start_hand_ref` and available
evidence. Completed scans include `draw_count`, `kan_count` and
`winner_discard_count`. When applicable, record `last_draw_ref`,
`last_interrupt_ref`, `riichi_declared_ref` and `riichi_accepted_ref`.
An explicit condition object takes precedence with `kind="explicit"`.

Return `insufficient_information` and preserve the reason if draws exceed
70 (`draw_budget_exceeded`), a chi, pon or kan follows the final draw
(`call_after_final_draw`), an extra indicator precedes its kan
(`indicator_without_kan`), the winner's declaration and acceptance disagree
(`unresolved_riichi`), or there are more than four kans, an outstanding
replacement draw or a missing kan indicator (`unresolved_kan`).
Method revision 2 applies to a recorded robbed upgrade or a declared
delayed open-kan indicator policy. A robbed upgrade is excluded from the
completed kan count. It preserves any active ippatsu window, sets chankan
and records `robbed_ref`. Under `delayed_open`, an immediate tsumo on the
replacement draw after an open or added kan requires one fewer exposed
kan indicator. This exception does not apply to closed kan. The chosen
timing is included in the derivation evidence. No indicator is synthesized.

Successfully deriving flags leaves all other scoring requirements in force,
including explicit actual ura when required.

Post-hand inputs, candidate evidence and traces can contain hidden or future
information. They MUST NOT enter actor input. A natural-language explanation
or model prediction does not become factual scoring merely by being archived.
Independent differential scoring remains separate from catalog normalization,
trace evidence and local unit tests.
