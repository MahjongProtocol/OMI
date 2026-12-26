import re
from pathlib import Path


def test_quickstart_python_example_is_executable(monkeypatch) -> None:
    root = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(root)
    source = (root / "docs/quickstart.md").read_text()
    blocks = re.findall(r"```python\n(.*?)\n```", source, re.DOTALL)
    assert len(blocks) == 1
    exec(compile(blocks[0], "docs/quickstart.md", "exec"), {})


def test_native_training_examples_use_only_the_causal_prefix(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(root)
    source = (root / "docs/native-quickstart.md").read_text().split("## Offline training")[1]
    blocks = re.findall(r"```python\n(.*?)\n```", source, re.DOTALL)
    assert len(blocks) == 2
    namespace = {}
    for block in blocks:
        exec(compile(block, "docs/native-quickstart.md", "exec"), namespace)
    assert namespace["prefix"][-1]["revision"] == namespace["decision"]["revision"]
    assert namespace["label"] == ("5mr", True)
