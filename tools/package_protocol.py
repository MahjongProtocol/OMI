"""Build the portable specification bundle from the reviewed interchange files."""

from __future__ import annotations

import argparse
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def bundle() -> bytes:
    files = [
        "LICENSE",
        "NOTICE",
        "GOVERNANCE.md",
        "SECURITY.md",
        "CONTRIBUTING.md",
        "CONFORMANCE.json",
        "ROADMAP.md",
        "docs/compatibility.md",
        "docs/verification.md",
        "docs/migration.md",
        "docs/new-profile.md",
        "docs/riichi-sdk.md",
        "docs/native-quickstart.md",
        "docs/rfcs/template.md",
        "docs/rfcs/riichi-edition.md",
        "fixtures/riichi3/nuki-source-settlement.json",
    ]
    for name in ("spec", "registry", "schemas", "conformance"):
        for item in (ROOT / name).rglob("*"):
            if item.is_file() and item.suffix in (".md", ".json"):
                files.append(item.relative_to(ROOT).as_posix())

    version = json.loads((ROOT / "CONFORMANCE.json").read_text())["suite_version"]
    data = BytesIO()
    with ZipFile(data, "w") as archive:

        def put(name: str, payload: bytes) -> None:
            # Portable names, fixed timestamps and modes make repeated builds comparable.
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)

        put(
            "README.md",
            f"""# OMI · Open Mahjong Interoperability

**{version} · Riichi edition**

[Start with the specification](spec/README.md) and
[check your reader](conformance/README.md) against the synthetic cases.
Schemas, registries and examples work offline. The English specification
defines the behavior. See [compatibility](docs/compatibility.md) for limits.

This archive is for implementers in any language. For executable SDK examples
use the [source tree](https://github.com/MahjongProtocol/OMI/tree/v{version}).
The Python wheel is distributed separately.

[License](LICENSE) · [Notices](NOTICE) · [Contribute](CONTRIBUTING.md)
""".encode(),
        )
        for name in sorted(files):
            path = ROOT / name
            if path.resolve() != path or not path.is_file():
                raise ValueError(f"Expected a regular distribution file: {name}")
            put(name, path.read_bytes())
    return data.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="New .zip output path")
    args = parser.parse_args()
    if args.path.suffix.lower() != ".zip":
        parser.error("Output must end in .zip")
    payload = bundle()
    with args.path.open("xb") as output:
        output.write(payload)


if __name__ == "__main__":
    main()
