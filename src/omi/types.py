"""Public archive types; semantic checks are separate validation layers."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from omi.rules import RuleProfile

FORMAT_VERSION = "0.1.0-draft.1"
CURRENT_FORMAT_VERSION = "0.2.0-draft.1"


def native_integer(value: Any) -> Any:
    """Normalize safe mathematical integers only at declared native integer positions."""
    if type(value) is float and value.is_integer() and abs(value) <= 2**53 - 1:
        return int(value)
    return value


@dataclass
class Issue:
    code: str
    message: str
    path: str = ""
    severity: str = "error"
    event_ref: str | None = None

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "path": self.path,
            "severity": self.severity,
        }
        if self.event_ref is not None:
            result["event_ref"] = self.event_ref
        return result


class OMIError(ValueError):
    def __init__(self, code: str, message: str, path: str = "", event_ref: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.path = path
        self.event_ref = event_ref

    def to_dict(self) -> dict[str, Any]:
        return Issue(self.code, self.message, self.path, event_ref=self.event_ref).to_dict()


def _shape(
    data: Any, required: set[str], optional: set[str] | frozenset[str] = frozenset()
) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise OMIError("invalid_object", "Expected a JSON object")
    unknown = set(data) - required - optional
    if unknown:
        raise OMIError("unknown_field", "Unrecognized structural field")
    missing = required - set(data)
    if missing:
        raise OMIError("missing_field", f"Missing field(s): {', '.join(sorted(missing))}")
    return data


@dataclass
class RuleSet:
    id: str
    version: str
    family: str
    players: int
    tile_set: str
    scoring: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "id": self.id,
                "version": self.version,
                "family": self.family,
                "players": self.players,
                "tile_set": self.tile_set,
                "scoring": self.scoring,
            }
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RuleSet:
        data = _shape(data, {"id", "version", "family", "players", "tile_set", "scoring"})
        return cls(**copy.deepcopy(data))

    @classmethod
    def load(cls, path: Path) -> RuleSet:
        from omi.io import read_json

        return cls.from_dict(read_json(path))

    @classmethod
    def default(cls) -> RuleSet:
        resource = files("omi.resources").joinpath("rules/riichi4-standard.json")
        return cls.from_dict(json.loads(resource.read_text(encoding="utf-8")))


@dataclass
class Event:
    event_id: str
    seq: int
    type: str
    data: dict[str, Any]
    source: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        result = {"event_id": self.event_id, "seq": self.seq, "type": self.type, "data": self.data}
        if self.source is not None:
            result["source"] = self.source
        return copy.deepcopy(result)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Event:
        data = _shape(data, {"event_id", "seq", "type", "data"}, {"source"})
        return cls(**copy.deepcopy(data))


@dataclass
class Record:
    record_id: str
    rules: RuleSet
    participants: list[dict[str, Any]]
    events: list[Event]
    source: dict[str, Any]
    profiles: list[str] = field(default_factory=lambda: ["core.record", "riichi4.record"])
    extensions: list[dict[str, Any]] = field(default_factory=list)
    analyses: list[dict[str, Any]] = field(default_factory=list)

    @property
    def format_version(self) -> str:
        return FORMAT_VERSION

    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "format": "omi",
                "format_version": FORMAT_VERSION,
                "record_id": self.record_id,
                "rules": self.rules.to_dict(),
                "participants": self.participants,
                "events": [event.to_dict() for event in self.events],
                "source": self.source,
                "profiles": self.profiles,
                "extensions": self.extensions,
                "analyses": self.analyses,
            }
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Record:
        data = _shape(
            data,
            {
                "format",
                "format_version",
                "record_id",
                "rules",
                "participants",
                "events",
                "source",
                "profiles",
                "extensions",
                "analyses",
            },
        )
        if data["format"] != "omi" or data["format_version"] != FORMAT_VERSION:
            raise OMIError("unsupported_format", "Unsupported OMI format or version")
        return cls(
            record_id=data["record_id"],
            rules=RuleSet.from_dict(data["rules"]),
            participants=copy.deepcopy(data["participants"]),
            events=[Event.from_dict(event) for event in data["events"]],
            source=copy.deepcopy(data["source"]),
            profiles=copy.deepcopy(data["profiles"]),
            extensions=copy.deepcopy(data["extensions"]),
            analyses=copy.deepcopy(data["analyses"]),
        )

    def write(self, path: Path) -> None:
        from omi.io import write_record

        write_record(self, path)


@dataclass
class NativeRecord:
    record_id: str
    rules: RuleProfile
    participants: list[dict[str, Any]]
    events: list[Event]
    source: dict[str, Any]
    profiles: list[str] = field(default_factory=lambda: ["core.record"])
    extensions: list[dict[str, Any]] = field(default_factory=list)
    analyses: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.participants = copy.deepcopy(self.participants)
        for participant in self.participants:
            if isinstance(participant, dict) and "seat" in participant:
                participant["seat"] = native_integer(participant["seat"])
        module = self.rules.modules.get("record", {})
        known_riichi = module.get("id") == "omi.riichi.record" and module.get("revision") in (
            "1",
            "2",
        )
        fields = {
            "start_hand": ("hand_number", "honba", "riichi_sticks", "dealer"),
            "draw": ("actor",),
            "discard": ("actor",),
            "chi": ("actor", "target"),
            "pon": ("actor", "target"),
            "open_kan": ("actor", "target"),
            "closed_kan": ("actor",),
            "added_kan": ("actor",),
            "riichi_declared": ("actor",),
            "riichi_accepted": ("actor",),
            "win": ("actor", "target"),
            "nuki": ("actor",),
            "draw_end": (),
        }
        normalized: list[Event] = []
        for event in self.events:
            data = copy.deepcopy(event.data)
            if known_riichi and event.type in fields and isinstance(data, dict):
                for key in fields[event.type]:
                    if key in data:
                        data[key] = native_integer(data[key])
                for key in ("scores", "deltas"):
                    if key in data and isinstance(data[key], list):
                        data[key] = [native_integer(value) for value in data[key]]
                if event.type == "win" and isinstance(data.get("source_result"), dict):
                    for key in ("han", "fu"):
                        wrapper = data["source_result"].get(key)
                        if isinstance(wrapper, dict) and wrapper.get("state") == "known":
                            if "value" in wrapper:
                                wrapper["value"] = native_integer(wrapper["value"])
            normalized.append(
                Event(
                    event.event_id,
                    native_integer(event.seq),
                    event.type,
                    data,
                    copy.deepcopy(event.source),
                )
            )
        self.events = normalized

    @property
    def format_version(self) -> str:
        return CURRENT_FORMAT_VERSION

    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "format": "omi",
                "format_version": CURRENT_FORMAT_VERSION,
                "record_id": self.record_id,
                "rules": self.rules.to_dict(),
                "participants": self.participants,
                "events": [event.to_dict() for event in self.events],
                "source": self.source,
                "profiles": self.profiles,
                "extensions": self.extensions,
                "analyses": self.analyses,
            }
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NativeRecord:
        from omi.rules import RuleProfile

        _shape(
            data,
            {
                "format",
                "format_version",
                "record_id",
                "rules",
                "participants",
                "events",
                "source",
                "profiles",
                "extensions",
                "analyses",
            },
        )
        if data["format"] != "omi" or data["format_version"] != CURRENT_FORMAT_VERSION:
            raise OMIError("unsupported_format", "Unsupported native OMI format or version")
        return cls(
            data["record_id"],
            RuleProfile.from_dict(data["rules"]),
            copy.deepcopy(data["participants"]),
            [Event.from_dict(event) for event in data["events"]],
            copy.deepcopy(data["source"]),
            copy.deepcopy(data["profiles"]),
            copy.deepcopy(data["extensions"]),
            copy.deepcopy(data["analyses"]),
        )

    def write(self, path: Path) -> None:
        from omi.io import write_record

        write_record(self, path)


def parse_record(data: dict[str, Any]) -> Record | NativeRecord:
    if not isinstance(data, dict):
        raise OMIError("invalid_object", "Expected a record object")
    version = data.get("format_version")
    if version == FORMAT_VERSION:
        return Record.from_dict(data)
    if version == CURRENT_FORMAT_VERSION:
        return NativeRecord.from_dict(data)
    raise OMIError("unsupported_format", "Unsupported OMI format or version")


@dataclass
class ValidationReport:
    issues: list[Issue] = field(default_factory=list)
    checked_levels: list[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "checked_levels": list(self.checked_levels),
            "issues": [issue.to_dict() for issue in self.issues],
        }

    def raise_for_errors(self) -> None:
        for issue in self.issues:
            if issue.severity == "error":
                raise OMIError(issue.code, issue.message, issue.path, issue.event_ref)


@dataclass
class ConversionReport:
    source_dialect: str
    target_profile: str
    items: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(
            {
                "source_dialect": self.source_dialect,
                "target_profile": self.target_profile,
                "items": self.items,
            }
        )

    def write(self, path: Path) -> None:
        from omi.io import write_json

        write_json(self.to_dict(), path)


@dataclass
class ImportResult:
    record: Record | NativeRecord
    report: ConversionReport


@dataclass
class ExportResult:
    events: list[dict[str, Any]]
    report: ConversionReport


@dataclass
class MigrationResult:
    record: NativeRecord
    report: ConversionReport
