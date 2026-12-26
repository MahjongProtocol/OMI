import json
from importlib.resources import files
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def test_packaged_schema_and_rules_match_versioned_public_contract() -> None:
    bundled = files("omi.resources")
    schema_root = ROOT / "schemas" / "0.1.0-draft.1"
    schemas = list(schema_root.glob("*.json"))
    assert schemas, "The public versioned schema must be present"
    for path in schemas:
        packaged = bundled.joinpath(path.name)
        assert json.loads(path.read_text()) == json.loads(packaged.read_text())
        Draft202012Validator.check_schema(json.loads(path.read_text()))
    rule = ROOT / "registry" / "rules" / "riichi4-standard.json"
    assert json.loads(rule.read_text()) == json.loads(
        bundled.joinpath("rules", rule.name).read_text()
    )
