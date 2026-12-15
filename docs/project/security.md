# Security: requirements, assurance case and policies

This page states what MediaLedger promises about security, why we believe it keeps those promises, and the policies the project follows. Reporting a vulnerability is covered by [SECURITY.md](https://github.com/darthdemono/MediaLedger/blob/main/SECURITY.md).

## Security requirements

What you can expect:

1. **Your data is only visible to you.** Every page and API call needs a logged-in session or your API token, and every query is scoped to the signed-in user. There is no anonymous access to library, listens, notes or exports.
2. **Credentials are not stored in the repository, images or logs.** Provider keys come from environment variables or your own account settings, never from the source tree. Passwords are stored as salted, iterated hashes (Django's PBKDF2-SHA256 default).
3. **Releases are what the maintainer built.** Container images and release files are signed with Sigstore and carry build provenance, and every release carries a software bill of materials.
4. **Untrusted input is data, never code.** Imports, uploaded files, webhook bodies and provider responses are validated and size-limited, and rendered with output escaping.
5. **Backups and exports are private data.** They contain everything above except password hashes; protect them like the database.

What you cannot expect:

- Protection when the host, the database file or an admin account is already compromised.
- Transport encryption by the application itself: MediaLedger speaks HTTP to a reverse proxy. Put HTTPS in front of it when it is reachable from outside your network.
- Defence against a malicious operator, or availability under deliberate overload of your own hardware.
- Isolation between users who share an instance beyond the per-user scoping above; treat extra users as trusted friends.

## Threat model and trust boundaries

| Boundary | Trusted side | Untrusted input | Controls |
|---|---|---|---|
| Browser to the web app | the server | form fields, query strings, cookies | login required for every non-public path, CSRF tokens on forms, template output escaping, framing and content-type sniffing headers |
| Token endpoints (REST API, `/1/submit-listens`, `/1/validate-token`, homepage summary) | the server | JSON bodies, tokens | token check before any work, request size and item-count limits (10 MB and 1000 listens), field sanitising, 400 on malformed input, never a 500 for bad input |
| Webhooks from Jellyfin, Plex and Emby | the server | event bodies | per-user token in the URL, parsed as data, unknown fields ignored |
| Import files (CSV, JSON, JSONL, ZIP) | the server | file contents | size, entry-count and nesting limits, no extraction to disk paths, values treated as text |
| Provider APIs | the server | metadata, images | HTTPS with certificate verification, response parsing that tolerates missing fields |
| The container and its volume | the operator | nothing external | secrets by environment, data in one volume, no Docker socket needed |

Entry points an attacker can reach without an account: the login and sign-up pages (when enabled) and nothing else. The attack surface for a signed-in user is the set of views and endpoints listed in the [architecture](architecture.md).

## Secure design principles

| Principle | How it shows up |
|---|---|
| Economy of mechanism | One Django app, no extra daemons, in-process jobs |
| Fail-safe defaults | Login required unless a view opts out; new library entries are private |
| Complete mediation | Middleware and per-view checks on every request; token endpoints check before parsing |
| Open design | Source, threat model and this page are public |
| Separation of privilege | Admin pages need staff rights; the API token is a separate secret from the password |
| Least privilege | Workflows request `contents: read` unless a job needs more; no long-lived publishing tokens |
| Least common mechanism | Per-user scoping of every row |
| Psychological acceptability | Safe defaults need no configuration |
| Input validation as an allowlist | Parsers accept known fields and types and reject the rest |

## Common errors and how they are countered

| Error | Counter |
|---|---|
| SQL injection | Django ORM; no string-built SQL |
| Cross-site scripting | Template auto-escaping; user text is not marked safe |
| Cross-site request forgery | CSRF middleware; the only exempt views are token-authenticated endpoints and webhooks |
| Broken access control | Per-user query scoping in the views and API |
| Server-side request forgery | The server fetches only provider hosts it is configured for |
| Unsafe archive and file handling | Limits and no extraction paths |
| Leaked secrets | Secret scanning with push protection, `.gitignore`, secrets only from the environment |
| Vulnerable dependencies | Dependabot, dependency review on pull requests, lock file |
| Supply-chain tampering | Pinned workflow actions by commit hash, signed releases, provenance, SBOM |

## Assurance case

The claims in the requirements hold because:

- *Access control* (1): the login middleware rejects unauthenticated requests before any view runs; the few exempt views are token endpoints, and token checks happen first. The listen endpoints have tests for missing and wrong tokens.
- *Credentials* (2): secret scanning and push protection block commits of keys; the application reads keys from the environment; hashing is the framework default and is not overridden.
- *Release integrity* (3): the release workflow builds in GitHub's runners, signs by digest with keyless Sigstore and records the entry in the public transparency log; users verify as shown below.
- *Input handling* (4): every parser has size limits and unit tests with hostile inputs, and the listen and ledger parsers are fuzzed (see [fuzzing](fuzzing.md)); the fuzzers found and fixed crashes during development and run clean on the released code.
- *Backups* (5): documented in the [ledger guide](../ledger.md).

Static analysis (CodeQL for Python and JavaScript, Ruff with security rules) runs on every pull request and weekly; the 24 alerts found at the start of the project were all fixed.

The maintainer reviewed this model against the code for release 0.3.0 on 14-12-2026. It is a self-review, not an independent audit.

## Verifying a release

Image:

```sh
cosign verify ghcr.io/darthdemono/medialedger:0.10.0 \
  --certificate-identity-regexp 'https://github.com/darthdemono/MediaLedger/.github/workflows/docker-image.yml@refs/tags/v.*' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

Release files: download `SHA256SUMS` and its `SHA256SUMS.sigstore.json` bundle, then

```sh
cosign verify-blob --bundle SHA256SUMS.sigstore.json \
  --certificate-identity-regexp 'https://github.com/darthdemono/MediaLedger/.github/workflows/docker-image.yml@refs/tags/v.*' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com SHA256SUMS
sha256sum --check SHA256SUMS
```

Build provenance of the source archive: `gh attestation verify medialedger-<version>-source.tar.gz --repo darthdemono/MediaLedger`. The identity checked is the release workflow of this repository on a version tag, run by GitHub Actions, so a valid signature shows who or what produced the files. The software bill of materials is the `medialedger-<version>.cdx.json` release file.

## Support and end of life

Only the latest release receives security fixes. When a new minor version ships, older ones stop receiving updates at once; upgrade by pulling the new image, and migrations run on start. The upgrade notes are in the [changelog](https://github.com/darthdemono/MediaLedger/blob/main/CHANGELOG.md).

## Policies

**Secrets and credentials.** No secret goes in the repository, an image or a log. Keys live in environment variables or a secrets manager and are injected at run time. Rotate a key when it may have been seen, and always after a contributor or tool that held it is removed. Workflows use short-lived tokens issued by GitHub per run; there are no stored publishing credentials.

**Dependencies.** Direct dependencies are listed in `pyproject.toml` and pinned by `uv.lock`; they are added through the package manager, never copied in. Dependabot proposes updates, the dependency review check flags pull requests that add a known-vulnerable package, and GitHub Actions are pinned to commit hashes. Remediation thresholds for known vulnerabilities found in dependencies: critical and high within 14 days of the fix being available, medium within 60 days, low at the next regular update. No release is cut with an unresolved critical or high finding that is exploitable in MediaLedger; an unexploitable finding is recorded in the pull request that dismisses it.

**Static analysis.** Every change is analysed by CodeQL and Ruff, and the checks must pass to merge. Exploitable findings of medium severity or higher are fixed within 60 days and before the next release; suppressed findings carry a comment saying why they are not exploitable. A pull request that raises a new violation is blocked.

**Access.** New collaborators start at the lowest permission. Escalated access to the repository, the package or the site is only granted after the maintainer has reviewed the person's accepted contributions, and is reviewed when granted and removed when no longer needed (see [governance](governance.md)).
