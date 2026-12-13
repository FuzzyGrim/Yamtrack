# Security policy

## Supported versions

MediaLedger is in early development. Only the latest release and the latest commit on `main` receive security fixes.

## Reporting a vulnerability

Please report privately through GitHub: [report a vulnerability](https://github.com/darthdemono/MediaLedger/security/advisories/new) (private vulnerability reporting), or open the repository's **Security** tab. See also [GitHub's guide to coordinated disclosure](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability). Do not open a public issue or pull request for a security problem.

Please include:

- what is affected (page, endpoint, setting) and the impact you see;
- steps to reproduce, or a proof of concept;
- the version or commit you tested, and your setup (Docker, database, reverse proxy);
- a suggested fix, if you have one.

## What to expect

These are targets from a single maintainer, not guarantees:

- acknowledgement within 7 days;
- an initial assessment (confirmed, needs information, or not a vulnerability) within 14 days;
- a fix or mitigation for confirmed issues, prioritised by severity, with a coordinated public disclosure after a fix is available (default 90 days from the report, sooner by agreement).

You will be told the outcome, and credited in the advisory if you wish.

## Scope

In scope: this repository's code and its default Docker configuration. Out of scope: issues that need an already-compromised host or admin account, denial of service by exhausting your own hardware, findings that only apply to third-party services (TMDB, IGDB and similar), and vulnerabilities in the upstream project this fork is based on (please report those upstream as well; tell us and we will track the fix).

## Safe harbour

Good-faith research that follows this policy, avoids privacy violations and data destruction, and stops at proof of concept will not lead to legal action from the maintainer. There is no bug bounty.

## Handling

The maintainer triages reports in the private advisory, reproduces the issue, prepares the fix in a private branch, releases it and publishes the advisory. The same steps apply to supply-chain incidents (compromised dependency or maintainer account): rotate credentials, pin or remove the affected dependency, publish an advisory.
