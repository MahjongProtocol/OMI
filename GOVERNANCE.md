# OMI governance

[Mahjong Protocol](https://github.com/MahjongProtocol) hosts
[Open Mahjong Interoperability](https://github.com/MahjongProtocol/OMI).
[Ruifeng-Zhang](https://github.com/Ruifeng-Zhang) is the founder, initial
maintainer and release owner. OMI is an independent open project.
Its drafts do not carry accreditation or endorsement from a governing body.

## Decisions and responsibilities

The maintainer reviews contributions, maintains the compatibility matrix,
coordinates security reports and publishes tagged releases. Record any
change to the maintainer list or release authority in this file through a
reviewed pull request.

Use an [issue](https://github.com/MahjongProtocol/OMI/issues) and the
[proposal template](docs/rfcs/template.md) for changes to semantics,
profiles, registries, governance, licensing or support claims. Include
real use cases, synthetic counterexamples, compatibility and migration,
privacy, rights, alternatives and a verification plan. A proposed rule
profile should name its edition, sources and differences from related rules.

The maintainer records a public decision, evidence, material objections,
review participants and rationale. Seek independent review of disputed
requirements and changes affecting the maintainer's own implementation.
Silence is not approval. Keep proposals in draft until review and a public
discussion link are available. Preserve rejected and superseded decisions
with links to their successors. Private security issues follow
[SECURITY.md](SECURITY.md) before public discussion.

## Releases and corrections

Each release identifies the protocol, SDK, profile and registry revisions
it implements. A release tag names a fixed tree. Never move a published
tag or silently change a released contract. Publish an erratum that names
the affected revision, failure, compatibility impact and corrective action.
Editorial fixes can clarify existing behavior. Changed semantics require
a new revision, migration guidance and updated tests.

The Riichi edition is experimental and open to implementation feedback. Its
[conformance declaration](CONFORMANCE.json) describes the reference toolkit.
A matching field name, a test pass or an internal demo cannot establish
compatibility with an entire rulebook or platform.

## Promotion to 1.0

The following evidence must be available for the specific scope proposed
for stabilization.

- Frozen modules, schemas, operations, errors, extension handling, migration
  policy and reproducible interoperability cases.
- At least two implementations, including one maintained by an independent
  external team. Disclose shared code and dependencies. Another binding
  over the same engine is insufficient.
- Public review and dispositions of material objections, external checking
  of knowledge states, privacy boundaries and refusal behavior.
- Maintained external integrations with permission to report results.
  Downloads and repository popularity do not establish adoption.
- Named maintainers and release authority, a functioning private security
  route and a publicly reviewed standards intellectual-property policy.

## Rights and attribution

See [LICENSE](LICENSE), [NOTICE](NOTICE) and [contribution requirements](CONTRIBUTING.md).
A project license and contributor sign-off do not by themselves settle
standards-essential patent policy. Before stabilization, define disclosure,
licensing commitments, exclusions and how unresolved claims affect adoption.
No exclusive namespace, registered mark or certification program is claimed.
