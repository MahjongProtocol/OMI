"""Strict bounded local JSON bindings. Data URLs are never dereferenced."""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from omi.types import NativeRecord, OMIError, Record, parse_record

MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_LINE_BYTES = 1024 * 1024
MAX_JSON_DEPTH = 64
SAFE_INTEGER_MAX = 2**53 - 1


def _read_bytes(path: Path, max_bytes: int = MAX_FILE_BYTES) -> bytes:
    if max_bytes <= 0:
        raise OMIError("invalid_limit", "File size limit must be positive")
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(max_bytes + 1)
    except OSError as exc:
        raise OMIError("local_io", "Could not read local input file") from exc
    if len(raw) > max_bytes:
        raise OMIError("file_size_limit", "Local input exceeds the configured file size limit")
    return raw


def _reject_constant(_: str) -> None:
    raise OMIError("invalid_number", "JSON numbers must be finite")


def _integer(text: str) -> int:
    value = int(text)
    if abs(value) > SAFE_INTEGER_MAX:
        raise OMIError("unsafe_integer", "JSON integer exceeds the interoperable safe range")
    return value


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise OMIError("duplicate_key", "Duplicate JSON object member")
        result[key] = value
    return result


def _check_depth(text: str) -> None:
    depth = 0
    quoted = False
    escaped = False
    for character in text:
        if quoted:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                quoted = False
        elif character == '"':
            quoted = True
        elif character in "[{":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise OMIError("depth_limit", "JSON nesting exceeds the supported limit")
        elif character in "]}":
            depth -= 1


def _check_values(value: Any, depth: int = 0) -> None:
    if depth > MAX_JSON_DEPTH:
        raise OMIError("depth_limit", "JSON nesting exceeds the supported limit")
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, str):
        if any(0xD800 <= ord(character) <= 0xDFFF for character in value):
            raise OMIError("invalid_unicode", "JSON strings must contain Unicode scalar values")
    elif isinstance(value, int):
        if abs(value) > SAFE_INTEGER_MAX:
            raise OMIError("unsafe_integer", "JSON integer exceeds the interoperable safe range")
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise OMIError("invalid_number", "JSON numbers must be finite")
        if value.is_integer() and abs(value) > SAFE_INTEGER_MAX:
            raise OMIError("unsafe_integer", "JSON integer exceeds the interoperable safe range")
    elif isinstance(value, list):
        for item in value:
            _check_values(item, depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise OMIError("invalid_json_value", "JSON object members require string names")
            _check_values(key, depth + 1)
            _check_values(item, depth + 1)
    else:
        raise OMIError("invalid_json_value", "Value is not supported by the JSON data model")


def _decode(raw: bytes) -> Any:
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise OMIError("invalid_utf8", "Local JSON input must use valid UTF-8") from exc
    if text.startswith("\ufeff"):
        raise OMIError("invalid_utf8", "UTF-8 byte order marks are not permitted")
    _check_depth(text)
    try:
        value = json.loads(
            text, object_pairs_hook=_pairs, parse_int=_integer, parse_constant=_reject_constant
        )
    except (json.JSONDecodeError, RecursionError, ValueError) as exc:
        if isinstance(exc, OMIError):
            raise
        raise OMIError("invalid_json", "Local input is not a valid JSON document") from exc
    _check_values(value)
    return value


def read_json(path: Path, *, max_bytes: int = MAX_FILE_BYTES) -> Any:
    return _decode(_read_bytes(path, max_bytes))


def read_jsonl(
    path: Path, *, max_bytes: int = MAX_FILE_BYTES, max_line_bytes: int = MAX_LINE_BYTES
) -> list[Any]:
    return _decode_lines(_read_bytes(path, max_bytes), max_line_bytes)


def _decode_lines(raw: bytes, max_line_bytes: int) -> list[Any]:
    if max_line_bytes <= 0:
        raise OMIError("invalid_limit", "Line size limit must be positive")
    lines = raw.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    result = []
    for line in lines:
        if len(line) > max_line_bytes:
            raise OMIError("line_size_limit", "JSONL line exceeds the configured size limit")
        if not line.strip():
            raise OMIError("jsonl_blank_line", "Blank lines are not permitted in JSONL")
        result.append(_decode(line))
    return result


def read_jsonl_with_source_digest(
    path: Path, *, max_bytes: int = MAX_FILE_BYTES, max_line_bytes: int = MAX_LINE_BYTES
) -> tuple[list[Any], str]:
    """Parse and hash one local raw-byte snapshot, avoiding provenance drift."""
    raw = _read_bytes(path, max_bytes)
    return _decode_lines(raw, max_line_bytes), hashlib.sha256(raw).hexdigest()


def read_record(path: Path) -> Record | NativeRecord:
    if Path(path).suffix.lower() != ".jsonl":
        root = read_json(path)
    else:
        lines = read_jsonl(path)
        if not lines or not isinstance(lines[0], dict) or lines[0].get("type") != "manifest":
            raise OMIError("jsonl_manifest", "The first JSONL entry must be a manifest")
        if set(lines[0]) != {"type", "record"} or not isinstance(lines[0]["record"], dict):
            raise OMIError("jsonl_envelope", "Invalid closed JSONL manifest envelope")
        root = lines[0]["record"]
        if "events" in root or "analyses" in root:
            raise OMIError("jsonl_manifest", "JSONL manifest must omit events and analyses")
        root["events"] = []
        root["analyses"] = []
        analysis_started = False
        for line in lines[1:]:
            if not isinstance(line, dict):
                raise OMIError("jsonl_envelope", "JSONL entry must be an object")
            kind = line.get("type")
            if kind == "event" and set(line) == {"type", "event"}:
                if analysis_started:
                    raise OMIError("jsonl_order", "Events must precede analysis entries")
                root["events"].append(line["event"])
            elif kind == "analysis" and set(line) == {"type", "analysis"}:
                analysis_started = True
                root["analyses"].append(line["analysis"])
            else:
                raise OMIError("jsonl_envelope", "Invalid closed JSONL entry envelope")
    from omi.validation import validate

    validate(root, levels=("schema",)).raise_for_errors()
    return parse_record(root)


def encode_json(value: Any, *, compact: bool = False) -> bytes:
    """Encode strict UTF-8 JSON; callers bound their complete output byte budget."""
    _check_values(value)
    text = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        indent=None if compact else 2,
        separators=(",", ":") if compact else None,
    )
    _check_depth(text)
    return text.encode("utf-8")


