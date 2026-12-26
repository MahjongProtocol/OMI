"""Synthetic records for the named RiichiLab/RiichiEnv log subset."""

import json
from pathlib import Path

import pytest

import omi
from omi.cli import main

LAB = "riichilab-log-v1"


def sanma():
    return [
        {"type": "start_game", "names": ["A", "B", "C"], "game_uuid": "fake"},
        {
            "type": "start_kyoku",
            "bakaze": "E",
            "kyoku": 1,
            "honba": 0,
            "kyotaku": 0,
            "oya": 0,
            "scores": [35000] * 3,
            "tehais": [["?"] * 13 for _ in range(3)],
            "dora_marker": "F",
        },
        {"type": "tsumo", "actor": 0, "pai": "N"},
        {"type": "kita", "actor": 0, "pai": "N"},
        {"type": "tsumo", "actor": 0, "pai": "1p"},
        {"type": "dahai", "actor": 0, "pai": "1p", "tsumogiri": True},
        {"type": "hora", "actor": 1, "target": 0, "deltas": [-1000, 1000, 0], "ura_markers": []},
        {"type": "end_kyoku"},
        {"type": "end_game"},
    ]


def test_three_player_log_has_own_dialect_and_exact_round_trip():
    log = sanma()
    r = omi.import_mjai(log, dialect=LAB, rules=omi.riichi_rules(players=3)).record
    assert [e.type for e in r.events][3] == "nuki" and r.events[3].data["tile"] == "N"
    assert len(r.participants) == 3 and omi.validate(r).valid
    assert "fake" not in json.dumps(list(omi.iter_visible_events(r, 1)))
    assert omi.export_mjai(r, dialect=LAB).events == log
    with pytest.raises(omi.OMIError):
        omi.export_mjai(r, dialect="mortal-event-v1")


@pytest.mark.parametrize("bad", ["seats", "win", "call", "name", "missing_flag"])
def test_log_rejects_contradictory_or_incomplete_mappings(bad):
    log = sanma()
    if bad == "seats":
        log[1]["scores"].append(0)
    if bad == "win":
        log[6]["tsumo"] = True
    if bad == "call":
        log[3]["pai"] = "W"
    if bad == "name":
        log[0]["names"].append("D")
    if bad == "missing_flag":
        del log[5]["tsumogiri"]
    with pytest.raises(omi.OMIError) as error:
        omi.import_mjai(log, dialect=LAB, rules=omi.riichi_rules(players=3))
    assert error.value.code != "unsupported_dialect"


def test_unknown_committed_source_event_archived_but_never_trainable():
    log = sanma()
    log.insert(-1, {"type": "unmodeled", "unknown": True})
    record = omi.import_mjai(log, dialect=LAB, rules=omi.riichi_rules(players=3)).record
    assert not omi.validate(record).valid
    assert omi.export_mjai(record, dialect=LAB).events == log


def test_native_rules_cli_accepts_named_dialect(tmp_path, capsys):
    src = tmp_path / "src.jsonl"
    src.write_text("".join(json.dumps(x) + "\n" for x in sanma()))
    dest = tmp_path / "game.json"
    assert (
        main(
            [
                "convert",
                str(src),
                "--dialect",
                LAB,
                "--rules",
                "builtin:riichi3-reference",
                "--output",
                str(dest),
            ]
        )
        == 0
    )
    assert omi.validate(omi.read_record(dest)).valid


def test_forced_first_tedashi_is_a_display_fact_and_not_a_physical_label():
    log = [
        json.loads(x) for x in Path("fixtures/mjai/mortal-normal.jsonl").read_text().splitlines()
    ]
    log[3]["tsumogiri"] = False
    exact = omi.import_mjai(log, dialect=LAB, rules=omi.riichi_rules()).record
    assert not omi.validate(exact).valid
    rules = omi.riichi_rules(dealer_first_discard="always_hand")
    record = omi.import_mjai(log, dialect=LAB, rules=rules).record
    assert omi.validate(record).valid
    assert list(omi.iter_visible_events(record, 2))[3]["event"]["tsumogiri"] is False
    row = next(omi.iter_dataset([record]))
    assert row["skipped"]["reason"] == "origin_not_recorded"
    assert omi.export_mjai(record, dialect=LAB).events == log
    log[3]["tsumogiri"] = True
    assert not omi.validate(omi.import_mjai(log, dialect=LAB, rules=rules).record).valid
