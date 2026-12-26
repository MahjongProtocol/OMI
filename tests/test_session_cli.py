"""Check the offline cross-language binding on synthetic public cases."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

import omi
from omi.cli import main

GAME = Path("conformance/riichi-held.json")


def test_compose_and_export_then_apply_an_explicit_objective(tmp_path, capsys):
    profile = tmp_path / "rules.json"
    match = tmp_path / "match.json"
    match.write_text('{"length":"south","triple_ron":"abort"}')
    assert (
        main(
            [
                "rules",
                "compose",
                "--players",
                "4",
                "--no-red",
                "--match",
                str(match),
                "--output",
                str(profile),
            ]
        )
        == 0
    )
    assert omi.RuleProfile.load(profile) == omi.riichi_rules(
        red_fives=False, match=json.loads(match.read_text())
    )
    assert main(["rules", "compose", "--match", str(match), "--output", str(match)]) == 1
    capsys.readouterr()
    assert (
        main(
            [
                "export",
                str(GAME),
                "--format",
                "seat-streams",
                "--objective",
                "1146",
                "--chip-pt",
                "3",
            ]
        )
        == 0
    )
    pack = json.loads(capsys.readouterr().out)
    assert pack["objective"] == omi.Objective.builtin("1146", chip_pt=3).to_dict()
    assert pack["decisions"][0]["discard_origin"]["choice"] == "explicit"
    assert (
        main(
            [
                "settle",
                str(GAME),
                "--objective",
                "2246",
                "--final-scores",
                "23400",
                "26600",
                "25000",
                "25000",
                "--chip-pt",
                "3",
                "--net-chips-x2",
                "-2",
                "2",
                "0",
                "0",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["outcome"]["measures"]["net_chips"] == {
        "state": "known",
        "value": {"scale": 1, "amounts": [-1, 1, 0, 0]},
    }
    assert result["objective"]["rank_pt"] == [45, 5, -15, -35]
    assert main(["export", str(GAME), "--format", "observed-discards", "--objective", "1146"]) == 1


def test_local_agent_protocol_is_line_delimited_and_requires_the_issued_ticket(tmp_path):
    r = omi.read_record(GAME)
    rules = tmp_path / "r.json"
    rules.write_text(json.dumps(r.rules.to_dict()))
    with subprocess.Popen(
        [
            sys.executable,
            "-m",
            "omi",
            "agent",
            "--rules",
            str(rules),
            "--player",
            "0",
            "--objective",
            "2246",
            "--chip-pt",
            "3",
        ],
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as proc:

        def send(**msg):
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
            return json.loads(proc.stdout.readline())

        assert send(op="feed", events=[e.to_dict() for e in r.events[:3]]) == {"ok": True}
        turn = send(op="request", candidates=r.analyses[0]["candidates"]["value"])
        assert turn["input"]["objective"]["chip_pt"] == 3
        assert turn["input"]["observation"]["player"] == 0
        assert send(op="submit", request_id=turn["request_id"], index=0) == {
            "proposal": {"type": "discard", "tile": "7m", "tsumogiri": False}
        }
        assert (
            send(
                op="evidence",
                request_id=turn["request_id"],
                basis="simulation",
                resolution="applied",
            )["analysis"]
            == r.analyses[0]
        )
        assert send(op="feed", events=[r.events[3].to_dict()]) == {"ok": True}
        out, err = proc.communicate(
            json.dumps({"op": "submit", "request_id": turn["request_id"], "index": 0}) + "\n",
            timeout=10,
        )
        assert not out and proc.returncode == 1
        assert json.loads(err)["error"]["code"] == "session.stale"


@pytest.mark.parametrize(
    "raw",
    [
        b'{"op":"feed","op":"other"}\n',
        b'{"op":"submit","index":true}\n',
        b'{"op":"request","key":"private-token"}\n',
        b"{}\n",
        b"\xef\xbb\xbf{}\n",
        b"x" * (1024 * 1024 + 1) + b"\n",
        b'{"op":"feed","events":[null]}\n',
    ],
    ids=["duplicate", "index", "extra", "empty", "bom", "limit", "null"],
)
def test_host_refuses_malformed_protocol_without_echoing_private_content(raw):
    p = subprocess.run(
        [
            sys.executable,
            "-m",
            "omi",
            "agent",
            "--rules",
            "builtin:riichi4-reference",
            "--player",
            "0",
        ],
        input=raw,
        capture_output=True,
    )
    assert p.returncode == 1
    assert not p.stdout and b"private-token" not in p.stderr
    assert "error" in json.loads(p.stderr)


def test_node_can_run_a_policy_against_the_local_jsonl_binding():
    import shutil

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the cross-language demo")
    result = subprocess.run(
        [node, "examples/interop/local_policy.mjs", sys.executable],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "actor": 0,
        "index": 0,
        "label": {"type": "discard", "tile": "7m", "tsumogiri": False},
        "verified": True,
    }
