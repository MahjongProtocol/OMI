"""Offline shape, reference, and supported-transition validation.

A valid report only covers its checked layers. Neither the schema nor the local
replay implementation establishes complete Mahjong game legality.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Iterable
from functools import lru_cache
from importlib.resources import files
from typing import Any, cast

from jsonschema import Draft202012Validator

from omi.io import MAX_JSON_DEPTH
from omi.types import (
    CURRENT_FORMAT_VERSION,
    FORMAT_VERSION,
    Issue,
    NativeRecord,
    OMIError,
    Record,
    RuleSet,
    ValidationReport,
    parse_record,
)

_SUPPORTED_PROFILES = frozenset({"core.record", "riichi4.record"})
_LEVELS = ("schema", "references", "replay")
_CORE_EVENT_TYPES = frozenset({"start_game", "end_game", "opaque"})
_SAFE_INTEGER = 9_007_199_254_740_991
_SCHEMA_RESOURCES = {
    FORMAT_VERSION: "record.schema.json",
    CURRENT_FORMAT_VERSION: "nativeSchemas/record.schema.json",
}
_NATIVE_PROFILES = frozenset({"core.record", "riichi3.record", "riichi4.record"})
_NATIVE_MODULE_SLOTS = frozenset({"record", "hand_value", "settlement", "match"})
_NATIVE_RECORD_SCHEMAS = {
    ("omi.riichi.record", revision): "riichi-record.schema.json" for revision in ("1", "2")
}


@lru_cache(maxsize=2)
def _validator(version: str = FORMAT_VERSION) -> Draft202012Validator:
    # Only the packaged schema is loaded. No instance-provided URI is a resolver.
    schema = json.loads(
        files("omi.resources").joinpath(_SCHEMA_RESOURCES[version]).read_text("utf-8")
    )
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


@lru_cache(maxsize=1)
def _trusted_fields() -> frozenset[str]:
    fields: set[str] = set()

    def collect(value: Any) -> None:
        if isinstance(value, dict):
            properties = value.get("properties", {})
            fields.update(properties)
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    for version in _SCHEMA_RESOURCES:
        collect(_validator(version).schema)
    collect(_native_record_validator().schema)
    return frozenset(fields) | _NATIVE_MODULE_SLOTS


@lru_cache(maxsize=1)
def _scoring_fields() -> frozenset[str]:
    return frozenset(RuleSet.default().scoring)


def _pointer(parts: Iterable[str | int]) -> str:
    """Retain trusted contract fields while masking metadata member names.

    A diagnostic must not disclose a source value merely because it was used as
    an object key. Numeric array positions remain useful for locating the error.
    """
    path = tuple(parts)
    result: list[str] = []
    for index, part in enumerate(path):
        if isinstance(part, int):
            safe_part = str(part)
        else:
            opaque = (
                "source" in path[:index]
                or "provenance" in path[:index]
                or (path and path[0] == "analyses" and index >= 2)
                or (len(path) >= 3 and path[0] == "extensions" and path[2] == "data" and index >= 3)
                or (
                    len(path) >= 6
                    and path[:1] == ("events",)
                    and path[2:6] == ("data", "source_result", "yaku", "value")
                    and index >= 6
                )
            )
            if path[:2] == ("rules", "modules") and index >= 2:
                opaque = (
                    opaque
                    or (index == 2 and part not in _NATIVE_MODULE_SLOTS)
                    or (index >= 4 and path[3] == "parameters")
                )
            if path[:2] == ("rules", "scoring") and index >= 2:
                opaque = opaque or index > 2 or part not in _scoring_fields()
            safe_part = "*" if opaque or part not in _trusted_fields() | _scoring_fields() else part
        result.append("/" + safe_part.replace("~", "~0").replace("/", "~1"))
    return "".join(result)


def _json_issues(
    value: Any,
    path: tuple[str | int, ...] = (),
    ancestors: frozenset[int] = frozenset(),
) -> list[Issue]:
    issues: list[Issue] = []
    if len(path) > MAX_JSON_DEPTH:
        return [Issue("schema.invalid", "JSON nesting exceeds the supported limit", _pointer(path))]
    if isinstance(value, (list, dict)):
        if id(value) in ancestors:
            return [Issue("schema.invalid", "Cyclic value is not JSON", _pointer(path))]
        ancestors = ancestors | {id(value)}
    if value is None or isinstance(value, bool):
        return issues
    if isinstance(value, int):
        if abs(value) > _SAFE_INTEGER:
            issues.append(
                Issue("schema.invalid", "Integer exceeds the safe JSON range", _pointer(path))
            )
    elif isinstance(value, float):
        if not math.isfinite(value):
            issues.append(Issue("schema.invalid", "Non-finite JSON number", _pointer(path)))
        elif value.is_integer() and abs(value) > _SAFE_INTEGER:
            issues.append(
                Issue("schema.invalid", "Integer exceeds the safe JSON range", _pointer(path))
            )
    elif isinstance(value, str):
        if any(0xD800 <= ord(character) <= 0xDFFF for character in value):
            issues.append(Issue("schema.invalid", "Lone surrogate in JSON string", _pointer(path)))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            issues.extend(_json_issues(item, (*path, index), ancestors))
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                issues.append(
                    Issue("schema.invalid", "JSON object key must be a string", _pointer(path))
                )
                continue
            issues.extend(_json_issues(key, (*path, key), ancestors))
            issues.extend(_json_issues(item, (*path, key), ancestors))
    else:
        issues.append(Issue("schema.invalid", "Value is not a JSON value", _pointer(path)))
    return issues


def _legacy_references(data: dict[str, Any]) -> list[Issue]:
    issues: list[Issue] = []
    profiles = data["profiles"]
    if "core.record" not in profiles:
        issues.append(Issue("reference.profile", "A record must declare core.record", "/profiles"))
    for index, profile in enumerate(profiles):
        if profile not in _SUPPORTED_PROFILES:
            issues.append(
                Issue("reference.profile", "Unsupported record profile", f"/profiles/{index}")
            )
    rules = data["rules"]
    has_riichi_payload = any(event["type"] not in _CORE_EVENT_TYPES for event in data["events"])
    if "riichi4.record" in profiles or has_riichi_payload:
        if (
            rules["family"] != "riichi"
            or rules["players"] != 4
            or rules["tile_set"] != "riichi-136"
        ):
            issues.append(
                Issue(
                    "reference.profile",
                    "Riichi event payloads and profiles require four-player riichi-136 rules",
                    "/rules",
                )
            )
    seats = [participant["seat"] for participant in data["participants"]]
    # Use the actual participant count only after matching the declared count.
    # A maliciously large declaration must not cause range(players) allocation.
    if len(seats) != rules["players"] or sorted(seats) != list(range(len(seats))):
        issues.append(
            Issue(
                "reference.seats",
                "Participants must uniquely occupy every declared seat starting at zero",
                "/participants",
            )
        )
    event_ids: set[str] = set()
    for index, event in enumerate(data["events"]):
        if event["event_id"] in event_ids:
            issues.append(
                Issue(
                    "reference.event_id",
                    "Duplicate event ID",
                    f"/events/{index}/event_id",
                    event_ref=event["event_id"],
                )
            )
        event_ids.add(event["event_id"])
        if event["seq"] != index:
            issues.append(
                Issue(
                    "reference.sequence",
                    "Event sequence must be contiguous starting at zero",
                    f"/events/{index}/seq",
                    event_ref=event["event_id"],
                )
            )
    hand_ids: set[str] = set()
    for index, event in enumerate(data["events"]):
        if event["type"] == "start_hand":
            hand_id = event["data"]["hand_id"]
            if hand_id in hand_ids:
                issues.append(
                    Issue(
                        "reference.hand_id",
                        "Duplicate hand ID",
                        f"/events/{index}/data/hand_id",
                        event_ref=event["event_id"],
                    )
                )
            hand_ids.add(hand_id)
    extension_ids: set[tuple[str, str]] = set()
    for index, extension in enumerate(data["extensions"]):
        identity = (extension["id"], extension["version"])
        if identity in extension_ids:
            issues.append(
                Issue(
                    "reference.extension_id",
                    "Duplicate extension ID and version",
                    f"/extensions/{index}",
                )
            )
        extension_ids.add(identity)
    analysis_ids: set[str] = set()
    for index, analysis in enumerate(data["analyses"]):
        if "id" in analysis and isinstance(analysis["id"], str):
            if analysis["id"] in analysis_ids:
                issues.append(
                    Issue("reference.analysis_id", "Duplicate analysis ID", f"/analyses/{index}/id")
                )
            analysis_ids.add(analysis["id"])
        if "event_ref" in analysis and (
            not isinstance(analysis["event_ref"], str) or analysis["event_ref"] not in event_ids
        ):
            issues.append(
                Issue(
                    "reference.event_ref",
                    "Analysis refers to an unknown event",
                    f"/analyses/{index}/event_ref",
                )
            )
    return issues


@lru_cache(maxsize=1)
def _native_record_validator(
    module_ref: tuple[str, str] = ("omi.riichi.record", "1"),
) -> Draft202012Validator:
    if module_ref not in _NATIVE_RECORD_SCHEMAS:
        raise OMIError(
            "rules.unsupported_module",
            "No trusted local event schema for the resolved module",
            "/rules/modules/record",
        )
    schema = json.loads(
        files("omi.resources")
        .joinpath("nativeSchemas", _NATIVE_RECORD_SCHEMAS[module_ref])
        .read_text("utf-8")
    )
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _native_event_types(descriptor: dict[str, Any]) -> frozenset[str]:
    schema = cast(
        dict[str, Any], _native_record_validator((descriptor["id"], descriptor["revision"])).schema
    )
    types = frozenset(
        schema["$defs"][f"event{descriptor['players']}"]["properties"]["type"]["enum"]
    )
    return types


def _native_identity_issues(data: dict[str, Any], *, archive_only: bool = False) -> list[Issue]:
    issues: list[Issue] = []
    profiles = data["profiles"]
    if "core.record" not in profiles:
        issues.append(Issue("reference.profile", "A record must declare core.record", "/profiles"))
    for index, profile in enumerate(profiles):
        if not archive_only and profile not in _NATIVE_PROFILES:
            issues.append(
                Issue("reference.profile", "Unsupported record profile", f"/profiles/{index}")
            )
        elif profile == "riichi3.record" and data["rules"]["players"] != 3:
            issues.append(
                Issue("reference.profile", "Profile requires three participants", "/rules")
            )
        elif profile == "riichi4.record" and data["rules"]["players"] != 4:
            issues.append(
                Issue("reference.profile", "Profile requires four participants", "/rules")
            )
    seats = [participant["seat"] for participant in data["participants"]]
    if len(seats) != data["rules"]["players"] or sorted(seats) != list(range(len(seats))):
        issues.append(
            Issue(
                "reference.seats",
                "Participants must uniquely occupy every declared seat starting at zero",
                "/participants",
            )
        )
    event_ids: set[str] = set()
    for index, event in enumerate(data["events"]):
        if event["event_id"] in event_ids:
            issues.append(
                Issue(
                    "reference.event_id",
                    "Duplicate event ID",
                    f"/events/{index}/event_id",
                    event_ref=event["event_id"],
                )
            )
        event_ids.add(event["event_id"])
        if event["seq"] != index:
            issues.append(
                Issue(
                    "reference.sequence",
                    "Event sequence must be contiguous starting at zero",
                    f"/events/{index}/seq",
                    event_ref=event["event_id"],
                )
            )
    extension_ids: set[tuple[str, str]] = set()
    for index, extension in enumerate(data["extensions"]):
        identity = (extension["id"], extension["version"])
        if identity in extension_ids:
            issues.append(
                Issue(
                    "reference.extension_id",
                    "Duplicate extension ID and version",
                    f"/extensions/{index}",
                )
            )
        extension_ids.add(identity)
    analysis_ids: set[str] = set()
    for index, analysis in enumerate(data["analyses"]):
        if "id" in analysis and isinstance(analysis["id"], str):
            if analysis["id"] in analysis_ids:
                issues.append(
                    Issue("reference.analysis_id", "Duplicate analysis ID", f"/analyses/{index}/id")
                )
            analysis_ids.add(analysis["id"])
        if "event_ref" in analysis and (
            not isinstance(analysis["event_ref"], str) or analysis["event_ref"] not in event_ids
        ):
            issues.append(
                Issue(
                    "reference.event_ref",
                    "Analysis refers to an unknown event",
                    f"/analyses/{index}/event_ref",
                )
            )
    return issues


def validate_archive(record: Record | NativeRecord | dict[str, Any]) -> ValidationReport:
    """Check the native envelope and its links without executing or resolving a rule family."""
    from omi.rules import RuleProfile, _identity_issues

    report = validate(record, levels=("schema",))
    if not report.valid:
        return report
    data = record.to_dict() if isinstance(record, (NativeRecord, Record)) else record
    if data["format_version"] != CURRENT_FORMAT_VERSION:
        report.issues.append(Issue("archive.version", "Archive-only checks require native OMI"))
        return report
    report.checked_levels.append("archive")
    report.issues.extend(_native_identity_issues(data, archive_only=True))
    report.issues.extend(_identity_issues(RuleProfile.from_dict(data["rules"])))
    return report


def _native_inventory_issues(events: list[dict[str, Any]], counts: dict[str, int]) -> list[Issue]:
    issues: list[Issue] = []
    for index, event in enumerate(events):
        payload = event["data"]
        tiles: list[str] = []
        if event["type"] == "start_hand":
            tiles = [tile for hand in payload.get("hands", []) for tile in hand]
            tiles.append(payload["dora_indicator"])
        elif event["type"] in {"chi", "pon", "open_kan", "added_kan"}:
            tiles = [payload["tile"], *payload["consumed"]]
        elif event["type"] == "closed_kan":
            tiles = payload["consumed"]
        elif event["type"] in {"draw", "discard", "dora", "nuki", "win"}:
            if "tile" in payload:
                tiles.append(payload["tile"])
            if event["type"] == "win":
                tiles.extend(payload.get("ura_indicators", []))
        actual = Counter(tile for tile in tiles if tile != "?")
        if any(amount > counts.get(tile, 0) for tile, amount in actual.items()):
            issues.append(
                Issue(
                    "reference.inventory",
                    "Event asserts tiles outside the declared inventory counts",
                    f"/events/{index}/data",
                    event_ref=event["event_id"],
                )
            )
    return issues


def _native_references(data: dict[str, Any]) -> list[Issue]:
    from omi.rules import RuleProfile, operation_issues, resolve_module

    issues = _native_identity_issues(data)
    try:
        profile = RuleProfile.from_dict(data["rules"])
        module_issues = operation_issues(profile, "record")
        issues.extend(module_issues)
        if module_issues:
            return issues
        descriptor = resolve_module(profile, "record")
        event_validator = _native_record_validator((descriptor["id"], descriptor["revision"]))
    except OMIError as operation_error:
        issues.append(Issue(operation_error.code, operation_error.message, operation_error.path))
        return issues
    module_errors = list(
        event_validator.iter_errors({"players": descriptor["players"], "events": data["events"]})
    )
    for error in module_errors:
        path = tuple(error.absolute_path)
        if len(path) == 3 and path[0] == "events" and path[2] == "type":
            issues.append(
                Issue(
                    "unsupported_event",
                    "Event is not supported by the declared record module",
                    _pointer(path),
                    event_ref=data["events"][path[1]]["event_id"],
                )
            )
            continue
        issues.append(
            Issue(
                "reference.payload",
                f"Invalid trusted event constraint: {error.validator}",
                _pointer(error.absolute_path),
            )
        )
    if module_errors:
        return issues
    hand_ids: set[str] = set()
    for index, event in enumerate(data["events"]):
        if event["type"] == "start_hand":
            hand_id = event["data"]["hand_id"]
            if hand_id in hand_ids:
                issues.append(
                    Issue(
                        "reference.hand_id",
                        "Duplicate hand ID",
                        f"/events/{index}/data/hand_id",
                        event_ref=event["event_id"],
                    )
                )
            hand_ids.add(hand_id)
    issues.extend(_native_inventory_issues(data["events"], descriptor["tile_counts"]))
    return issues


def supported_rules(rules: RuleSet | dict[str, Any]) -> bool:
    """Match the bundled execution preset without Python scalar coercion.

    This local serialization comparison is not a canonical JSON or hash claim.
    Source payloads never participate. In particular, 1 and true, and 4.0 and 4,
    must remain different settings rather than matching through Python equality.
    """
    try:
        data = rules.to_dict() if isinstance(rules, RuleSet) else rules
        if not isinstance(data, dict):
            return False
        return json.dumps(
            data, sort_keys=True, separators=(",", ":"), allow_nan=False
        ) == json.dumps(
            RuleSet.default().to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    except (TypeError, ValueError, RecursionError):
        return False


def execution_issues(record: Record | NativeRecord | dict[str, Any]) -> list[Issue]:
    """Return unsupported semantics without interpreting archive-only fields.

    Callers must validate the record's shape first. Extensions may be retained
    in an archive. This toolkit has no registered extension execution handlers.
    """
    data = record.to_dict() if isinstance(record, (Record, NativeRecord)) else record
    issues: list[Issue] = []
    native_types: frozenset[str] | None = None
    if data["format_version"] == CURRENT_FORMAT_VERSION:
        from omi.rules import RuleProfile, operation_issues, resolve_module

        try:
            profile = RuleProfile.from_dict(data["rules"])
            issues.extend(operation_issues(profile, "record"))
            if not issues:
                native_types = _native_event_types(resolve_module(profile, "record"))
        except OMIError as operation_error:
            issues.append(
                Issue(operation_error.code, operation_error.message, operation_error.path)
            )
    elif not supported_rules(data["rules"]):
        issues.append(
            Issue(
                "rules.unsupported",
                "Execution requires the exact bundled riichi4-standard preset",
                "/rules",
            )
        )
    for index, _extension in enumerate(data["extensions"]):
        issues.append(
            Issue(
                "extension.unsupported", "Unknown extension cannot execute", f"/extensions/{index}"
            )
        )
    for index, event in enumerate(data["events"]):
        if event["type"] == "opaque" or (
            native_types is not None and event["type"] not in native_types
        ):
            issues.append(
                Issue(
                    "event.unsupported",
                    "Unknown semantic event cannot execute",
                    f"/events/{index}",
                    event_ref=event["event_id"],
                )
            )
    return issues


def validate(
    record_or_dict: Record | NativeRecord | dict[str, Any],
    levels: Iterable[str] = _LEVELS,
) -> ValidationReport:
    """Validate local JSON shape, identities, and implemented transitions.

    Requested higher layers require lower layers. A blocked replay layer is not
    listed as checked. The complete game-law layer is intentionally unavailable.
    """
    report = ValidationReport()
    requested = tuple(levels)
    for level in requested:
        if level not in _LEVELS:
            report.issues.append(Issue("validation.level", f"Unknown validation level: {level}"))
    if report.issues or not requested:
        return report
    highest = max(_LEVELS.index(level) for level in requested)
    report.checked_levels.append("schema")
    try:
        data = (
            record_or_dict.to_dict()
            if isinstance(record_or_dict, (Record, NativeRecord))
            else record_or_dict
        )
    except RecursionError:
        report.issues.append(Issue("schema.invalid", "Record exceeds the supported nesting limit"))
        return report
    report.issues.extend(_json_issues(data))
    if report.issues:
        return report
    version = (
        data.get("format_version", FORMAT_VERSION) if isinstance(data, dict) else FORMAT_VERSION
    )
    if not isinstance(version, str) or version not in _SCHEMA_RESOURCES:
        report.issues.append(
            Issue("schema.version", "Unsupported exact wire version", "/format_version")
        )
        return report
    for error in sorted(
        _validator(version).iter_errors(data), key=lambda error: str(error.absolute_path)
    ):
        report.issues.append(
            Issue(
                "schema.invalid",
                f"Invalid value for schema constraint: {error.validator}",
                _pointer(error.absolute_path),
            )
        )
    if not report.valid or highest == 0:
        return report
    report.checked_levels.append("references")
    report.issues.extend(
        _native_references(data) if version == CURRENT_FORMAT_VERSION else _legacy_references(data)
    )
    if not report.valid or highest == 1:
        return report
    report.issues.extend(execution_issues(data))
    if not report.valid:
        return report
    # The dependency is intentionally lazy: archive inspection has no replay cost.
    from omi.replay import replay

    report.checked_levels.append("replay")
    try:
        for _frame in replay(parse_record(data)):
            pass
    except OMIError as error:
        report.issues.append(
            Issue(error.code, error.message, error.path, event_ref=error.event_ref)
        )
    return report
