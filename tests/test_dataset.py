from copy import deepcopy

import pytest

from omi.dataset import build_dataset
from omi.types import Event, OMIError, Record, RuleSet


def synthetic_record() -> Record:
    own = ["1m", "2m", "3m", "4m", "5m", "6m", "7p", "8p", "9p", "1s", "2s", "3s", "E"]
    return Record(
        "synthetic-discard",
        RuleSet.default(),
        [{"seat": i} for i in range(4)],
        [
            Event("e0", 0, "start_game", {}),
            Event(
                "e1",
                1,
                "start_hand",
                {
                    "hand_id": "h0",
                    "round_wind": "E",
                    "hand_number": 1,
                    "honba": 0,
                    "riichi_sticks": 0,
                    "dealer": 0,
                    "scores": [25000] * 4,
                    "hands": [own] + [["?"] * 13 for _ in range(3)],
                    "dora_indicator": "9s",
                },
            ),
            Event("e2", 2, "draw", {"actor": 0, "tile": "E"}),
            Event("e3", 3, "discard", {"actor": 0, "tile": "E", "tsumogiri": True}),
        ],
        {"kind": "synthetic", "rights_status": "project_owned"},
    )


def test_export_captures_only_observed_discard_before_action() -> None:
    record = synthetic_record()
    before = deepcopy(record.to_dict())
    exported = build_dataset([record])
    assert len(exported.samples) == 1
    sample = exported.samples[0]
    assert sample["action"] == {"type": "discard", "tile": "E", "tsumogiri": True}
    own_hand = sample["observation"]["hands"][0]
    assert own_hand["state"] == "known"
    assert len(own_hand["value"]) == 14
    assert sample["target_validity"] == {"observed_discard": True}
    assert "source" not in sample["observation"]
    assert "legal_actions" not in sample
    assert "reward" not in sample
    assert record.to_dict() == before


def test_missing_own_hand_quarantines_instead_of_fabricating_train_input() -> None:
    record = synthetic_record()
    record.events[1].data["hands"][0] = ["?"] * 13
    exported = build_dataset([record])
    assert exported.samples == []
    assert exported.skipped[0]["reason"] == "own_hand_incomplete"


def test_source_and_record_identity_are_excluded_from_actor_input() -> None:
    left = synthetic_record()
    right = synthetic_record()
    right.record_id = "different-archive-id"
    right.source["private_note"] = "future outcome"
    right.events[2].source = {"opponent_hand": ["C"] * 4}
    assert (
        build_dataset([left]).samples[0]["observation"]
        == build_dataset([right]).samples[0]["observation"]
    )


def test_export_resource_limit_fails_explicitly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("omi.dataset.MAX_EXPORT_BYTES", 4097)
    with pytest.raises(OMIError) as error:
        build_dataset([synthetic_record()])
    assert error.value.code == "output_size_limit"


def test_invalid_suffix_quarantines_entire_record_without_partial_samples() -> None:
    record = synthetic_record()
    record.events.append(Event("e4", 4, "draw", {"actor": 3, "tile": "E"}))
    exported = build_dataset([record])
    assert exported.samples == []
    assert len(exported.skipped) == 1


def _two_discards():
    record = synthetic_record()
    record.events[1].data["hands"][1] = "1m 3m 4m 5mr 6m 7m 3p 4p 5p 7s 8s 9s W".split()
    record.events.extend(
        [
            Event("e4", 4, "draw", {"actor": 1, "tile": "7m"}),
            Event("e5", 5, "discard", {"actor": 1, "tile": "7m", "tsumogiri": False}),
        ]
    )
    return record


def test_stream_is_lazy_across_games_and_freezes_each_game_before_publication():
    from omi.dataset import iter_dataset

    record = _two_discards()
    expected = build_dataset([record]).samples
    pulled = []

    def games():
        yield record
        pulled.append(True)
        bad = _two_discards()
        bad.events.append(Event("e6", 6, "draw", {"actor": 0, "tile": "N"}))
        yield bad

    rows = iter_dataset(games())
    first = next(rows)
    assert first == {"type": "sample", "sample": expected[0]}
    first["sample"]["observation"]["history"].clear()
    record.events[-1].data["tsumogiri"] = True
    assert next(rows) == {"type": "sample", "sample": expected[1]}
    assert not pulled
    assert list(rows) == [
        {"type": "skipped", "skipped": {"record_ref": record.record_id, "reason": "turn_conflict"}}
    ]


def test_stream_write_is_bounded_per_shard_and_round_trips(tmp_path, monkeypatch):
    from hashlib import sha256

    from omi.dataset import iter_dataset, write_dataset
    from omi.io import encode_json, read_json, read_jsonl

    record = _two_discards()
    rows = list(iter_dataset([record]))
    bound = max(len(encode_json(row, compact=True)) + 1 for row in rows)
    monkeypatch.setattr("omi.dataset.MAX_EXPORT_BYTES", bound)
    path = tmp_path / "shards"
    manifest = write_dataset(record, path)
    assert read_json(path / "manifest.json") == manifest
    assert manifest["summary"] == {"samples": 2, "skipped": 0}
    assert len(manifest["shards"]) == 2
    for shard, row in zip(manifest["shards"], rows, strict=True):
        file = path / shard["file"]
        assert file.stat().st_size <= bound
        assert sha256(file.read_bytes()).hexdigest() == shard["sha256"]
        assert read_jsonl(file) == [row]
    with pytest.raises(OMIError, match="exist"):
        write_dataset(record, path)
    assert read_json(path / "manifest.json") == manifest


def test_shard_errors_cannot_publish_partial_game(tmp_path, monkeypatch):
    from omi.dataset import iter_dataset, write_dataset
    from omi.io import encode_json

    record = _two_discards()
    first = next(iter_dataset([record]))
    monkeypatch.setattr("omi.dataset.MAX_LINE_BYTES", len(encode_json(first, compact=True)))
    with pytest.raises(OMIError) as error:
        write_dataset(record, tmp_path / "shards")
    assert error.value.code == "line_size_limit"
    assert not list(tmp_path.iterdir())
