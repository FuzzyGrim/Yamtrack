# Backup and restore

The quick version: set `ML_BACKUP_DIR` and a zip with every user's export (and the SQLite database) is written each day, keeping `ML_BACKUP_KEEP` of them (default 7).

```bash
docker exec medialedger python manage.py backup --dir /medialedger/db/backups
docker exec medialedger python manage.py restore_ledger /medialedger/db/backups/<file>.zip <username>
```

Keep a copy on another disk, and keep your `SECRET` with it: stored provider tokens cannot be read without it.

For schedules, encryption, a second copy and restore tests, see [Your ledger](ledger.md#backups). Each user can also download their own data from **Settings, Export**.
