"""Finite offline semantic catalogs; labels and numeric codes are not identity."""

from __future__ import annotations

import copy
import json
import math
import re
from functools import lru_cache
from importlib.resources import files
from typing import Any

from omi.types import OMIError

_KINDS = {
    "awards": "omi.riichi.awards",
    "labels": "omi.riichi.labels",
    "units": "omi.riichi.units",
    "provider_bindings": "omi.riichi.provider-bindings",
    "fu_reasons": "omi.riichi.fu-reasons",
}
_REVISION = "1"
_TOKEN = re.compile(r"[a-z][a-z0-9]*(?:\.[a-z][a-z0-9_-]*)+\Z", re.ASCII)
_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,255}\Z", re.ASCII)
_LANGUAGE = re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*\Z", re.ASCII)
_SAFE_INTEGER_MAX = 2**53 - 1


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise OMIError("catalog.invalid_resource", "Catalog has duplicate object fields")
        result[key] = value
    return result


def _check_json(value: Any, depth: int = 0) -> None:
    if depth > 64:
        raise OMIError("catalog.invalid_resource", "Catalog nesting is unsupported")
    if value is None or type(value) is bool:
        return
    if isinstance(value, str):
        if any(0xD800 <= ord(item) <= 0xDFFF for item in value):
            raise OMIError("catalog.invalid_resource", "Catalog contains invalid Unicode")
    elif type(value) is int:
        if abs(value) > _SAFE_INTEGER_MAX:
            raise OMIError("catalog.invalid_resource", "Catalog number is outside the safe range")
    elif type(value) is float:
        if not math.isfinite(value):
            raise OMIError("catalog.invalid_resource", "Catalog contains a nonfinite number")
        if value.is_integer() and abs(value) > _SAFE_INTEGER_MAX:
            raise OMIError("catalog.invalid_resource", "Catalog number is outside the safe range")
    elif isinstance(value, list):
        for child in value:
            _check_json(child, depth + 1)
    elif isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise OMIError("catalog.invalid_resource", "Catalog object field is invalid")
            _check_json(key, depth + 1)
            _check_json(child, depth + 1)
    else:
        raise OMIError("catalog.invalid_resource", "Catalog value is not supported JSON")


def _text(value: Any) -> str:
    if not isinstance(value, str) or _TEXT.fullmatch(value) is None:
        raise OMIError("catalog.invalid_identifier", "Expected a bounded ASCII identifier")
    return value


def _token(value: Any) -> str:
    if not isinstance(value, str) or _TOKEN.fullmatch(value) is None or len(value) > 256:
        raise OMIError("catalog.invalid_identifier", "Expected a namespaced ASCII identifier")
    return value


def _revision(value: Any) -> str:
    if type(value) is not str or value != _REVISION:
        raise OMIError("catalog.unsupported_revision", "Catalog revision is not locally supported")
    return value


def _reference(value: Any) -> tuple[str, str]:
    if not isinstance(value, dict) or set(value) != {"id", "revision"}:
        raise OMIError(
            "catalog.invalid_reference", "Expected an exact catalog definition reference"
        )
    return _token(value["id"]), _revision(value["revision"])


def _index(entries: Any, key: str = "id") -> dict[str, dict[str, Any]]:
    if not isinstance(entries, list):
        raise OMIError("catalog.invalid_resource", "Catalog collection is invalid")
    result: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise OMIError("catalog.invalid_resource", "Catalog entry is invalid")
        identity = _token(entry.get(key))
        if identity in result:
            raise OMIError("catalog.invalid_resource", "Catalog identity is duplicated")
        result[identity] = entry
    return result


