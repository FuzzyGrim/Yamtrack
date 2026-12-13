# Governance

## Model

MediaLedger has one maintainer, who decides. Anyone can propose a change by opening an issue or a pull request. The maintainer accepts, asks for changes, or declines with a reason. There is no committee, so there is nothing to appeal beyond a reasoned reply in the issue.

## Roles

| Role | Who | What they do |
|---|---|---|
| Maintainer and owner | [darthdemono](https://github.com/darthdemono) | Sets direction, reviews and merges pull requests, cuts releases, triages security reports, owns the repository settings, container registry package and documentation site. The only person with write access. |
| Contributor | anyone | Opens issues and pull requests under [CONTRIBUTING.md](https://github.com/darthdemono/MediaLedger/blob/main/CONTRIBUTING.md). |
| Reporter | anyone | Reports bugs through issues and vulnerabilities through [SECURITY.md](https://github.com/darthdemono/MediaLedger/blob/main/SECURITY.md). |

### Members with access to sensitive resources

One person: the maintainer, who holds admin on the repository, the right to publish the `ghcr.io/darthdemono/medialedger` package, the GitHub Pages site and the DNS record for `medialedger.darthdemono.com`. No other account has write, admin or package access, and there are no deploy keys or long-lived publishing tokens: releases are signed and published by GitHub Actions with short-lived workflow credentials.

## Code review

Every change reaches `main` through a pull request. Branch protection requires the checks Ruff, the test suite on Python 3.12 and CodeQL for Python and JavaScript to pass. The maintainer reviews pull requests from others before merging them and checks that:

- the change does what the issue or description says and nothing unrelated;
- tests cover new behaviour (the policy in [CONTRIBUTING.md](https://github.com/darthdemono/MediaLedger/blob/main/CONTRIBUTING.md));
- no secret, personal data or real library export is added, and input from outside is validated;
- upstream Yamtrack files change as little as possible (see [fork patches](fork-patches.md)).

The maintainer's own changes also go through a pull request and the same checks, but there is no second human reviewer, so the two-person review and bus-factor criteria are **not met** and are not claimed.

## Granting access

Nobody is given write or admin access without a record of why. Before anyone gets escalated permissions to a sensitive resource (the repository, the package, the Pages site) they must have a history of accepted contributions and the maintainer must review it first; new collaborators start with the lowest permission GitHub offers. Access is reviewed whenever it is granted and removed when no longer needed.

## Continuity

If the maintainer stops, the code stays public under AGPL-3.0, so anyone can fork it, and the container images, signed releases and documentation remain available. The project cannot guarantee continuity of the original repository, because only one person can administer it. Recruiting a second maintainer is on the [roadmap](roadmap.md).

## Contribution terms

Contributions are accepted under the project licence, AGPL-3.0. There is no contributor licence agreement and no developer certificate of origin sign-off, so the project does not claim a legal mechanism for contributors to assert their authority beyond opening the pull request.
