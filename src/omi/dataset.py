"""Experimental observed-discard imitation export, not an RL trajectory builder."""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from omi.io import MAX_FILE_BYTES, MAX_LINE_BYTES, _atomic_write, encode_json, write_json
from omi.types import NativeRecord, OMIError, Record

PROFILE = "learning.observed-discard.experimental.v1"
MAX_EXPORT_BYTES = MAX_FILE_BYTES


@dataclass
class DatasetExport:
    samples: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile": PROFILE,
            "maturity": "experimental",
            "sample_unit": "observed-discard",
            "samples": self.samples,
            "skipped": self.skipped,
            "summary": {"samples": len(self.samples), "skipped": len(self.skipped)},
            "limitations": [
                "No legal-action masks or unobserved pass labels",
                "No reward, next-decision transition, or RL termination semantics",
                "Archive references are metadata and must not enter actor input",
                "Group/deduplicate source games before any training/test split",
            ],
        }


def iter_dataset(records: Iterable[Record | NativeRecord]) -> Iterator[dict[str, Any]]:
    """Yield detached sample or skipped rows, checking one entire record at a time."""
    from omi.decisions import _check_learning_profiles, _index, _origin
    from omi.observation import observe
    from omi.replay import _frames, _preflight

    for original in records:
        try:
            record = _preflight(original)
            _check_learning_profiles(record)
            slots = _index(record)
        except OMIError as exc:
            yield {
                "type": "skipped",
                "skipped": {"record_ref": original.record_id, "reason": exc.code},
            }
            continue
        for index, frame in enumerate(_frames(record, validated=True)):
            player = frame.current_actor
            if player is None or frame.phase != "awaiting_discard":
                continue
            slot = slots.get(index, {}).get(player)
            if not slot or slot.get("action", {}).get("type") != "discard":
                continue
            ref = {"record_ref": record.record_id, "event_ref": slot["commit_ref"]}
            if slot["evidence"].get("value", {}).get("resolution") in ("timeout", "rejected"):
                yield {"type": "skipped", "skipped": {**ref, "reason": "automatic_discard"}}
                continue
            if frame.origin_masked(player):
                yield {"type": "skipped", "skipped": {**ref, "reason": "origin_not_recorded"}}
                continue
            hand = frame.hands[player]
            if not hand or "?" in hand:
                yield {"type": "skipped", "skipped": {**ref, "reason": "own_hand_incomplete"}}
                continue
            sample = {
                "profile": PROFILE,
                **ref,
                "observation": observe(frame, player).to_dict(),
                "action": slot["action"],
                "discard_origin": _origin(frame, player, slot),
                "target_validity": {"observed_discard": True},
            }
            yield {"type": "sample", "sample": sample}


def build_dataset(records: Iterable[Record | NativeRecord]) -> DatasetExport:
    """Collect a small export under the original single-document budget."""
    result = DatasetExport()
    encoded_bytes = 4096
    for row in iter_dataset(records):
        item = row[row["type"]]
        encoded_bytes += len(encode_json(item)) + 2
        if encoded_bytes > MAX_EXPORT_BYTES:
            raise OMIError("output_size_limit", "Dataset export exceeds the supported output limit")
        (result.samples if row["type"] == "sample" else result.skipped).append(item)
    return result


def write_dataset(record: Record | NativeRecord, directory: Path) -> dict[str, Any]:
    """Publish one game as bounded JSONL shards and a manifest in a new directory."""
    directory = Path(directory)
    if directory.exists() or directory.is_symlink():
        raise OMIError("output_exists", "Dataset output must not already exist")
    shards: list[dict[str, Any]] = []
    manifest = DatasetExport().to_dict()
    del manifest["samples"], manifest["skipped"]
    manifest.update(binding="observed-discards-jsonl.v1", shards=shards)

    with tempfile.TemporaryDirectory(dir=directory.parent, prefix=".omi-") as temporary:
        stage = Path(temporary) / "dataset"
        stage.mkdir(mode=0o700)
        buffer = bytearray()

        def flush() -> None:
            if not buffer:
                return
            name = f"part-{len(shards):05d}.jsonl"
            _atomic_write(bytes(buffer), stage / name)
            shards.append(
                {
                    "file": name,
                    "bytes": len(buffer),
                    "rows": buffer.count(b"\n"),
                    "sha256": hashlib.sha256(buffer).hexdigest(),
                }
            )
            buffer.clear()

        for row in iter_dataset([record]):
            line = encode_json(row, compact=True)
            if len(line) > MAX_LINE_BYTES:
                raise OMIError("line_size_limit", "Dataset row exceeds the JSONL line limit")
            if len(line) + 1 > MAX_EXPORT_BYTES:
                raise OMIError("output_size_limit", "Dataset row exceeds the shard limit")
            if len(buffer) + len(line) + 1 > MAX_EXPORT_BYTES:
                flush()
            buffer.extend(line)
            buffer.extend(b"\n")
            key = "samples" if row["type"] == "sample" else "skipped"
            manifest["summary"][key] += 1
        flush()
        write_json(manifest, stage / "manifest.json")
        stage.rename(directory)
    return manifest