@lru_cache(maxsize=1)
def _catalogs() -> dict[str, dict[str, Any]]:
    """Load only fixed package resources; never resolve caller-provided locations."""
    catalogs: dict[str, dict[str, Any]] = {}
    try:
        for kind, identity in _KINDS.items():
            raw = files("omi.resources").joinpath("catalogs", kind + ".json").read_text("utf-8")
            if len(raw.encode("utf-8")) > 1024 * 1024:
                raise OMIError("catalog.invalid_resource", "Catalog exceeds the local size limit")
            data = json.loads(raw, object_pairs_hook=_pairs)
            _check_json(data)
            if not isinstance(data, dict) or data.get("id") != identity:
                raise OMIError("catalog.invalid_resource", "Catalog identity does not match")
            _revision(data.get("revision"))
            catalogs[kind] = data
        _check_integrity(catalogs)
    except (OSError, UnicodeError, ValueError, TypeError, KeyError, RecursionError) as error:
        if isinstance(error, OMIError):
            raise
        raise OMIError(
            "catalog.invalid_resource", "Could not load a valid local catalog"
        ) from error
    return catalogs


def _check_integrity(catalogs: dict[str, dict[str, Any]]) -> None:
    concepts = _index(catalogs["awards"]["concepts"])
    definitions = _index(catalogs["awards"]["definitions"])
    reasons = _index(catalogs["fu_reasons"]["reasons"])
    fu_definitions = _index(catalogs["fu_reasons"]["definitions"])
    units = _index(catalogs["units"]["units"])
    labels = _index(catalogs["labels"]["entries"], "concept_id")
    if labels.keys() != (concepts | reasons).keys():
        raise OMIError("catalog.invalid_resource", "Presentation coverage is incomplete")
    for concept in concepts.values():
        if any(parent not in concepts for parent in concept["broader"]):
            raise OMIError("catalog.invalid_resource", "Broader concept cannot be resolved")
    for identity, entry in definitions.items():
        _revision(entry.get("revision"))
        if entry["concept_id"] not in concepts or entry["valuation"]["unit"] not in units:
            raise OMIError(
                "catalog.invalid_resource", "Award semantic reference cannot be resolved"
            )
        if identity != entry["id"]:
            raise OMIError("catalog.invalid_resource", "Definition identity does not match")
    for entry in fu_definitions.values():
        _revision(entry.get("revision"))
        if entry["reason_id"] not in reasons or entry["unit"] not in units:
            raise OMIError("catalog.invalid_resource", "Fu semantic reference cannot be resolved")
    for entry in labels.values():
        if set(entry["labels"]) != {"zh-Hans", "ja", "en"} or any(
            not isinstance(value, str) or not value for value in entry["labels"].values()
        ):
            raise OMIError("catalog.invalid_resource", "Reviewed language coverage is invalid")
    native_keys: set[tuple[str, str, int]] = set()
    for entry in catalogs["provider_bindings"]["bindings"]:
        native = entry["native"]
        code = native["id"]
        _native_code(code)
        provider = entry["provider"]
        key = (_text(provider["id"]), _text(provider["version"]), code)
        if key in native_keys:
            raise OMIError("catalog.invalid_resource", "Native dictionary code is duplicated")
        native_keys.add(key)
        identity, _ = _reference(entry["definition_ref"])
        if (
            identity not in definitions
            or definitions[identity]["concept_id"] != entry["concept_id"]
        ):
            raise OMIError("catalog.invalid_resource", "Native award reference cannot be resolved")
        if type(native["is_yakuman"]) is not bool:
            raise OMIError("catalog.invalid_resource", "Native Boolean metadata is invalid")
        if entry["unit"] != definitions[identity]["valuation"]["unit"]:
            raise OMIError("catalog.invalid_resource", "Native unit reference does not match")
    reason_keys: set[tuple[str, str, str]] = set()
    for entry in catalogs["fu_reasons"]["native_bindings"]:
        provider = entry["provider"]
        key = (_text(provider["id"]), _text(provider["version"]), _text(entry["native_reason"]))
        if key in reason_keys:
            raise OMIError("catalog.invalid_resource", "Native fu reason is duplicated")
        reason_keys.add(key)
        refs = entry.get("candidate_definition_refs", [entry.get("definition_ref")])
        for ref in refs:
            identity, _ = _reference(ref)
            if identity not in fu_definitions:
                raise OMIError("catalog.invalid_resource", "Native fu reference cannot be resolved")


