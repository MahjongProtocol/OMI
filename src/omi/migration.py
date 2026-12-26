"""Explicit migration; reading never reassigns historical rule semantics."""

from __future__ import annotations

import copy
import json

from omi.rules import RuleProfile, legacy_profile, public_rule_context
from omi.types import (
    CURRENT_FORMAT_VERSION,
    ConversionReport,
    MigrationResult,
    NativeRecord,
    OMIError,
    Record,
)


def migrate_record(
    record: Record | NativeRecord, *, profile: RuleProfile | None = None
) -> MigrationResult:
    from omi.validation import supported_rules

    if isinstance(record, NativeRecord):
        if profile is not None and json.dumps(
            profile.to_dict(), sort_keys=True, allow_nan=False
        ) != json.dumps(record.rules.to_dict(), sort_keys=True, allow_nan=False):
            raise OMIError(
                "migration.rule_change", "Migration cannot change the declared rule profile"
            )
        return MigrationResult(
            NativeRecord.from_dict(record.to_dict()),
            ConversionReport(
                record.format_version,
                CURRENT_FORMAT_VERSION,
                [
                    {
                        "path": "",
                        "status": "preserved",
                        "reason": "Native identity migration",
                        "original_version": record.format_version,
                        "original_rules": record.rules.to_dict(),
                    }
                ],
            ),
        )
    if not supported_rules(record.rules):
        raise OMIError(
            "migration.unsupported_rules", "Legacy rules have no exact reviewed migration"
        )
    target = legacy_profile() if profile is None else profile
    try:
        same_semantics = public_rule_context(target) == public_rule_context(legacy_profile())
    except OMIError:
        same_semantics = False
    if not same_semantics:
        raise OMIError("migration.rule_change", "Migration cannot change historical rule semantics")
    data = record.to_dict()
    native = NativeRecord(
        record.record_id,
        target,
        copy.deepcopy(data["participants"]),
        copy.deepcopy(record.events),
        copy.deepcopy(data["source"]),
        ["core.record"],
        copy.deepcopy(data["extensions"]),
        copy.deepcopy(data["analyses"]),
    )
    report = ConversionReport(
        record.format_version,
        CURRENT_FORMAT_VERSION,
        [
            {
                "path": "/rules",
                "status": "derived_exact",
                "reason": "Exact declared legacy option mapping; historical assertions retained",
                "impact": "No equivalence claim for legacy provider algorithms or derived analyses",
                "original_version": record.format_version,
                "original_rules": data["rules"],
                "target_rules": target.to_dict(),
            },
            {"path": "/events", "status": "preserved", "reason": "Historical assertions unchanged"},
            {
                "path": "/analyses",
                "status": "preserved",
                "reason": "Legacy analyses retain native meaning",
            },
            {
                "path": "/profiles",
                "status": "derived_exact",
                "reason": "Native record module declares semantics",
                "original_profiles": data["profiles"],
            },
        ],
    )
    return MigrationResult(native, report)
