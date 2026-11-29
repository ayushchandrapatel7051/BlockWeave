# Alembic Database Migration Guide

Quick reference for managing database migrations in this project.

## 📋 Quick Commands

| Command | Description |
|---------|-------------|
| `alembic upgrade head` | Apply all pending migrations |
| `alembic current` | Show current migration version |
| `alembic history` | Show all migration history |
| `alembic revision --autogenerate -m "message"` | Create new migration |
| `alembic downgrade -1` | Rollback last migration |
| `alembic stamp head` | Mark database as up-to-date without running migrations |

## 🚀 Initial Setup

### First Time Database Setup

```bash
# Activate virtual environment
source venv/bin/activate  # Linux/Mac
# OR
venv\Scripts\activate     # Windows

# Run all migrations
alembic upgrade head
```

This will create all tables: `users`, `cases`, `analyses`, `vasp_clusters`, `sanctioned_addresses`, `bigdata_jobs` (latest head: `f6a7b8c9d0e1`).

## 🔄 Workflow: Making Model Changes

### Step 1: Modify Models

Edit `src/models/__init__.py`:

```python
class User(Base):
    __tablename__ = "users"
    
    # ... existing fields ...
    
    # NEW FIELD
    phone_number = Column(String(20), nullable=True)
    department = Column(String(100), nullable=True)
```

### Step 2: Generate Migration

```bash
alembic revision --autogenerate -m "Add phone and department to users"
```

This creates a new file in `alembic/versions/` like:
- `abc123def456_add_phone_and_department_to_users.py`

### Step 3: Review Migration

Open the generated file and verify it looks correct:

```python
def upgrade() -> None:
    op.add_column('users', sa.Column('phone_number', sa.String(20), nullable=True))
    op.add_column('users', sa.Column('department', sa.String(100), nullable=True))

def downgrade() -> None:
    op.drop_column('users', 'department')
    op.drop_column('users', 'phone_number')
```

### Step 4: Apply Migration

```bash
alembic upgrade head
```

### Step 5: Commit to Git

```bash
git add alembic/versions/*.py
git commit -m "Add phone and department fields to User model"
```

## 📊 Check Migration Status

### View Current Version
```bash
alembic current
```

Output:
```
683cc89d5f63 (head)
```

### View Full History
```bash
alembic history --verbose
```

Output:
```
683cc89d5f63 -> abc123def456 (head), Add phone and department to users
<base> -> 683cc89d5f63, Initial migration
```

## ⏪ Rolling Back Migrations

### Rollback One Migration
```bash
alembic downgrade -1
```

### Rollback to Specific Version
```bash
alembic downgrade 683cc89d5f63
```

### Rollback Everything (Drop All Tables)
```bash
alembic downgrade base
```

## 🔧 Common Scenarios

### Scenario 1: Fresh Database Setup

```bash
# Create database
psql -U postgres -c "CREATE DATABASE blockchain_intelligence;"

# Run migrations
alembic upgrade head
```

### Scenario 2: Tables Already Exist (Manual Creation)

If tables were created using `Base.metadata.create_all()`:

```bash
# Mark database as current without running migrations
alembic stamp head
```

### Scenario 3: Reset Database Completely

**PostgreSQL:**
```bash
# Drop and recreate schema
psql -U postgres -d blockchain_intelligence << EOF
DROP SCHEMA public CASCADE;
CREATE SCHEMA public;
GRANT ALL ON SCHEMA public TO postgres;
GRANT ALL ON SCHEMA public TO public;
EOF

# Run migrations
alembic upgrade head
```

**Or using Docker:**
```bash
# Stop and remove volumes
docker-compose down -v

# Start fresh
docker-compose up -d

# Migrations will run automatically in Docker
```

### Scenario 4: Migration Conflicts (Team Development)

```bash
# Pull latest changes
git pull origin main

# Check current version
alembic current

# Upgrade to latest
alembic upgrade head
```

If conflicts occur:
```bash
# Merge migrations (advanced)
alembic merge heads -m "Merge migration branches"
alembic upgrade head
```