def load_catalog(kind: str, revision: str = "1") -> dict[str, Any]:
    """Return an independent snapshot of an exact locally packaged catalog."""
    _revision(revision)
    if not isinstance(kind, str) or kind not in _KINDS:
        raise OMIError("catalog.unknown_kind", "Catalog kind is not locally supported")
    return copy.deepcopy(_catalogs()[kind])


def _lookup(kind: str, collection: str, identity: Any, code: str) -> dict[str, Any]:
    token = _token(identity)
    for entry in _catalogs()[kind][collection]:
        if entry["id"] == token:
            return copy.deepcopy(entry)
    raise OMIError(code, "Identity is not present in the local catalog")


def award_concept(concept_id: str) -> dict[str, Any]:
    return _lookup("awards", "concepts", concept_id, "catalog.unknown_concept")


def award_definition(definition_ref: dict[str, str]) -> dict[str, Any]:
    identity, _ = _reference(definition_ref)
    return _lookup("awards", "definitions", identity, "catalog.unknown_definition")


def fu_reason(reason_id: str) -> dict[str, Any]:
    return _lookup("fu_reasons", "reasons", reason_id, "catalog.unknown_reason")


def fu_definition(definition_ref: dict[str, str]) -> dict[str, Any]:
    identity, _ = _reference(definition_ref)
    return _lookup("fu_reasons", "definitions", identity, "catalog.unknown_definition")


def label(concept_id: str, language: str = "zh-Hans", fallback: str = "en") -> str:
    """Choose presentation by language tag; never perform label-to-identity lookup."""
    identity = _token(concept_id)
    for tag in (language, fallback):
        if not isinstance(tag, str) or _LANGUAGE.fullmatch(tag) is None or len(tag) > 35:
            raise OMIError("catalog.invalid_language", "Expected a bounded language tag")
    for entry in _catalogs()["labels"]["entries"]:
        if entry["concept_id"] == identity:
            by_tag = {key.casefold(): value for key, value in entry["labels"].items()}
            for tag in (language, fallback):
                if tag.casefold() in by_tag:
                    return str(by_tag[tag.casefold()])
            raise OMIError("catalog.unknown_label", "No label is available for those languages")
    raise OMIError("catalog.unknown_concept", "Identity has no local presentation label")


def _native_code(value: Any) -> int:
    if type(value) is not int or not 0 <= value <= _SAFE_INTEGER_MAX:
        raise OMIError("catalog.invalid_native_code", "Expected a nonnegative safe integer code")
    return value


def resolve_native_award(
    provider_id: str,
    provider_version: str,
    native_id: int,
    binding_revision: str = "1",
) -> dict[str, Any] | None:
    """Resolve only a code in its exact versioned dictionary; unknown remains unknown."""
    _revision(binding_revision)
    provider, version = _text(provider_id), _text(provider_version)
    code = _native_code(native_id)
    for entry in _catalogs()["provider_bindings"]["bindings"]:
        if (
            entry["provider"] == {"id": provider, "version": version}
            and entry["native"]["id"] == code
        ):
            return copy.deepcopy(entry)
    return None


def resolve_native_fu(
    reason: str,
    provider_id: str = "mahjong-python",
    provider_version: str = "2.0.0",
    binding_revision: str = "1",
) -> dict[str, Any] | None:
    """Resolve a native reason without inventing its group or context attribution."""
    _revision(binding_revision)
    provider, version, native = _text(provider_id), _text(provider_version), _text(reason)
    for entry in _catalogs()["fu_reasons"]["native_bindings"]:
        if (
            entry["provider"] == {"id": provider, "version": version}
            and entry["native_reason"] == native
        ):
            return copy.deepcopy(entry)
    return None
