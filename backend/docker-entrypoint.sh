#!/bin/bash
set -e

echo "🚀 Starting Blockchain Intelligence Backend..."

# Wait for PostgreSQL to be ready
echo "⏳ Waiting for PostgreSQL..."
while ! pg_isready -h postgres -U postgres > /dev/null 2>&1; do
    sleep 1
done
echo "✅ PostgreSQL is ready!"

# Wait for Neo4j to be ready
echo "⏳ Waiting for Neo4j..."
until curl -s http://neo4j:7474 > /dev/null 2>&1; do
    sleep 2
done
echo "✅ Neo4j is ready!"

# Run database migrations
echo "📦 Running database migrations..."
cd /app
# Repair pre-existing schemas that lack alembic_version (created by
# create_all before alembic was introduced) — non-destructive stamping.
python -m scripts.alembic_preflight || echo "⚠️  Alembic preflight failed"
if ! alembic upgrade head; then
    echo "⚠️  Migration failed — retrying once after state repair"
    python -m scripts.alembic_preflight || true
    alembic upgrade head || echo "⚠️  Migrations failed or not configured"
fi
alembic current

# Seed VASP database
echo "🌱 Seeding VASP database..."
python -m scripts.seed_vasp_db || echo "⚠️  VASP seeding failed"

echo "✅ Initialization complete!"
echo "🎯 Starting API server..."

# Execute the main command (passed as arguments)
exec "$@"
