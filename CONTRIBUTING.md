# Contributing to OMI

Start with the [specification](spec/README.md) and
[compatibility matrix](docs/compatibility.md). The most useful first
contribution is often a small synthetic record that two tools interpret
differently.

## Report a discrepancy

Include the wire revision, module ID and revision, SDK or engine version,
operation, expected behavior and observed result. Describe what the
source actually records. Remove player names, identifiers, credentials,
private logs and machine paths. Follow [SECURITY.md](SECURITY.md) for
sensitive issues. Please do not attach real game records or model weights.

For a rule family, read [the profile guide](docs/new-profile.md). For a
substantive change, start a public discussion using the
[proposal template](docs/rfcs/template.md) and [governance process](GOVERNANCE.md).

## Develop locally

Use Python 3.11 or newer, uv and the checked-in lockfile. The separate
JavaScript reader requires a current Node.js LTS release.

```sh
uv sync --locked --all-extras
uv run --locked --all-extras pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src/omi
uv run --locked --all-extras python tools/verify_quickstart.py
uv run --locked --all-extras python tools/verify_native.py
uv build
```

Reproduce a defect with a failing test first. Keep the core offline and
independent of ML and the optional scoring library. Update the specification,
schema and its packaged copy, registries, positive and negative fixtures,
conversion-loss reports and compatibility declarations together. Test the
affected commands. For packaging changes verify the wheel in a fresh
environment outside the checkout, both with and without scoring.

Keep source and computed results separate. Never turn an unrecorded
response into a pass or reveal future information in actor inputs.
Unknown module semantics must block execution. Check both the successful
path and the expected refusal path.

## Contribution rights

Submit only material you have the right to contribute under the applicable
[license](LICENSE). Respect [third-party notices](NOTICE). Use original
examples with documented provenance. Do not copy an engine or redistribute
another project's records to demonstrate compatibility.

Contributors must read the [Developer Certificate of Origin 1.1](https://developercertificate.org/)
and certify their own contributions with `git commit --signoff`. The sign-off
and submitted identity become public. Use your own contributor identity.
Never sign on another person's behalf. A sign-off is separate from a
cryptographic signature.
