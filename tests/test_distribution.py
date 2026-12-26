"""Checks that the public bundles are usable without the author's checkout."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from zipfile import ZipFile

import omi

ROOT = Path(__file__).resolve().parents[1]


def test_version_metadata_and_public_examples(monkeypatch):
    monkeypatch.chdir(ROOT)
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    declaration = json.loads((ROOT / "CONFORMANCE.json").read_text())
    assert project["version"] == omi.__version__ == declaration["implementation"]["version"]
    assert project["name"] == declaration["implementation"]["distribution"]
    assert declaration["format_version"] == omi.CURRENT_FORMAT_VERSION
    citation = (ROOT / "CITATION.cff").read_text()
    assert f'version: "{omi.CURRENT_FORMAT_VERSION}"' in citation
    assert f'version: "{declaration["suite_version"]}"' in citation
    for doc in ("README.md", "README.zh-CN.md", "README.ja.md"):
        text = (ROOT / doc).read_text()
        assert omi.__version__ in text and omi.CURRENT_FORMAT_VERSION in text
        for source in re.findall(r"```python\n(.*?)\n```", text, re.S):
            exec(compile(source, doc, "exec"), {})


def test_specification_bundle_is_reproducible_and_has_no_implicit_local_files(tmp_path):
    outputs = []
    for n in range(2):
        target = tmp_path / f"copy-{n}.zip"
        subprocess.run(
            [sys.executable, ROOT / "tools/package_protocol.py", target],
            check=True,
            cwd=tmp_path,
            capture_output=True,
        )
        outputs.append(target.read_bytes())
    assert outputs[0] == outputs[1]
    with ZipFile(target) as bundle:
        assert bundle.testzip() is None
        names = set(bundle.namelist())
        assert len(names) == len(bundle.namelist())
        for required in [
            "README.md",
            "LICENSE",
            "NOTICE",
            "spec/v0.2/core.md",
            "conformance/cases.json",
            "registry/catalogs/labels.json",
            "fixtures/riichi3/nuki-source-settlement.json",
            f"schemas/{omi.CURRENT_FORMAT_VERSION}/prediction.schema.json",
        ]:
            assert required in names
        for name in names:
            assert not name.startswith(("/", ".", "outputs/", "src/", "tools/", "tests/"))
            assert ".." not in Path(name).parts
            assert name in {"LICENSE", "NOTICE"} or name.endswith((".json", ".md"))
            assert bundle.read(name) == (ROOT / name).read_bytes() or name == "README.md"
        import posixpath

        for name in names:
            if not name.endswith(".md"):
                continue
            for link in re.findall(r"\]\(([^)]+)\)", bundle.read(name).decode()):
                if "://" in link or link.startswith("#"):
                    continue
                dest = posixpath.normpath(
                    posixpath.join(posixpath.dirname(name), link.split("#")[0])
                )
                assert dest in names or any(n.startswith(dest + "/") for n in names), (name, dest)


def test_all_public_internal_document_links_resolve():
    paths = [*ROOT.glob("*.md")]
    for folder in ["docs", "spec", "conformance", "fixtures", "registry"]:
        paths.extend((ROOT / folder).rglob("*.md"))
    for path in paths:
        for link in re.findall(r"\]\(([^)]+)\)", path.read_text()):
            if "://" in link or link.startswith("#"):
                continue
            dest = (path.parent / link.split("#")[0]).resolve()
            assert dest.is_relative_to(ROOT) and dest.exists(), (path, link)


def test_riichi_binding_schema_and_bundled_presets():
    from importlib.resources import files

    from jsonschema import Draft202012Validator

    root = ROOT / "schemas" / omi.CURRENT_FORMAT_VERSION

    def check(schema, value):
        Draft202012Validator(json.loads((root / schema).read_text())).validate(value)

    data = (ROOT / "registry" / "objectives.json").read_text()
    assert files("omi.resources").joinpath("objectives.json").read_text() == data
    objective = json.loads((root / "objective.schema.json").read_text())
    embedded = {k: v for k, v in objective.items() if not k.startswith("$")}
    for schema in ("branches", "forecast", "prediction-v2"):
        assert (
            json.loads((root / f"{schema}.schema.json").read_text())["properties"]["objective"]
            == embedded
        )
    for key, obj in json.loads(data).items():
        assert omi.Objective.builtin(key).to_dict() == obj
        check("objective.schema.json", obj)
    for path in ("north-claim", "double-chankan"):
        r = omi.read_record(ROOT / "conformance" / (path + ".json"))
        check("record-parameters-v2.schema.json", r.rules.modules["record"]["parameters"])
        if "match" in r.rules.modules:
            check("match-context.schema.json", r.rules.modules["match"]["parameters"])


def test_sdk_walkthrough_is_executable_and_uses_only_the_current_actor_input(monkeypatch):
    monkeypatch.chdir(ROOT)
    doc = (ROOT / "docs/riichi-sdk.md").read_text()
    blocks = re.findall(r"```python\n(.*?)\n```", doc, re.S)
    assert len(blocks) >= 3
    scope = {}
    for source in blocks:
        exec(compile(source, "docs/riichi-sdk.md", "exec"), scope)
