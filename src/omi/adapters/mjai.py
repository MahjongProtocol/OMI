"""Independently authored adapters for named mjai event dialects.

Source payloads remain archival assertions. Export regenerates represented fields
from current OMI data and conservatively rejects unknown semantics after edits.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from uuid import uuid4

from omi.io import MAX_FILE_BYTES, MAX_LINE_BYTES, encode_json, read_jsonl_with_source_digest
from omi.rules import RuleProfile, operation_issues
from omi.types import (
    CURRENT_FORMAT_VERSION,
    ConversionReport,
    Event,
    ExportResult,
    ImportResult,
    NativeRecord,
    OMIError,
    Record,
    RuleSet,
)
from omi.validation import validate

LAB = "riichilab-log-v1"
DIALECT_COMMITS = {
    "mjai-original-v1": "312c0c6f8446ca69ecc58e246840bffdad656541",
    "mortal-event-v1": "0cff2b52982be5b1163aa9a62fb01f03ce91e0d2",
}
_TYPES = {
    "start_game": "start_game",
    "start_kyoku": "start_hand",
    "tsumo": "draw",
    "dahai": "discard",
    "chi": "chi",
    "pon": "pon",
    "daiminkan": "open_kan",
    "ankan": "closed_kan",
    "kakan": "added_kan",
    "reach": "riichi_declared",
    "reach_accepted": "riichi_accepted",
    "dora": "dora",
    "hora": "win",
    "ryukyoku": "draw_end",
    "end_kyoku": "end_hand",
    "end_game": "end_game",
}
_FIELDS = {
    "start_game": {},
    "start_kyoku": {
        "bakaze": "round_wind",
        "kyoku": "hand_number",
        "honba": "honba",
        "kyotaku": "riichi_sticks",
        "oya": "dealer",
        "scores": "scores",
        "tehais": "hands",
        "dora_marker": "dora_indicator",
    },
    "tsumo": {"actor": "actor", "pai": "tile"},
    "dahai": {"actor": "actor", "pai": "tile", "tsumogiri": "tsumogiri"},
    "chi": {"actor": "actor", "target": "target", "pai": "tile", "consumed": "consumed"},
    "pon": {"actor": "actor", "target": "target", "pai": "tile", "consumed": "consumed"},
    "daiminkan": {
        "actor": "actor",
        "target": "target",
        "pai": "tile",
        "consumed": "consumed",
    },
    "ankan": {"actor": "actor", "consumed": "consumed"},
    "kakan": {"actor": "actor", "pai": "tile", "consumed": "consumed"},
    "kita": {"actor": "actor", "pai": "tile"},
    "reach": {"actor": "actor"},
    "reach_accepted": {"actor": "actor", "scores": "scores", "deltas": "deltas"},
    "dora": {"dora_marker": "tile"},
    "hora": {
        "actor": "actor",
        "target": "target",
        "pai": "tile",
        "scores": "scores",
        "deltas": "deltas",
    },
    "ryukyoku": {"reason": "reason", "scores": "scores", "deltas": "deltas"},
    "end_kyoku": {},
    "end_game": {},
}
_OPTIONAL = {
    "reach_accepted": {"scores", "deltas"},
    "hora": {"pai", "scores", "deltas"},
    "ryukyoku": {"reason", "scores", "deltas"},
}


def _dialect(dialect: str) -> None:
    if dialect != LAB and dialect not in DIALECT_COMMITS:
        raise OMIError("unsupported_dialect", "Unknown mjai dialect")


def _item(
    report: ConversionReport, path: str, status: str, reason: str, impact: str | None = None
) -> None:
    item = {"path": path, "status": status, "reason": reason}
    if impact is not None:
        item["impact"] = impact
    report.items.append(item)


def _mapped_fields(kind: str, dialect: str) -> dict[str, str]:
    fields = dict(_FIELDS[kind])
    if dialect == "mortal-event-v1":
        if kind == "reach_accepted":
            fields = {"actor": "actor"}
        elif kind == "hora":
            fields = {"actor": "actor", "target": "target", "deltas": "deltas"}
        elif kind == "ryukyoku":
            fields = {"deltas": "deltas"}
    return fields


def _fingerprint(record: Record | NativeRecord) -> str:
    """Implementation-local edit detector, not a canonical OMI content digest."""
    rule_data = record.rules.to_dict()
    if isinstance(record, NativeRecord):
        # Descriptive profile identity/provenance does not change game semantics.
        rule_data = {
            key: value
            for key, value in rule_data.items()
            if key not in {"id", "revision", "provenance"}
        }
    data = {
        "rules": rule_data,
        "participants": record.participants,
        "events": [{"type": event.type, "data": event.data} for event in record.events],
    }
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _impact(kind: str, field: str) -> str:
    if kind in {"hora", "ryukyoku"} or any(
        term in field.lower() for term in ("pao", "fan", "fu", "yaku", "score", "ura")
    ):
        return "exact_scoring"
    return "uninterpreted_semantics"


def _array_scores(value: Any, players: int) -> list[int]:
    if (
        not isinstance(value, list)
        or len(value) != players
        or any(type(item) is not int for item in value)
    ):
        raise OMIError("invalid_source", "Scores and deltas must match the table")
    return list(value)


def _track_scores(
    kind: str, data: dict[str, Any], prior: list[int] | None, players: int
) -> list[int] | None:
    if kind == "start_game":
        return None
    if "scores" in data:
        scores = _array_scores(data["scores"], players)
        if "deltas" in data and prior is not None:
            deltas = _array_scores(data["deltas"], players)
            if scores != [a + b for a, b in zip(prior, deltas, strict=True)]:
                raise OMIError(
                    "invalid_source", "Source scores conflict with prior scores and deltas"
                )
        return scores
    if "deltas" in data:
        deltas = _array_scores(data["deltas"], players)
        return None if prior is None else [a + b for a, b in zip(prior, deltas, strict=True)]
    if kind == "reach_accepted" and prior is not None:
        result = list(prior)
        actor = data["actor"]
        if type(actor) is not int or not 0 <= actor < players:
            raise OMIError("invalid_source", "Actor must be a seat at this table")
        result[actor] -= 1000
        return result
    return None if kind in {"hora", "ryukyoku"} else prior


def import_mjai(
    source: Path | Iterable[dict[str, Any]],
    *,
    dialect: str,
    rules: RuleSet | RuleProfile,
    preserve_source: bool = True,
) -> ImportResult:
    """Import local committed events; unknown semantics stay archival only."""
    _dialect(dialect)
    native_profile = rules if isinstance(rules, RuleProfile) else None
    players = rules.players
    if native_profile is not None:
        if native_profile.family != "riichi" or (players != 4 and dialect != LAB):
            raise OMIError("unsupported_rules", "The selected dialect cannot represent this table")
        issues = operation_issues(native_profile, "record")
        if issues:
            first = issues[0]
            raise OMIError(first.code, first.message, first.path)
    elif (
        dialect == LAB
        or not isinstance(rules, RuleSet)
        or rules.family != "riichi"
        or players != 4
        or rules.tile_set != "riichi-136"
    ):
        raise OMIError("unsupported_rules", "Choose a compatible native or legacy rule profile")
    report = ConversionReport(
        dialect, CURRENT_FORMAT_VERSION if native_profile is not None else "riichi4.record"
    )
    source_info: dict[str, Any] = {
        "kind": "mjai",
        "dialect": dialect,
        **(
            {"log_revision": "1"}
            if dialect == LAB
            else {"upstream_commit": DIALECT_COMMITS[dialect]}
        ),
        "preservation": "semantic_json" if preserve_source else "represented_fields_only",
    }
    if isinstance(source, Path):
        payloads, source_info["raw_bytes_sha256"] = read_jsonl_with_source_digest(source)
    else:
        payloads = []
        total = 0
        for payload in source:
            encoded = encode_json(payload, compact=True)
            if len(encoded) > MAX_LINE_BYTES:
                raise OMIError("line_size_limit", "Source event exceeds the supported line size")
            total += len(encoded) + 1
            if total > MAX_FILE_BYTES:
                raise OMIError("file_size_limit", "Source events exceed the supported size")
            payloads.append(copy.deepcopy(payload))
    events: list[Event] = []
    participants: list[dict[str, Any]] = [{"seat": seat} for seat in range(players)]
    latest_scores: list[int] | None = None
    hand_count = 0
    for index, payload in enumerate(payloads):
        path = f"/events/{index}"
        if not isinstance(payload, dict) or not isinstance(payload.get("type"), str):
            raise OMIError("invalid_source", "Source event requires a string type", path)
        kind = payload["type"]
        data: dict[str, Any] = {}
        event_type = _TYPES.get(kind, "opaque")
        if dialect == LAB:
            if kind == "kita":
                if players != 3 or payload.get("pai") != "N":
                    raise OMIError(
                        "invalid_source", "North extraction requires three players and North", path
                    )
                event_type = "nuki"
            if kind == "hora" and "tsumo" in payload:
                if payload["tsumo"] is not (payload.get("target") == payload.get("actor")):
                    raise OMIError(
                        "invalid_source", "Win method conflicts with actor and target", path
                    )
            if kind == "start_kyoku" and (
                not isinstance(payload.get("tehais"), list) or len(payload["tehais"]) != players
            ):
                raise OMIError(
                    "invalid_source", "Initial hand count does not match the table", path
                )

        mapped = {"type"}
        if event_type == "opaque":
            data = {"source_type": kind}
            _item(
                report,
                path,
                "opaque_preserved" if preserve_source else "dropped_with_consent",
                "Unknown or non-committed event",
                "replay",
            )
            latest_scores = None
        else:
            fields = _mapped_fields(kind, dialect)
            missing = set(fields) - set(payload) - _OPTIONAL.get(kind, set())
            if kind == "start_kyoku" and missing == {"scores"}:
                if latest_scores is None:
                    event_type = "opaque"
                    data = {"source_type": kind}
                    _item(
                        report,
                        path + "/data/scores",
                        "missing",
                        "No explicit initial scores or exact prior settlement",
                        "replay",
                    )
                else:
                    data["scores"] = list(latest_scores)
                    _item(
                        report,
                        path + "/data/scores",
                        "derived_exact",
                        "Derived from explicit earlier scores and known settlements",
                        "replay",
                    )
                missing.clear()
            if missing:
                raise OMIError(
                    "invalid_source",
                    "Missing required field(s): " + ", ".join(sorted(missing)),
                    path,
                )
            if event_type != "opaque":
                for native, omi in fields.items():
                    if native in payload:
                        if (
                            dialect == "mortal-event-v1"
                            and native == "deltas"
                            and payload[native] is None
                        ):
                            _item(
                                report,
                                path + "/data/deltas",
                                "missing",
                                "Optional source null does not assert zero deltas",
                                "exact_scoring",
                            )
                            continue
                        data[omi] = copy.deepcopy(payload[native])
                        mapped.add(native)
                        _item(report, path + "/data/" + omi, "preserved", "Direct dialect mapping")
                if kind == "start_kyoku":
                    hand_count += 1
                    data["hand_id"] = f"hand-{hand_count:04d}"
                    _item(
                        report,
                        path + "/data/hand_id",
                        "derived_exact",
                        "Local hand reference assigned from recorded hand order",
                    )
                if kind == "hora":
                    result: dict[str, Any] = {}
                    for native, omi in (("yakus", "yaku"), ("fan", "han"), ("fu", "fu")):
                        if dialect == "mjai-original-v1" and native in payload:
                            value = payload[native]
                            if native == "fan" and type(value) is int and value >= 100:
                                result[omi] = {"state": "not_applicable"}
                                _item(
                                    report,
                                    path + "/data/source_result/han",
                                    "opaque_preserved",
                                    "Original fan >=100 is a yakuman sentinel, not ordinary han",
                                    "exact_scoring",
                                )
                            else:
                                result[omi] = {"state": "known", "value": copy.deepcopy(value)}
                                _item(
                                    report,
                                    path + "/data/source_result/" + omi,
                                    "preserved",
                                    "Source scoring assertion; no independent recalculation",
                                )
                            mapped.add(native)
                        else:
                            result[omi] = {"state": "missing"}
                            _item(
                                report,
                                path + "/data/source_result/" + omi,
                                "missing",
                                "Source dialect does not provide this scoring assertion",
                                "exact_scoring",
                            )
                    data["source_result"] = result
                    ura = "uradora_markers" if dialect == "mjai-original-v1" else "ura_markers"
                    if ura in payload and not (
                        dialect == "mortal-event-v1" and payload[ura] is None
                    ):
                        data["ura_indicators"] = copy.deepcopy(payload[ura])
                        mapped.add(ura)
                        _item(
                            report,
                            path + "/data/ura_indicators",
                            "preserved",
                            "Explicit source ura set, including known empty lists",
                        )
                    else:
                        _item(
                            report,
                            path + "/data/ura_indicators",
                            "missing",
                            "Omission or optional null does not establish an empty ura set",
                            "exact_scoring",
                        )
                    if "tile" not in data:
                        _item(
                            report,
                            path + "/data/tile",
                            "missing",
                            "Source winning tile is absent",
                            "exact_scoring",
                        )
                if kind == "start_game" and "names" in payload:
                    names = payload["names"]
                    if (
                        not isinstance(names, list)
                        or len(names) != players
                        or not all(isinstance(name, str) for name in names)
                    ):
                        raise OMIError("invalid_source", "Names must match the table", path)
                    for seat, name in enumerate(names):
                        participants[seat]["name"] = name
                    mapped.add("names")
                latest_scores = _track_scores(kind, data, latest_scores, players)
        for field in sorted(set(payload) - mapped):
            _item(
                report,
                path + "/source/payload/" + field,
                "opaque_preserved" if preserve_source else "dropped_with_consent",
                "Field is archived without interpreting its semantics"
                if preserve_source
                else "Source preservation was explicitly disabled",
                _impact(kind, field),
            )
        archival = (
            {"dialect": dialect, "payload": copy.deepcopy(payload)} if preserve_source else None
        )
        events.append(Event(f"event-{index:06d}", index, event_type, data, archival))
    record: Record | NativeRecord
    if native_profile is None:
        assert isinstance(rules, RuleSet)
        record = Record(
            "mjai-" + uuid4().hex, copy.deepcopy(rules), participants, events, source_info
        )
    else:
        record = NativeRecord(
            "mjai-" + uuid4().hex, native_profile, participants, events, source_info
        )
    validate(record, levels=("schema",)).raise_for_errors()
    record.source["edit_fingerprint"] = _fingerprint(record)
    return ImportResult(record, report)


def _loss(report: ConversionReport, path: str, reason: str, policy: str) -> None:
    if policy == "fail":
        raise OMIError("conversion_loss", reason, path)
    _item(report, path, "dropped_with_consent", reason)


def _participant_names(
    record: Record | NativeRecord, report: ConversionReport, policy: str
) -> list[str] | None:
    """A names array requires all seats. Placeholders would fabricate data."""
    players = record.rules.players
    for index, participant in enumerate(record.participants):
        for field in ("id", "source"):
            if field in participant:
                _loss(
                    report,
                    f"/participants/{index}/{field}",
                    "Target mjai has no participant metadata slot for this field",
                    policy,
                )
    named = [
        (index, participant)
        for index, participant in enumerate(record.participants)
        if "name" in participant
    ]
    if not named:
        return None
    complete = (
        len(record.participants) == players
        and len(named) == players
        and {participant["seat"] for participant in record.participants} == set(range(players))
        and any(event.type == "start_game" for event in record.events)
    )
    if not complete:
        for index, _ in named:
            _loss(
                report,
                f"/participants/{index}/name",
                "Target names array requires all names and a start_game event",
                policy,
            )
        return None
    names = {participant["seat"]: participant["name"] for _, participant in named}
    for index, _ in named:
        _item(
            report,
            f"/participants/{index}/name",
            "preserved",
            "Current participant name is represented in the target start_game names array",
        )
    return [names[seat] for seat in range(players)]


def export_mjai(
    record: Record | NativeRecord, *, dialect: str, loss_policy: str = "fail"
) -> ExportResult:
    """Export current semantics, refusing unsupported data unless loss is allowed."""
    _dialect(dialect)
    if loss_policy not in {"fail", "allow"}:
        raise OMIError("invalid_loss_policy", "Loss policy must be fail or allow")
    validate(record, levels=("schema",)).raise_for_errors()
    report = ConversionReport("omi:" + record.format_version, dialect)
    for field in ("analyses", "extensions"):
        if getattr(record, field):
            _loss(report, "/" + field, "Target dialect cannot express OMI " + field, loss_policy)
    if (
        record.rules.family != "riichi"
        or record.rules.players not in ((3, 4) if dialect == LAB else (4,))
        or (dialect == LAB and not isinstance(record, NativeRecord))
    ):
        raise OMIError(
            "unsupported_rules", "The selected mjai dialect does not support this record"
        )
    participant_names = _participant_names(record, report, loss_policy)
    _item(
        report,
        "/rules",
        "missing",
        "Target mjai has no explicit complete rules contract",
        "external_rules_required",
    )
    edited = record.source.get("edit_fingerprint") != _fingerprint(record)
    reverse = {value: key for key, value in _TYPES.items()}
    if dialect == LAB and record.rules.players == 3:
        reverse["nuki"] = "kita"
    output: list[dict[str, Any]] = []
    for index, event in enumerate(record.events):
        path = f"/events/{index}"
        archival = event.source or {}
        if "tile_ids" in archival:
            _loss(
                report,
                path + "/source/tile_ids",
                "Target dialect cannot preserve physical tile identities",
                loss_policy,
            )
        raw = archival.get("payload", {})
        same = archival.get("dialect") == dialect
        if event.type == "opaque":
            if (
                same
                and isinstance(raw, dict)
                and not edited
                and raw.get("type") == event.data.get("source_type")
            ):
                output.append(copy.deepcopy(raw))
                _item(
                    report, path, "opaque_preserved", "Opaque source event; execution unsupported"
                )
            else:
                _loss(report, path, "Opaque semantics cannot be translated or edited", loss_policy)
            continue
        if event.type not in reverse:
            _loss(report, path, "Target dialect cannot represent this event", loss_policy)
            continue
        kind = reverse[event.type]
        if kind == "start_kyoku" and "hands" not in event.data:
            raise OMIError(
                "conversion_loss",
                "Target mjai requires starting hands and cannot represent an absent vector",
                path + "/data/hands",
            )
        fields = _mapped_fields(kind, dialect)
        source_dialect = archival.get("dialect")
        known_native = {"type"}
        if source_dialect in DIALECT_COMMITS or source_dialect == LAB:
            known_native |= set(_mapped_fields(kind, source_dialect))
        if kind == "hora":
            if source_dialect == "mjai-original-v1":
                known_native |= {"fan", "fu", "yakus", "uradora_markers"}
            elif source_dialect in ("mortal-event-v1", LAB):
                known_native.add("ura_markers")
        if source_dialect == "mortal-event-v1" and isinstance(raw, dict):
            for optional in ("deltas", "ura_markers"):
                if optional in raw and raw[optional] is None:
                    known_native.discard(optional)
        if kind == "start_game":
            known_native.add("names")
        native: dict[str, Any] = {"type": kind}
        if isinstance(raw, dict):
            for field in sorted(set(raw) - known_native):
                if same and not edited:
                    native[field] = copy.deepcopy(raw[field])
                    _item(
                        report,
                        path + "/" + field,
                        "opaque_preserved",
                        "Same-dialect archival field; semantics unverified",
                    )
                else:
                    _loss(
                        report,
                        path + "/" + field,
                        "Uninterpreted source field cannot survive translation or edits",
                        loss_policy,
                    )
        expressed = set(fields.values())
        if kind == "start_kyoku":
            expressed.add("hand_id")
        if kind == "hora":
            expressed.add("source_result")
            ura = "uradora_markers" if dialect == "mjai-original-v1" else "ura_markers"
            if "ura_indicators" in event.data:
                native[ura] = copy.deepcopy(event.data["ura_indicators"])
                expressed.add("ura_indicators")
            result = event.data.get("source_result", {})
            for omi, source_field in (("han", "fan"), ("fu", "fu"), ("yaku", "yakus")):
                value = result.get(omi, {"state": "missing"})
                if value["state"] == "known":
                    if dialect == "mjai-original-v1":
                        native[source_field] = copy.deepcopy(value["value"])
                    else:
                        _loss(
                            report,
                            path + "/data/source_result/" + omi,
                            "Target dialect cannot express this scoring assertion",
                            loss_policy,
                        )
                elif value["state"] == "not_applicable" and omi == "han":
                    sentinel = raw.get("fan") if isinstance(raw, dict) else None
                    if (
                        dialect == "mjai-original-v1"
                        and type(sentinel) is int
                        and sentinel >= 100
                        and same
                        and not edited
                    ):
                        native["fan"] = sentinel
                    else:
                        _loss(
                            report,
                            path + "/data/source_result/" + omi,
                            "Target cannot express this knowledge state without source sentinel",
                            loss_policy,
                        )
                elif value["state"] != "missing":
                    _loss(
                        report,
                        path + "/data/source_result/" + omi,
                        "Target cannot express this knowledge state",
                        loss_policy,
                    )
        if kind == "start_game":
            if participant_names is not None:
                native["names"] = list(participant_names)
        for omi in sorted(set(event.data) - expressed):
            _loss(
                report,
                path + "/data/" + omi,
                "Target dialect cannot express this field",
                loss_policy,
            )
        for source_field, omi in fields.items():
            if omi in event.data:
                native[source_field] = copy.deepcopy(event.data[omi])
        output.append(native)
    return ExportResult(output, report)
