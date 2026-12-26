# Migration and downgrade policy

SDK `0.3.0b1` reads both wire revisions. Use `migrate_record` or `omi migrate`
to convert the exact reviewed legacy preset to `0.2.0-draft.1`. The
[native quickstart](native-quickstart.md) shows the explicit conversion.
Keep older files and reports. There is no automatic upgrade or general downgrade.

## Enabling record revision 2

OMI 0.3 keeps the native archive envelope `0.2.0-draft.1` and adds an
explicit riichi record module revision. Revision-1 records retain their
own rules. An older engine can preserve revision-2 input as an archive
but must refuse execution. To model a new game, use
[`riichi_rules`](riichi-sdk.md) and retain the resolved parameters.
A different robbery, red-five or indicator policy is a new interpretation.
Do not change an old record's revision in place. Never infer a profile
from the name of a model, room or score preset.

## Migrating training pipelines

- Rebuild cached views from the original archive. A four-seat v1 view lacks the native public rule context. Renaming the view cannot restore it. Legacy records keep v1.
- Native inputs may omit a wholly absent starting hand vector. Older readers
  can require it. Preserve the omission and retain the original wire.
- Recheck previous training splits for origin, deposit and cross-hand errors.
  Quarantine failures without altering source records. Record the SDK, rules,
  split, projection and feature-encoder revisions with new samples.
- Discard exports still name the committed event. The optional
  [decision profile](../spec/v0.2/learning.md) anchors to the visible event
  before the action. Only its `commit_ref` joins a discard's event reference.
- Keep independent evidence and the original archive when exporting mjai.
  Run optional copy, shape, evidence and scoring checks separately.
  Roll back by rebuilding the earlier cache from preserved compatible sources.

## General conversion policy

1. Retain the original authorized record and its rights metadata. OMI conversion
   preserves source JSON semantics when requested, not original bytes. Its byte
   digest refers to the same source snapshot read by the adapter.
2. Select a named dialect and explicit rule preset. Inspect conversion items:
   `preserved`, `derived_exact`, `missing`, `opaque_preserved`. Unknown event
   semantics or missing initialization may allow archive storage but prevent replay.
3. Validate the required layers. Keep source settlements unchanged. Recomputed
   scoring analyses are independent, versioned by provider/rules and may be incomplete.
4. Supply models only allowlisted observations. Preserve the declared observation
   profile and encoder version with any cached features. The first profile retains
   recent 128-event context, not all archived history.
5. Export to a target dialect with `loss_policy="fail"`. If an intentional
   downgrade is needed, use `allow` and retain its report and external rules.
   No success flag means globally lossless conversion.

Changed event semantics, rule settings, observation policies or feature encoders
invalidate affected derived caches. Correct an implementation bug with a new SDK
revision and regression proof; do not rewrite historical source results. Changed
rule meaning requires a new rule revision, not silently editing an existing one.

Before publishing a new incompatible draft, archive its predecessor specification,
schema, rules and fixtures and document the exact transformation and lost fields.
Unknown newer revisions fail rather than being interpreted using the closest old
schema. A stable 1.0 must obtain the evidence described in [governance](../GOVERNANCE.md).
