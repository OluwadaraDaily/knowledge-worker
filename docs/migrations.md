# Database migrations

The schema is managed with [Alembic](https://alembic.sqlalchemy.org/). Migrations live in [`backend/alembic/versions`](../backend/alembic/versions), and the SQLAlchemy models in [`backend/app/db/models`](../backend/app/db/models) must match them.

## Applying migrations

```bash
make migrate        # dev database (DATABASE_URL)
make migrate-test   # test database (TEST_DATABASE_URL)
```

Run both after pulling changes that add a migration. Both read their URL from `.env`.

Some database tests need the test database. When it's unreachable or has never been migrated, they're skipped locally, and in CI (`CI` set) they fail. Watch for `skipped` in the `make test` output.

A test database that is only a few migrations behind isn't detected, and tests may still pass against the old schema. Run `make migrate-test` after every pull that adds a migration.

## Writing a migration

1. Change the model in `backend/app/db/models/`.
2. Create the migration file:

   ```bash
   uv run --directory backend alembic revision -m "add sync run counter"
   ```

3. Rename it to the next number, as in `0022_add_sync_run_counter.py`, and set `revision` to the file name without `.py`. Set `down_revision` to the previous file's `revision`.
4. Write `upgrade()` and `downgrade()` by hand. You can start from Alembic's autogenerate, since `target_metadata` is set, but review its output.
5. Run `make migrate` and `make migrate-test`, then `make test`.

### Conventions

- **Name constraints explicitly.** Use the existing patterns: `ck_<table>_<rule>`, `uq_<table>_<columns>`, `ix_<table>_<column>`.
- **Give new non-null columns a `server_default`,** so existing rows stay valid. Example: [`0020_count_unsupported_files.py`](../backend/alembic/versions/0020_count_unsupported_files.py).
- **Make data migrations safe to run again.** Explain them in the docstring. Example: [`0021_resync_for_owned_shared_docs.py`](../backend/alembic/versions/0021_resync_for_owned_shared_docs.py), which clears the sync bookmark to force one full sync.
- **Write a downgrade, or say why there isn't one.** If there's nothing to undo, leave a one-line comment saying why.
- **Keep user text out of migrations.** Never log or copy Doc titles or contents.

## Resetting a local database

```bash
docker compose down -v   # deletes the Docker volumes and all local data
make db-up
make migrate
make seed-processing-plan
```

You'll need to reconnect Google and sync again afterwards.
