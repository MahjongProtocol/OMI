# Security

OMI is an offline protocol and reference toolkit. There is no supported hosted
service, authentication system, or remote execution interface. This policy defines
the required security boundaries; it is not a security certification or proof
that every implementation path has been verified.

## Reporting and support

Use the [private reporting form](https://github.com/MahjongProtocol/OMI/security/advisories/new)
for vulnerabilities. If the form is unavailable, request a private channel
from a maintainer without publishing sensitive details. Do not put private
game logs, identifiers, credentials or exploit details in public issues.

Reports should identify the affected checkout or package and format versions,
operation, expected boundary, observed result, and a minimal synthetic test when
safe. Maintainers should confirm scope, assess impact, preserve a regression test,
and coordinate a fix and redacted disclosure through the established channel.
No acknowledgement, fix, disclosure deadline, or service-level agreement is
promised. There is no released-version security-support schedule; compatibility
claims and any future supported-version policy must be explicit.

## Local threat model

Treat records, source logs, rules, extension payloads, and supplied metadata as
untrusted input, including files obtained from otherwise trusted players or tools.
Threats include malformed or ambiguous JSON, resource exhaustion, unsupported
semantics presented as valid, privacy leakage, and output that overstates checked
conformance. Local callers choose input and output paths; the toolkit is not a
filesystem sandbox or an isolation boundary for hostile processes.

Required parser and execution boundaries are:

- Reject invalid UTF-8, byte order marks, duplicate keys, NaN/Infinity, lone
  surrogates, and integers outside the documented safe range. The reference
  defaults are 16 MiB per file, 1 MiB per JSONL line and depth 64. Keep their
  values and failures documented and tested.
- Use bundled local schemas. Never resolve data-provided remote schemas, fetch
  attachments or URLs, execute embedded rules, or load arbitrary plugins from a
  record. Network access, telemetry, and automatic uploads are outside the local
  contract.
- Unknown events or extensions may be preserved as archive data. Opaque events
  and every unsupported extension must stop record execution, even when input
  declares `scope="annotation"` or `critical=false`. The current release has no
  executable extension registry. Preservation must not imply that behavior is
  understood or verified; only future extensions with explicitly reviewed and
  supported semantics may execute.
- Execute only exact supported rule settings and declared scoring contexts.
  Return unsupported or insufficient-information results rather than inventing
  legal actions, hidden tiles, omitted responses, or exact scores.
- Report the layers actually checked. Schema acceptance cannot stand in for
  replay, complete game legality, provenance, or data-rights verification.

Byte limits do not bound every CPU, memory, or recursion risk. Deployments that
process hostile files need their own isolation, resource budgets, filesystem
permissions, and dependency review. Such deployments are not provided or supported
by the local toolkit. New input paths must preserve these boundaries and include
focused negative tests; documented limits alone are not evidence of enforcement.

## Privacy and actor observations

An archive can contain player identity, source payloads, hidden hands, future
events, and derived analyses. Import or conversion is not anonymization. Raw
records, reports, exceptions, and diagnostics must not be published without
reviewed rights and an assessment of disclosure risks.

Actor input must be built from an explicit allowlist of the player's own and
public information. Exclude source payloads, names, record IDs, global event IDs
or sequence numbers, analyses, opponents' concealed hands, wall contents,
unexposed ura indicators, unknown extensions, and future labels. Use per-visible-
stream revisions. Hidden-state changes with identical public and own history
must leave actor input identical; concealed-kan projection must not leak its red
tile composition. Test these invariants with synthetic records.

Keep missing, hidden, not applicable, and known zero distinct. Do not fill absent
private information from later events or transfer archive-only fields through an
unknown extension. Player-view output is a scoped projection, not a claim that
all resulting data is anonymous or safe for publication.

## Future remote or authentication work

Remote APIs, account systems, MCP services, multi-user hosting, and authentication
are outside the current implementation scope. Before introducing any of them,
require an RFC with a service threat model, caller authentication, authorization
and data isolation, credential handling, transport protections, abuse and resource
limits, retention and deletion rules, and a functioning private security channel.
Archive and observation validation must not be treated as authentication or
authorization. No service security or production-readiness claim follows from a
successful local build or test suite.
