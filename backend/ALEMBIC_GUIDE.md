# Database migrations

Run Alembic from `backend/` using the Python 3.11 virtual environment. Alembic reads `DATABASE_URL` from `backend/.env` or the environment. See the [setup guide](../SETUP.md) for database creation.

## First run and upgrades

```bash
python -m scripts.alembic_preflight
python -m alembic upgrade head
python -m scripts.seed_vasp_db
python -m alembic current
```

A fresh database advances through the full migration chain, including the provider registry, cases, analyses, Big Data jobs, watchlist wallets, and case activity. The seed loads the bundled wallet labels. The Docker backend entrypoint runs the same preflight, upgrade, and seed sequence before starting Uvicorn.

## Legacy schemas without migration history

Older Uvicorn runs could create tables through SQLAlchemy before Alembic ran. Use the check mode to see whether preflight recognizes the existing schema. It returns exit status 1 if stamping is needed or the core schema is incomplete.

```bash
python -m scripts.alembic_preflight --check
```

If it identifies a revision to stamp, back up the database, then run preflight without `--check` and apply pending migrations.

```bash
python -m scripts.alembic_preflight
python -m alembic upgrade head
```

Preflight updates the migration record based on the schema it recognizes. Back up the database and inspect any reported missing tables or duplicate-column errors before making repairs. A database already stamped at the sanctions revision can advance even if Uvicorn previously created its Big Data, Watchlist, or case activity tables.

## Review a schema change

Update the SQLAlchemy models in `src/models/__init__.py` and generate a migration.

```bash
python -m alembic revision --autogenerate -m "Describe the change"
python -m alembic upgrade head
```

Review the generated upgrade and downgrade, particularly any unexpected type, constraint, or column changes. Test them on a disposable database with representative data. The revision file belongs in `backend/alembic/versions/`.

| Command | Purpose |
| --- | --- |
| `python -m alembic current` | Show the revision applied to the configured database |
| `python -m alembic heads` | Show the latest revision available in the checkout |
| `python -m alembic history --verbose` | Show the revision chain |
| `python -m alembic upgrade head --sql` | Generate SQL for review |
| `python -m alembic upgrade head` | Apply pending migrations |

If the configured database references an unknown revision, recover the revision file from the checkout that migrated it. Only stamp a known revision after confirming that the actual schema matches it. Downgrades can remove tables and their data. Review the downgrade and confirm that a usable backup exists before running one on a populated database.
