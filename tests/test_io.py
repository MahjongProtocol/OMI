import json
from pathlib import Path

import pytest

from omi.io import (
    MAX_JSON_DEPTH,
    encode_json,
    read_json,
    read_jsonl,
    read_jsonl_with_source_digest,
    read_record,
    sha256_source_bytes,
    write_json,
    write_jsonl,
    write_record,
    write_text,
)
from omi.types import Event, OMIError, Record, RuleSet


@pytest.mark.parametrize(
    "payload,code",
    [
        (b'{"nested":{"x":1,"x":2}}', "duplicate_key"),
        (b'{"x":NaN}', "invalid_number"),
        (b'{"x":Infinity}', "invalid_number"),
        (b'{"x":1e400}', "invalid_number"),
        (b'{"x":9007199254740992}', "unsafe_integer"),
        (b'{"x":9007199254740992.0}', "unsafe_integer"),
        (b'{"x":9.007199254740992e15}', "unsafe_integer"),
        (b'{"x":"\\ud800"}', "invalid_unicode"),
        (b'{"x":"\xff"}', "invalid_utf8"),
        (b"\xef\xbb\xbf{}", "invalid_utf8"),
    ],
)
def test_untrusted_json_rejected_without_echoing_source(
    tmp_path: Path, payload: bytes, code: str
) -> None:
    path = tmp_path / "hostile.json"
    path.write_bytes(payload)
    with pytest.raises(OMIError) as caught:
        read_json(path)
    assert caught.value.code == code
    assert "9007199254740992" not in caught.value.message
    assert "hostile.json" not in caught.value.message


def test_depth_and_sizes_rejected_before_parsing(tmp_path: Path) -> None:
    path = tmp_path / "deep.json"
    path.write_text("[" * (MAX_JSON_DEPTH + 1) + "0" + "]" * (MAX_JSON_DEPTH + 1))
    with pytest.raises(OMIError) as caught:
        read_json(path)
    assert caught.value.code == "depth_limit"
    path.write_text('"abcdefghijklmnop"')
    with pytest.raises(OMIError) as caught:
        read_json(path, max_bytes=4)
    assert caught.value.code == "file_size_limit"


def test_json_and_jsonl_same_logical_archive_and_hash_exact_bytes(tmp_path: Path) -> None:
    record = Record(
        "synthetic",
        RuleSet.default(),
        [{"seat": i} for i in range(4)],
        [Event("e0", 0, "start_game", {})],
        {"kind": "synthetic", "url": "https://invalid.example/never-fetch"},
        analyses=[{"status": "missing", "event_ref": "e0"}],
    )
    for suffix in ("json", "jsonl"):
        path = tmp_path / f"record.{suffix}"
        write_record(record, path)
        assert read_record(path).to_dict() == record.to_dict()
    import hashlib

    path = tmp_path / "record.json"
    assert sha256_source_bytes(path) == hashlib.sha256(path.read_bytes()).hexdigest()


def test_jsonl_requires_manifest_first_and_closed_envelopes(tmp_path: Path) -> None:
    path = tmp_path / "bad.jsonl"
    path.write_text('{"type":"event","event":{}}\n')
    with pytest.raises(OMIError) as caught:
        read_record(path)
    assert caught.value.code == "jsonl_manifest"
    path.write_text('{"type":"manifest","record":{},"extra":true}\n')
    with pytest.raises(OMIError) as caught:
        read_record(path)
    assert caught.value.code == "jsonl_envelope"
    path.write_text("{}\n\n{}\n")
    with pytest.raises(OMIError) as caught:
        read_jsonl(path)
    assert caught.value.code == "jsonl_blank_line"
    path.write_text('{"a":1}\n')
    with pytest.raises(OMIError) as caught:
        read_jsonl(path, max_line_bytes=3)
    assert caught.value.code == "line_size_limit"


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), 2**53, "\udfff"])
def test_writer_does_not_publish_invalid_json_values(tmp_path: Path, invalid: object) -> None:
    path = tmp_path / "existing.json"
    path.write_text('{"preserve":true}')
    with pytest.raises(OMIError):
        write_json({"x": invalid}, path)
    assert json.loads(path.read_text()) == {"preserve": True}


def test_strict_writer_rejects_non_json_or_cycle(tmp_path: Path) -> None:
    path = tmp_path / "out.json"
    with pytest.raises(OMIError):
        write_json({1: "bad key"}, path)
    with pytest.raises(OMIError):
        write_json({"tuple": (1, 2)}, path)
    cyclic: list[object] = []
    cyclic.append(cyclic)
    with pytest.raises(OMIError) as caught:
        write_json(cyclic, path)
    assert caught.value.code == "depth_limit"


def test_jsonl_writer_and_text_writer_share_atomic_unicode_limits(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    values = [{"type": "start_game"}, {"type": "end_game"}]
    write_jsonl(iter(values), path)
    assert read_jsonl(path) == values
    prior = path.read_bytes()
    with pytest.raises(OMIError):
        write_jsonl([{"valid": True}, {"invalid": float("nan")}], path)
    assert path.read_bytes() == prior
    with pytest.raises(OMIError) as caught:
        write_jsonl([{"huge": "x" * (1024 * 1024)}], path)
    assert caught.value.code == "line_size_limit"
    assert path.read_bytes() == prior
    text_path = tmp_path / "report.md"
    write_text("# Local report\n\n合成数据。\n", text_path)
    assert text_path.read_text() == "# Local report\n\n合成数据。\n"
    with pytest.raises(OMIError) as caught:
        write_text("\ud800", text_path)
    assert caught.value.code == "invalid_unicode"
    assert text_path.read_text() == "# Local report\n\n合成数据。\n"


def test_jsonl_source_digest_matches_same_snapshot_even_when_file_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib

    import omi.io

    path = tmp_path / "source.jsonl"
    original = b'{"type":"start_game"}\n'
    path.write_bytes(original)
    read_bytes = omi.io._read_bytes
    reads = 0

    def changing_read(file: Path, max_bytes: int) -> bytes:
        nonlocal reads
        reads += 1
        raw = read_bytes(file, max_bytes)
        path.write_bytes(b'{"type":"end_game"}\n')
        return raw

    monkeypatch.setattr(omi.io, "_read_bytes", changing_read)
    values, digest = read_jsonl_with_source_digest(path)
    assert values == [{"type": "start_game"}]
    assert digest == hashlib.sha256(original).hexdigest()
    assert reads == 1


def test_public_encoder_preserves_strict_machine_output_and_exact_byte_budget() -> None:
    assert encode_json({"known": "中", "score": 0}, compact=True) == (
        '{"known":"中","score":0}'.encode()
    )
    with pytest.raises(OMIError) as caught:
        encode_json({"not_a_number": float("nan")})
    assert caught.value.code == "invalid_number"
