"""Score a complete synthetic request and preserve typed failure statuses.

Run: uv run --extra scoring python examples/scoring_report.py fixtures/scoring/riichi-ron.json
The optional provider is never installed automatically by the program.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from omi.io import read_json
from omi.scoring import ScoreRequest, score


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    result = score(ScoreRequest.from_dict(read_json(args.input)))
    print(json.dumps(result.to_dict(), ensure_ascii=False, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
