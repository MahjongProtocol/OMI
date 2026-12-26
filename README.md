<p align="center"><img alt="OMI" src="assets/omi.svg" width="96" height="96"></p>

# OMI · Open Mahjong Interoperability

[简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [Specification](spec/README.md) · [Test cases](conformance/README.md) · [Roadmap](ROADMAP.md)

**One record, many rules.** OMI is an open protocol for exchanging Mahjong
games between clients, replay tools, scorers and AI systems. It records which
rules applied, what happened and what each seat could see at the time.

**OMI 0.3 Beta 1 · Riichi edition** · Archive wire `0.2.0-draft.1` · Python SDK `0.3.0b1` · [Apache-2.0](LICENSE)

## Riichi Mahjong

Build a profile for three or four seats. Choose red or plain fives, hand
value policies, claim windows and public match settings. Keep these rules
separate from the objective a policy optimizes. A model can evaluate the
same position for different placement awards and chip values.

[Riichi SDK guide](docs/riichi-sdk.md) · [Local agent protocol](spec/v0.2/agent.md) · [Objectives and transfers](spec/v0.2/objectives.md)

## Why the distinction matters

You hold a seven of characters, draw another and discard one. A tile-only
log says **7m** either way. The two actions send different signals to the
other players. An OMI record can preserve both possibilities.

| Pre-discard view | Recorded discard | What happened |
| --- | --- | --- |
| [Same view](conformance/riichi-before-discard.json) | [7m, tsumogiri true](conformance/riichi-draw.json) | Discarded the draw |
| [Same view](conformance/riichi-before-discard.json) | [7m, tsumogiri false](conformance/riichi-held.json) | Discarded the previously held copy |

Both examples include synthetic physical tile IDs for auditing. The
actor receives neither the IDs nor the future action. This separation also
applies to concealed hands, private responses, model estimates and final scores.

## Choose an integration

| Goal | Start here |
| --- | --- |
| Write a reader in any language | [Archive contract](spec/v0.2/core.md) · [JSON Schema](schemas/0.2.0-draft.1/record.schema.json) · [Conformance cases](conformance/cases.json) |
| Import mjai or build a replay viewer | [Quickstart](docs/native-quickstart.md) · [Rule profiles](spec/v0.2/rules.md) |
| Build a dataset or connect a model | [Player views](spec/v0.2/observation.md) · [Decisions and outcomes](spec/v0.2/learning.md) |
| Compare scoring engines | [Scoring evidence](spec/v0.2/scoring.md) · [Awards and units](registry/catalogs/README.md) |
| Add a Mahjong variant | [Profile guide](docs/new-profile.md) · [Contributing](CONTRIBUTING.md) |

The archive can preserve an unfamiliar game's events. The SDK only
**executes** supported rule modules. This draft includes bounded replay
and player views for three- and four-player riichi, three named log
adapters, optional four-player scoring and an offline agent interface. It does not provide a complete
referee, legal-action generator, live server or trained model.
See [exact coverage](docs/compatibility.md).

## Try it locally

Use Python 3.11+ and [uv](https://docs.astral.sh/uv/). No API key or game
account is needed. The package runs offline after installation.

```sh
git clone https://github.com/MahjongProtocol/OMI.git
cd OMI
uv sync --locked --all-extras
uv run omi validate conformance/riichi-held.json --copies --shapes --learning
uv run omi validate conformance/double-chankan.json --copies --shapes --learning
uv run omi validate conformance/flower-replacement.json --archive-only
uv run omi observe conformance/riichi-held.json --player 0 --event-index 2
```

```python
from pathlib import Path
from omi import iter_decisions, read_record

game = read_record(Path("conformance/riichi-held.json"))
decision = next(iter_decisions(game))
view = decision["observation"]
label = decision["action"]
assert view["last_draw"]["value"]["tile"]["value"] == "7m"
assert label == {"type": "discard", "tile": "7m", "tsumogiri": False}
```

A separate JavaScript example uses only Node.js built-ins.

```sh
node examples/interop/read_native.mjs conformance/riichi-held.json
uv run node examples/interop/local_policy.mjs python
```

The first command checks archive exchange with Node.js alone. The second
connects a JavaScript policy to the Python SDK through local JSONL.
For offline self-play and [paired rollouts](examples/paired_rollout.py),
see the [simulator examples](docs/riichi-sdk.md#run-a-separate-simulator).

The distribution name is `open-mahjong-interoperability`. The unrelated
PyPI package named `omi` is not this SDK. For an offline specification
bundle and the reference wheel, see [Releases](https://github.com/MahjongProtocol/OMI/releases).

## Help test the protocol

Try one [interchange case](conformance/README.md) in your tool. Open an
[issue](https://github.com/MahjongProtocol/OMI/issues) with the wire version,
operation and a minimal **synthetic** example. Please keep player logs,
identity data and model files private. For sensitive findings, follow
[Security](SECURITY.md).

Founded by [Ruifeng-Zhang](https://github.com/Ruifeng-Zhang) and maintained
under [Mahjong Protocol](https://github.com/MahjongProtocol).
See [Governance](GOVERNANCE.md), [verification](docs/verification.md) and
[third-party notices](NOTICE). OMI is an experimental community project.