### Scenario 5: Production Deployment

```bash
# ALWAYS backup first!
pg_dump -U postgres blockchain_intelligence > backup_$(date +%Y%m%d_%H%M%S).sql

# Test migration on staging first
alembic upgrade head --sql > migration.sql  # Review SQL
alembic upgrade head                        # Apply migration

# If something goes wrong
alembic downgrade -1  # Rollback
# OR restore from backup
psql -U postgres blockchain_intelligence < backup_20260906_141500.sql
```

## 🐛 Troubleshooting

### Error: "Can't locate revision"

```bash
# Check what Alembic thinks is current
alembic current

# Check what's actually in the database
psql -U postgres -d blockchain_intelligence -c "SELECT * FROM alembic_version;"

# Force stamp to correct version
alembic stamp head
```

### Error: "Target database is not up to date"

```bash
alembic upgrade head
```

### Error: Table already exists

```bash
# Option 1: Drop the table manually
psql -U postgres -d blockchain_intelligence -c "DROP TABLE IF EXISTS table_name CASCADE;"

# Option 2: Stamp and continue
alembic stamp head
```

### Error: Column already exists

Edit the migration file to skip existing columns:

```python
from alembic import op
import sqlalchemy as sa
from sqlalchemy.engine.reflection import Inspector

def upgrade() -> None:
    conn = op.get_bind()
    inspector = Inspector.from_engine(conn)
    columns = [col['name'] for col in inspector.get_columns('users')]
    
    if 'phone_number' not in columns:
        op.add_column('users', sa.Column('phone_number', sa.String(20)))
```

### Check Migration Without Applying

```bash
# Generate SQL without running
alembic upgrade head --sql > migration.sql

# Review the SQL
cat migration.sql
```

## 📝 Best Practices

### ✅ DO
- Always review auto-generated migrations before applying
- Test migrations on development/staging before production
- Backup production database before migrations
- Keep migrations small and focused
- Write descriptive migration messages
- Commit migration files to version control
- Include both `upgrade()` and `downgrade()` functions

### ❌ DON'T
- Don't edit applied migrations (create new ones instead)
- Don't delete migration files that have been applied
- Don't run migrations directly on production without testing
- Don't use `--sql` output as the only backup
- Don't skip code review for migration files

## 🔍 Inspecting Database

### Check if tables exist
```bash
psql -U postgres -d blockchain_intelligence -c "\dt"
```

### View table schema
```bash
psql -U postgres -d blockchain_intelligence -c "\d users"
```

### Check migration version in database
```bash
psql -U postgres -d blockchain_intelligence -c "SELECT * FROM alembic_version;"
```

## 📚 Advanced Usage

### Create Empty Migration (Manual Changes)

```bash
alembic revision -m "Add custom index"
```

Edit the file manually:
```python
def upgrade() -> None:
    op.create_index('idx_user_email_active', 'users', ['email', 'is_active'])

def downgrade() -> None:
    op.drop_index('idx_user_email_active', 'users')
```

### Multiple Database Branches

```bash
# Create branch
alembic revision -m "Feature A" --head=head --branch-label=feature_a

# Merge branches
alembic merge heads -m "Merge feature branches"
```

### Generate SQL for Review

```bash
# From current to head
alembic upgrade head --sql > upgrade.sql

# From head to previous
alembic downgrade -1 --sql > downgrade.sql
```

## 🔗 Related Files

- **Alembic Config**: `alembic.ini`
- **Environment**: `alembic/env.py`
- **Migrations**: `alembic/versions/*.py`
- **Models**: `src/models/__init__.py`
- **Database Session**: `src/database/session.py`

## 🆘 Getting Help

```bash
# General help
alembic --help

# Command-specific help
alembic upgrade --help
alembic revision --help
```

## 📖 Resources

- **Alembic Docs**: https://alembic.sqlalchemy.org/
- **SQLAlchemy Docs**: https://docs.sqlalchemy.org/
- **PostgreSQL Docs**: https://www.postgresql.org/docs/

---

**Last Updated**: 2026-09-06
