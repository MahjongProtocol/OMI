# Dependency, identity and fixture provenance

Exact runtime/development resolution is in `uv.lock`.
OMI code, specifications, schemas and original synthetic fixtures use
Apache-2.0. External artifacts retain their original terms.
This inventory is not trademark, patent or dataset-rights clearance.

| Component | Use | License / source |
| --- | --- | --- |
| jsonschema 4.26.0 | Core offline Draft 2020-12 validation | MIT; [official project](https://github.com/python-jsonschema/jsonschema) |
| mahjong 2.0.0 | Optional complete-context scoring provider | MIT; [pinned upstream](https://github.com/MahjongRepository/mahjong/tree/27ee0f926132d0659e83a26540ce996b09fe4257); wheel/API audit in scoring research |
| RiichiEnv 0.4.12 | Optional local integration examples only, outside the SDK dependency graph | [Upstream release and licenses](https://github.com/smly/RiichiEnv/tree/v0.4.12) |
| pytest | Development behavior and negative tests | MIT; [pytest](https://github.com/pytest-dev/pytest) |
| Hypothesis | Development property tests | MPL-2.0; [Hypothesis](https://github.com/HypothesisWorks/hypothesis) |
| Ruff, Mypy | Development formatting/lint/types | MIT; [Ruff](https://github.com/astral-sh/ruff), [Mypy](https://github.com/python/mypy) |
| Hatchling | Build backend | MIT; [Hatch](https://github.com/pypa/hatch) |
| uv | Environment/build orchestration, outside wheel runtime | MIT/Apache-2.0; [official source](https://github.com/astral-sh/uv) |

Transitive dependencies remain separately licensed. Build/runtime metadata retains
upstream rights; no engine source is copied into OMI. Mortal's AGPL source and
original mjai/Mjx implementations are research references, not bundled engines.
Protocol compatibility does not grant rights to platform logs or model weights.

All fixtures under `fixtures/` and inline tests are new synthetic constructions.
They contain no real player records and are scoped transition/calculation examples,
not complete legality or platform-generated conformance certificates. Fixture README
files explain their purpose and expected boundaries. Private input is never uploaded.

Install the reference wheel in an isolated environment. The package imports
as `omi`, a name also used by an unrelated PyPI project. The distribution
is `open-mahjong-interoperability`. See the
[release files](https://github.com/MahjongProtocol/OMI/releases).
