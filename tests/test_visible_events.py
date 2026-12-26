from pathlib import Path

import pytest

from omi.io import read_record
from omi.migration import migrate_record
from omi.observation import iter_visible_events, observe, project
from omi.replay import replay
from omi.types import Event, NativeRecord, OMIError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SANMA = FIXTURES / "riichi3/nuki-source-settlement.json"


def test_stream_separates_public_events_from_rule_and_own_hand_context() -> None:
    record = read_record(SANMA)
    record.events[3].source = {"secret": "private-source"}
    frames = list(replay(record))
    rows = list(iter_visible_events(record, 1))
    assert len(rows) == len(frames)
    for row, frame in zip(rows, frames, strict=True):
        view = observe(frame, 1).to_dict()
        expected = {"event": view["history"][-1], "revision": view["revision"]}
        if row["event"]["type"] == "start_game":
            expected["context"] = project(frame, 1)
        elif row["event"]["type"] == "start_hand":
            expected["own_hand"] = view["hands"][1]
        assert row == expected
    assert rows[0]["context"]["players"] == 3
    assert rows[1]["own_hand"]["value"][4] == {"state": "known", "value": "5sr"}
    assert "hands" not in rows[1]["event"]
    assert rows[3]["event"]["tile"] == {"state": "known", "value": "N"}
    assert rows[4]["event"]["tile"] == {"state": "hidden"}
    assert "private-source" not in str(rows)
    rows[0]["context"]["public_rules"]["modules"].clear()
    rows[1]["own_hand"]["value"].clear()
    rows[3]["event"]["tile"].clear()
    fresh = list(iter_visible_events(record, 1))
    assert fresh[0]["context"]["public_rules"]["modules"]
    assert len(fresh[1]["own_hand"]["value"]) == 13
    assert fresh[3]["event"]["tile"]["value"] == "N"


@pytest.mark.parametrize("native", [False, True])
def test_stream_prefix_invariant_under_future_outcomes_and_opponent_draws(native: bool) -> None:
    a, b = [read_record(FIXTURES / f"privacy/own-view-{name}.json") for name in ("a", "b")]
    if native:
        a, b = migrate_record(a).record, migrate_record(b).record
    left, right = list(iter_visible_events(a, 0)), list(iter_visible_events(b, 0))
    assert left[:5] == right[:5]
    assert left[5] != right[5]
    assert ("public_rules" in left[0]["context"]) == native
    assert list(iter_visible_events(a, 1))[4] != list(iter_visible_events(b, 1))[4]


def test_stream_spans_hands_beyond_the_snapshot_window() -> None:
    record = read_record(SANMA)
    assert isinstance(record, NativeRecord)
    hand = record.events[1:8] + [Event("", 0, "draw_end", {"deltas": [0, 0, 0]}), record.events[9]]
    events = [record.events[0]]
    for index in range(16):
        for event in hand:
            data = dict(event.data)
            if event.type == "start_hand":
                data["hand_id"] = f"hand-{index}"
            events.append(Event(f"e{len(events)}", len(events), event.type, data))
    events.append(Event(f"e{len(events)}", len(events), "end_game", {}))
    record.events = events
    rows = list(iter_visible_events(record, 0))
    assert len(rows) == len(events) > 128
    assert [row["revision"] for row in rows] == list(range(1, len(rows) + 1))
    assert sum("context" in row for row in rows) == 1
    assert sum("own_hand" in row for row in rows) == 16
    last = observe(list(replay(record))[-1], 0).to_dict()
    assert [row["event"] for row in rows[-128:]] == last["history"]


@pytest.mark.parametrize("player", [3, True, -1])
def test_stream_rejects_invalid_seats_before_exposing_context(player: int) -> None:
    with pytest.raises(OMIError) as error:
        next(iter_visible_events(read_record(SANMA), player))
    assert error.value.code == "invalid_player"


def test_stream_rejects_invalid_tail_before_first_yield() -> None:
    record = read_record(SANMA)
    record.events.append(Event("invalid", len(record.events), "draw", {"actor": 1, "tile": "P"}))
    with pytest.raises(OMIError):
        next(iter_visible_events(record, 0))
