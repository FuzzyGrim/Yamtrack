# Contributing

Thanks for helping. MediaLedger is a small project run by one maintainer, so small, focused pull requests are the easiest to review.

## Before you start

- Search existing issues. For anything larger than a bug fix, open an issue first so the direction is agreed.
- Security problems go through [SECURITY.md](SECURITY.md), not public issues.
- By contributing you agree your work is licensed under AGPL-3.0, the licence of this project.

## Set up

```bash
git clone https://github.com/darthdemono/MediaLedger.git && cd MediaLedger
uv sync --locked
```

## Checks that must pass

```bash
uv run ruff check src
uv run ruff format --check src
uv run src/manage.py test app users integrations lists events api --parallel
```

CI runs the same checks, CodeQL and a dependency review on every pull request. Add or update tests for behaviour you change.

## Pull requests

- Branch from `main`. One topic per pull request.
- Write the commit message as one plain sentence saying what changed.
- Do not include secrets, personal data or real library exports in code, tests or screenshots.
- Keep upstream Yamtrack files changed as little as you can; new features go in new modules where possible, because the project merges upstream regularly.
- Pull requests need a passing CI run and a review from the maintainer before merging.

## Conduct

This project follows the [Code of Conduct](CODE_OF_CONDUCT.md).
