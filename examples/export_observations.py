"""Export experimental observed-discard imitation samples from a local archive.

Run: uv run python examples/export_observations.py /path/to/record.omi.json
Inputs precede the recorded discard. No pass labels, legal-action masks, rewards,
next-decision transitions, or RL termination semantics are synthesized.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from omi.dataset import build_dataset
from omi.io import read_record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    result = build_dataset([read_record(args.input)])
    print(json.dumps(result.to_dict(), ensure_ascii=False, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
