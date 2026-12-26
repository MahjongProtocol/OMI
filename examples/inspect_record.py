"""Summarize a synthetic/local OMI archive without including raw source payloads.

Run: uv run python examples/inspect_record.py /path/to/record.omi.json
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from omi.io import read_record
from omi.validation import validate


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    record = read_record(args.input)
    result = {
        "rules": {"id": record.rules.id, "version": record.rules.version},
        "event_count": len(record.events),
        "event_types": dict(sorted(Counter(event.type for event in record.events).items())),
        "validation": validate(record).to_dict(),
        "scope": "Archive shape and implemented transitions do not establish full game legality",
    }
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
