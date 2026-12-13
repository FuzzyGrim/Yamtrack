# Fork patches

MediaLedger is a fork of Yamtrack. New code lives in new apps (`catalog`, `ledger`, `ownership`, `relations`). These upstream files are edited, and must be merged by hand when upstream changes them. Everything else is untouched upstream code.

| File | Change |
|---|---|
| `src/config/settings.py` | New apps in INSTALLED_APPS. Celery settings replaced by `JOBS_*`. New settings: `ML_STEAM_OWNERSHIP`, `JELLYFIN_URL`, `JELLYFIN_API_KEY`, `ML_JELLYFIN_USER`, `ML_BACKUP_DIR`, `ML_BACKUP_KEEP`. Schedule entries `sync_ledger`, `refresh_relations` (and `mirror_jellyfin`, `backup` when configured). |
| `src/config/urls.py` | `ml/` routes included; Celery health ping removed. |
| `src/config/__init__.py`, `src/config/celery.py`, `src/app/signals.py` | Removed (Celery replaced by `src/config/jobs.py`). |
| `src/config/jobs.py` | New file: in-process worker and scheduler threads. |
| `src/config/gunicorn.py` | `post_fork` starts the job threads; `max_requests` recycling off. |
| `src/app/apps.py`, `src/app/tasks.py`, `src/events/tasks.py`, `src/integrations/tasks.py` | Signal import removed; `shared_task` imported from `config.jobs`. |
| `src/integrations/imports/steam.py` | Records Steam ownership as Entitlements and stops adding never-played games to Planning (flag `ML_STEAM_OWNERSHIP`). |
| `src/templates/base.html` | Brand name; sidebar links to Diary, Library and Your data. |
| `src/api/views/system.py` | Celery health ping removed. |
| `supervisord.conf`, `Procfile`, `docker-compose.yml`, `pyproject.toml` | Celery worker removed; names changed to MediaLedger. |

Upstream merge policy: security fixes at once, features on a schedule. After a merge run the full test suite and compare this table with `git diff upstream/dev --stat`.