_encode = encode_json


def _atomic_write(raw: bytes, path: Path) -> None:
    if len(raw) > MAX_FILE_BYTES:
        raise OMIError("file_size_limit", "Output exceeds the supported file size limit")
    path = Path(path)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".omi-", delete=False) as stream:
            temporary = stream.name
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    except OSError as exc:
        raise OMIError("local_io", "Could not write local output file") from exc
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def write_json(value: Any, path: Path) -> None:
    _atomic_write(encode_json(value) + b"\n", path)


def write_jsonl(values: Iterable[Any], path: Path) -> None:
    output = bytearray()
    for value in values:
        line = encode_json(value, compact=True)
        if len(line) > MAX_LINE_BYTES:
            raise OMIError("line_size_limit", "Output JSONL line exceeds the supported size limit")
        output.extend(line)
        output.extend(b"\n")
        if len(output) > MAX_FILE_BYTES:
            raise OMIError("file_size_limit", "Output exceeds the supported file size limit")
    _atomic_write(bytes(output), path)


def write_text(text: str, path: Path) -> None:
    _check_values(text)
    _atomic_write(text.encode("utf-8"), path)


def write_record(record: Record | NativeRecord, path: Path) -> None:
    root = record.to_dict()
    from omi.validation import validate

    validate(root, levels=("schema",)).raise_for_errors()
    if Path(path).suffix.lower() != ".jsonl":
        write_json(root, path)
        return
    events = root.pop("events")
    analyses = root.pop("analyses")
    entries = [{"type": "manifest", "record": root}]
    entries.extend({"type": "event", "event": event} for event in events)
    entries.extend({"type": "analysis", "analysis": analysis} for analysis in analyses)
    write_jsonl(entries, path)


def sha256_source_bytes(path: Path) -> str:
    """Return the raw local file byte digest, not a canonical OMI/JCS digest."""
    return hashlib.sha256(_read_bytes(path)).hexdigest()
