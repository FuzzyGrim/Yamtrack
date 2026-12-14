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
uv run src/manage.py test app users integrations lists events api catalog ledger ownership relations listens gameplay --parallel
```

CI runs the same checks with coverage, CodeQL and a dependency review on every pull request. **Tests are required for new functionality:** every new feature or behaviour change must add or update tests in the same pull request, and bug fixes add a regression test. Fuzz and property tests for parsers are described in [docs/project/fuzzing.md](docs/project/fuzzing.md).

## Coding standard

Python follows [PEP 8](https://peps.python.org/pep-0008/) as enforced by Ruff with every rule family enabled (the exceptions are listed in `pyproject.toml`), and Ruff formats the code. Pull requests that fail `ruff check` or `ruff format --check` are not merged. Docstrings are in the imperative mood, one line where possible.

## Pull requests

- Branch from `main`. One topic per pull request.
- Write the commit message as one plain sentence saying what changed.
- Do not include secrets, personal data or real library exports in code, tests or screenshots.
- Keep upstream Yamtrack files changed as little as you can; new features go in new modules where possible, because the project merges upstream regularly.
- Pull requests need a passing CI run and a review from the maintainer before merging; what the review checks is in [docs/project/governance.md](docs/project/governance.md).
- No sign-off, DCO or CLA is required. Opening a pull request means you state that you may license your work under AGPL-3.0.

## Conduct

This project follows the [Code of Conduct](CODE_OF_CONDUCT.md).
