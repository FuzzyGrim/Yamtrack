# Changelog

## 0.2.1

- The duplicates page no longer pairs titles that differ only in `!` or `?` marks, such as two seasons of one anime.

## 0.2.0

### Added

- Import a store library (Epic through `legendary list --json`, or any CSV or JSON list with store, title and optional id, kind, date and price). It records ownership only, matches games you already have by title, and never adds to Planning. Safe to repeat.
- Physical copies on the title page: form, shelf, condition, barcode and price.
- A duplicates page that finds works with the same title once case, accents and edition words are ignored, and merges them. Merging moves every entry, rating, ownership row and link onto the chosen work.
- Property tests and a fuzz harness for the new parsers.

### Fixed

- A rating of `NaN` or `Infinity` no longer causes a server error.

## Also in this version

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
