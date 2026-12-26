# Finite semantic catalogs, revision 1

These are OMI-owned experimental identifiers, not a globally registered namespace
or a rule body's certification. The same JSON resources ship inside the Python
package for offline use. Catalog revision, profile revision, provider version,
wire revision and label revision are separate identities.

| File | Declared scope |
| --- | --- |
| `awards.json` | 62 riichi concepts and 63 rule-scoped definition entries. |
| `labels.json` | Independently versioned `zh-Hans`, `ja` and `en` presentation for award and fu concepts. |
| `units.json` | Ordinary han, fu, actual-yakuman multipliers and game points; no implicit equivalence. |
| `provider_bindings.json` | All 63 audited `mahjong-python` 2.0.0 native award rows. |
| `fu_reasons.json` | 19 canonical fu definitions and 16 native reason bindings. |

Descriptions, scope statements and translations were authored for this catalog.
The factual native IDs, classes, initial values and names were checked against
[`mahjong==2.0.0`, source commit `27ee0f9`](https://github.com/MahjongRepository/mahjong/tree/27ee0f926132d0659e83a26540ce996b09fe4257),
particularly its [YakuConfig](https://github.com/MahjongRepository/mahjong/blob/27ee0f926132d0659e83a26540ce996b09fe4257/mahjong/hand_calculating/yaku_config.py)
and [fu implementation](https://github.com/MahjongRepository/mahjong/blob/27ee0f926132d0659e83a26540ce996b09fe4257/mahjong/hand_calculating/fu.py).
No upstream calculation source is bundled or copied into these catalogs.

## Identity and definition scope

`omi.riichi.award.*` identifies concepts independently of display language and
provider-native codes. A definition additionally identifies recognition and
valuation scope. Broad Renhou has two entries with different definitions and
units. Narrower thirteen-sided orphans, pair-wait four-concealed-triplets and pure
nine-gates concepts declare broader relationships without asserting identical
awards. Relationships never merge candidate hand interpretations.

Standard definitions refer to `omi.riichi.hand-value@1`. Its resolved parameters
govern open tanyao, red bonuses, double-yakuman values and the other declared
policies. A definition lookup returns descriptive semantics; it does not run a
recognizer, authorize record-provided code, validate situational assertions or
establish legal win eligibility. Exact numeric support belongs to the provider's
operation-specific capability and tests.

Nine optional/local rows remain `not_implemented`: native IDs 2, 9, 10, 11, 109,
110, 117, 118 and 119. Their bindings resolve a concept only. This is an explicit
implementation boundary, rather than a claim that every real rulebook prohibits
these awards. Daisharin's native ID can acquire a different displayed name when
other-suit options are used; that does not resolve those variants to the pinzu
definition. Nagashi mangan is a special limit with no ordinary five-han canonical
interpretation. Native bonus and consecutive-win values are templates that may
change at calculation time.

The 54 module-defined rows include three bonuses. Presence and complete metadata
coverage do not prove independent numerical conformance for each award. Native
actual-yakuman han is provider evidence; canonical actual-yakuman amounts count
unit multipliers rather than ordinary han. Ordinary han includes bonus and
qualifying yaku but excludes the fixed two formula doubles, bazoro.

## Fu evidence

Native `base` can denote ordinary base 20, combined closed-ron base 30, fixed
seven-pairs 25 or the pinfu-self-draw case. Its binding returns candidate
definitions and `context_dependent`, never a fabricated group or single meaning.
Every native reason has `subject_inference="not_provided"`; captured evaluation
must supply the selected interpretation and actual group/context attribution.
Double-wind pair and open no-fu adjustment amounts depend on the declared module
parameters. A reason mapping alone is not a complete derivation.

## Public local lookups

```python
from omi.catalog import award_definition, label, resolve_native_award

binding = resolve_native_award("mahjong-python", "2.0.0", 12)
assert binding is not None
concept_id = binding["concept_id"]
assert concept_id == "omi.riichi.award.pinfu"
assert label(concept_id, "zh-Hans") == "平和"
definition = award_definition(binding["definition_ref"])
```

Each lookup returns an independent snapshot. Unknown native dictionaries, versions
and codes return `None`. Invalid code types and unsupported catalog revisions fail
explicitly. References have exactly `{id, revision}`; no caller path, URI or label
is resolved as an executable identity. Language tags select presentation with an
explicit fallback; labels and aliases never perform identity resolution.

Semantic changes require a new immutable catalog/module definition revision.
Translation edits can revise the label catalog separately. IDs must not be recycled
or silently redefined when names change. Source assertions remain separate from
normalized and recomputed results.
