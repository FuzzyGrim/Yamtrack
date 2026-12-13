# Changelog

## Unreleased

- Fixed: a rating of `NaN` or `Infinity` typed into a form caused a server error; it is now ignored.
- Added an Atheris fuzz harness for the import parsers (`fuzz/fuzz_ledger.py`).
- The documentation site moved to https://medialedger.darthdemono.com/.

## 0.1.0

First release. It is an early version: expect breaking changes and keep your own backups.

### Added

- Catalog, ledger, ownership and relations, alongside the classic lists, with a backfill from them that can be repeated safely.
- Diary, title page, ownership library and a "Your data" page.
- Half-star ratings and Markdown reviews with spoiler hiding.
- Steam ownership recorded as entitlements, without adding never-played games to Planning.
- Jellyfin mirror as availability, never as ownership.
- TMDB collection and Wikidata series relations.
- JSONL export and import (exact, repeat-safe, all-or-nothing), Markdown export and import.
- Daily backups (`ML_BACKUP_DIR`) and a restore command.
- A nightly comparison of the classic lists with the diary.
- Doxygen code reference and a documentation site on GitHub Pages.
- Signed container image and signed release files with build provenance.

### Changed

- Background jobs run inside the web process: no separate worker and no Celery. Idle memory fell from about 296 MiB to about 146 MiB.
- The home page orders and slices in the database, so a 20,000-item library renders in about 0.3 s.
- Import logs no longer print user identifiers.
- Base images are pinned by digest.
- New name, logo and documentation.
