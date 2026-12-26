# Award identity, labels, units and provider bindings

Revision: `0.2.0-draft.1`. Catalog revision: `1`.
Status: **Experimental Draft**. The BCP 14 conventions in [core.md](core.md) apply.

## Separate semantic layers

The finite offline catalogs separate award concepts, rule-specific definitions,
localized labels, measurement units, native provider bindings and fu reasons.
Catalog revisions are independent of the wire, rule profile and provider release.
Records MUST NOT turn a catalog reference into a network or code resolver.

| Local catalog | Identity at revision `1` |
| --- | --- |
| Awards | `omi.riichi.awards` |
| Labels | `omi.riichi.labels` |
| Units | `omi.riichi.units` |
| Provider bindings | `omi.riichi.provider-bindings` |
| Fu reasons | `omi.riichi.fu-reasons` |

A canonical award identity uses a stable ASCII token such as
`omi.riichi.award.pinfu`. It is not an English label or a provider number.
Translations MUST NOT rename the token. A concept describes a reviewed scope;
an exact definition reference identifies recognition and valuation under the
bound hand module. Shared concept identity MUST NOT imply equivalent rules or
equivalent awarded units. Broader/narrower relationships are descriptive, not
an executable substitution rule.

The local catalogs include all 63 audited native award rows from the bound
`mahjong-python@2.0.0` dictionary, with ordinary, bonus and yakuman roles. Ordinary
and yakuman renhou share one broad concept but retain separate definition refs
and units. Catalog inclusion MUST NOT be reported as implementation coverage;
definitions with `execution.status="not_implemented"` remain nonexecutable.

## Definitions and instances

A definition reference has exactly `id` and `revision`. A definition records
its concept, recognition/applicability, closed/open valuation, exclusions,
stacking/precedence and execution scope. Values dependent on a rule policy MUST
name that policy, not freeze one provider's value as universal. Runtime
recognition remains conditional on the complete asserted context and supported
module; descriptive definition text does not by itself execute an algorithm.

A native result award identifies `concept_id`, `definition_ref`, numeric
`amount`, `unit`, `role`, and native provenance. The role separates qualifying
ordinary awards, bonus contributions and yakuman. A definition and an instance
MUST resolve under the declared local catalog/module revisions before exact
coverage is claimed. An amount encoded in han MUST NOT be interpreted as a
yakuman multiplier merely because a backend uses a sentinel-sized native han.

Provider-native evidence MUST remain independently available. Unknown native
codes MUST NOT be guessed by label matching, array index or the closest known
award. Canonical identity resolution and exact-definition coverage are distinct
claims. A binding that declares only a concept relation cannot prove exact
recognition or valuation equivalence.

## Language and numeric codes

Labels use BCP 47 language tags. Revision `1` contains reviewed `zh-Hans`, `ja`
and `en` labels with an explicit fallback. A missing requested language MAY use
the declared fallback; fallback MUST NOT change identity, definition or rule
meaning. Labels/aliases are presentation and lookup hints, never an executable
rule-selection mechanism. A lookup by translated text MUST NOT be accepted as
a canonical concept identifier.

A numeric native or compact code MUST name its coding system, provider version
where applicable and binding revision. The same number in two dictionaries is
not evidence of identity. Revision `1` provider bindings identify
`mahjong-python`, version `2.0.0`, the native integer ID and its audited native
metadata. Other provider/version/ID combinations remain unresolved. Integer
native IDs MUST reject Boolean, floating-point and string substitutes.

## Measurement catalog

A native scoring result declares
`units_ref={"id":"omi.riichi.units","revision":"1"}`. The unit meanings are:

| Unit | Counting convention |
| --- | --- |
| `omi.unit.riichi.han` | Ordinary yaku plus bonus han; excludes the fixed bazoro formula factor. |
| `omi.unit.riichi.fu` | Fu at the explicitly identified component/stage/final boundary. |
| `omi.unit.riichi.yakuman` | Yakuman multiplier, distinct from ordinary han and backend sentinels. |
| `omi.unit.game.point` | Game points; not competition ranking PT, prize money or a global cross-game scale. |

Recognized contributions, awarded/capped totals, base points and payment amounts
are separate stages. A cap or exclusion MAY make their sums differ; the
calculation evidence MUST explain that difference. Fu used for ordinary payment
and any optional fu computed in a yakuman interpretation are distinct claims.
Unavailable or inapplicable measures MUST use knowledge states, not invented
zero. A future family needs its own unit definitions; generic core results do
not require riichi han/fu.

## Fu reason bindings

Native fu reason strings remain evidence from a specific provider. Revision `1`
contains audited bindings for the provider's 16 native fu reasons. A native
`base` reason is context-dependent and MUST NOT be unconditionally relabelled as
closed-ron base, open base or minimum adjustment. A reason binding MUST declare
its coverage and unresolved subject attribution. Duplicate reasons do not
identify distinct melds or pairs without captured interpretation references.
The [trace contract](scoring.md) determines whether the available evidence is
complete, partial or missing.

## Local SDK access and correction

The reference SDK exposes detached local resources through `load_catalog`,
`award_concept`, `award_definition`, `label`, and `resolve_native_award`.
Fu lookup uses `fu_reason`, `fu_definition`, and `resolve_native_fu` without
inventing component subjects.
Unknown native resolution returns no mapping; malformed or unsupported local
definition references produce explicit errors. Catalog APIs MUST NOT disclose
private caller values in errors or follow data-supplied paths/URLs.

Semantic corrections require a new affected definition/binding revision and a
recorded migration account. Label corrections may change the label catalog
without changing rule meaning. Existing source results and previous analyses
MUST remain unchanged. These OMI-local identifiers do not imply registration,
ownership of upstream terms, certification, trademark clearance or endorsement.
