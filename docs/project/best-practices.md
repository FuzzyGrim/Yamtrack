# Project best practices, metrics and tests

This page lists the practices MediaLedger follows as a public open source repository, where each one lives, and what is still open. It is based on the [OSTIF Security Best Practices Guide](https://github.com/ostif-org/best-practices-guide) (CC0 1.0), GitHub's community standards, and the [OpenSSF Scorecard](https://github.com/ossf/scorecard) checks. Status words: **Done**, **Partly**, **Open** (not done yet, with the plan), **N/A**.

## 1. GitHub community standards

| Item | Status | Where |
|---|---|---|
| README with purpose, status, install, licence | Done | [README.md](https://github.com/darthdemono/MediaLedger/blob/main/README.md) |
| Licence | Done | [LICENSE](https://github.com/darthdemono/MediaLedger/blob/main/LICENSE) (AGPL-3.0), [NOTICE](https://github.com/darthdemono/MediaLedger/blob/main/NOTICE) credits Yamtrack |
| Code of conduct | Done | [CODE_OF_CONDUCT.md](https://github.com/darthdemono/MediaLedger/blob/main/CODE_OF_CONDUCT.md) (Contributor Covenant 2.1) |
| Contributing guide | Done | [CONTRIBUTING.md](https://github.com/darthdemono/MediaLedger/blob/main/CONTRIBUTING.md) |
| Security policy | Done | [SECURITY.md](https://github.com/darthdemono/MediaLedger/blob/main/SECURITY.md) |
| Issue and pull request templates | Done | `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md` |
| Code owners | Done | `.github/CODEOWNERS` |
| Description and topics | Done | repository settings |

## 2. OSTIF guide, self-check

| OSTIF chapter and item | Status | How |
|---|---|---|
| 2 Private reporting pipeline | Done | GitHub private vulnerability reporting, handler is the maintainer, SECURITY.md published, link in the issue chooser |
| 2 security.txt on a website | N/A | no project website yet |
| 3 Internal response policy | Done | "What to expect" and "Handling" in SECURITY.md (acknowledge, triage, fix, advisory); supply-chain incidents covered |
| 4 Tests in CI | Done | `app-tests.yml` runs the full Django test suite on every pull request and push to `main` |
| 4 Fuzzing and property-based tests | Done | every kind used is labelled in [fuzzing.md](fuzzing.md): Hypothesis generation-based tests, Atheris coverage-guided harnesses for the ledger and listen parsers, and a metamorphic de-duplication test |
| 4 Code review before merge | Done | branch protection on `main` requires a pull request and passing checks |
| 4 Dependency checks and static analysis in CI | Done | Dependabot, dependency review, CodeQL (Python, JavaScript), Ruff |
| 4 Secrets handling | Partly | no secrets in the repo, GitHub secret scanning and push protection on; provider keys will be encrypted at rest before any are stored (planned before the first credential feature) |
| 4 Reproducible builds | Open | not yet: base image digests and a locked `uv.lock` are in place, reproducibility check is planned for the first tagged release |
| 4 OpenSSF Scorecard | Done | `scorecard.yml` runs weekly and on pushes; badge in the README |
| 4 OWASP ASVS review | Open | self-review planned before the first tagged release |
| 5 Subscribe to advisories | Partly | GitHub Dependabot alerts on; maintainer to follow the Django security announcements |
| 5 Automated updates | Done | `dependabot.yml` covers GitHub Actions (pinned by commit SHA), uv, Docker and Compose |
| 5 SAST | Done | CodeQL; OSS-Fuzz is N/A at this size |
| 6 Third-party list and SBOM | Done | `uv.lock` plus a CycloneDX SBOM artifact from `sbom.yml` on each release tag |
| 6 Documentation of practices and access | Done | this page; one maintainer (`@darthdemono`) holds admin access |
| 7 Milestones | Done | see section 5 |

## 3. OpenSSF Scorecard checks

| Check | How it is met |
|---|---|
| Pinned-Dependencies | every GitHub Action is pinned to a commit SHA; Dependabot bumps them |
| Token-Permissions | workflows declare read-only permissions at the top and raise them per job only where needed |
| Dangerous-Workflow | no `pull_request_target`, no untrusted input in shell steps |
| Branch-Protection | `main` protected: pull request, status checks, no force push, no deletion, linear history |
| Code-Review | pull requests with review from the code owner |
| Dependency-Update-Tool | Dependabot |
| SAST | CodeQL on every push to `main`, pull request and weekly |
| Vulnerabilities | Dependabot alerts and security updates |
| Security-Policy | SECURITY.md |
| License | AGPL-3.0 |
| Maintained | active commits |
| Fuzzing | Atheris harnesses in `fuzz/`, documented in fuzzing.md |
| CII-Best-Practices | Open: needs the maintainer to register the project at bestpractices.dev and answer the questionnaire |
| Signed-Releases, Packaging | Open: no releases yet; signing and provenance are added with the first tag |
| Binary-Artifacts | no committed binaries other than vendored front-end assets inherited from Yamtrack |

## 4. Metrics

| Metric | Source | Target |
|---|---|---|
| Test suite passing on `main` | App Tests workflow | 100% |
| Test coverage | coverage summary in each App Tests run (artifact `coverage-xml`) | tracked now, gate once a baseline is set |
| Lint and format clean | Lint workflow | 0 findings |
| CodeQL alerts | code scanning | 0 high or critical open |
| Scorecard score | Scorecard workflow | at least 6 initially, 8 by first release |
| Open Dependabot alerts | Security tab | 0 high or critical |
| Update backlog | open Dependabot pull requests older than 30 days | at most 10 |
| First response to issues and security reports | issue timeline | 7 days |
| Page render time at 20,000 items | benchmark in the performance notes | home at most 500 ms, lists at most 300 ms |
| Idle memory of the container | `docker stats` after warm-up | at most 200 MiB (146 MiB measured 13-12-2026) |

### Baseline on 13-12-2026

- The repository started with 100 open Dependabot alerts inherited from upstream. Most came from a stale `requirements.txt` that nothing used (removed) and from locked packages; the lock was refreshed inside its pinned ranges and the Pillow and Django REST framework pins were raised. `pip-audit` on the locked set reports no known vulnerabilities, and the dependency-review check passes. GitHub's alert count updates after its next scan.
- First OpenSSF Scorecard result: 5.3 of 10 on a brand-new repository (Maintained and Code-Review start at 0). It is re-scored weekly; see the badge in the README.
- CodeQL: 0 open alerts. Lint, tests, CodeQL, dependency review and the Docker smoke test pass on `main`. Branch protection is on.
- Idle memory of the container fell from about 296 MiB to about 146 MiB after Celery and its worker processes were replaced by in-process job threads (see ADR-26).

## 5. Security milestones

Revisit and tighten the practices above at each of these points:

1. **First feature that stores provider credentials**: encryption at rest, token scopes, threat-model review.
2. **Listening-history submission endpoint** (new network-facing write path): authentication, rate limits, fuzz tests, review.
3. **Friends and shared lists**: per-user authorization tests on every query.
4. **First tagged release**: ASVS self-review, signed images and provenance, reproducibility check, Best Practices badge, SBOM attached.
5. **Any new third-party provider**: terms read, attribution in the UI, deletion policy, dependency added to the SBOM.

## 6. Tests

- Unit and integration tests: `src/*/tests`, run with `uv run src/manage.py test app users integrations lists events api --parallel`.
- Container smoke test: `docker-image.yml` builds the image, starts it with Redis, waits for the health check, then checks the health endpoint, the login page and static files.
- Static analysis: Ruff (lint and format), CodeQL.
- Planned: property-based tests for importers and de-duplication; a Markdown export and import round-trip test; a performance benchmark in CI with a synthetic 20,000-item library.
