#!/bin/bash
set -e

echo "🚀 Starting backend container..."

# Wait for database to be ready
echo "⏳ Waiting for database to be ready..."
max_retries=30
retry_count=0

until python -c "
import pymysql
import os
try:
    conn = pymysql.connect(
        host=os.getenv('DB_HOST', 'db'),
        port=int(os.getenv('DB_PORT', '3306')),
        user=os.getenv('DB_USER', 'root'),
        password=os.getenv('DB_PASSWORD', 'password'),
        database=os.getenv('DB_NAME', 'scheduling_system')
    )
    conn.close()
    print('Database connection successful')
    exit(0)
except Exception as e:
    print(f'Database not ready: {e}')
    exit(1)
" 2>/dev/null; do
    retry_count=$((retry_count + 1))
    if [ $retry_count -ge $max_retries ]; then
        echo "❌ Database did not become ready in time"
        exit 1
    fi
    echo "Database not ready yet, retrying... ($retry_count/$max_retries)"
    sleep 2
done

echo "✅ Database is ready!"

AUTO_SEED=${AUTO_SEED_ON_STARTUP:-1}
AUTO_SEED_FORCE=${AUTO_SEED_FORCE:-0}
AUTO_SEED_SOURCE=${AUTO_SEED_SOURCE:-final}

should_seed="0"

if [ "$AUTO_SEED" = "1" ]; then
    if [ "$AUTO_SEED_FORCE" = "1" ]; then
        echo "Auto-seed force enabled (AUTO_SEED_FORCE=1); will apply snapshot with purge."
        should_seed="1"
    else
        echo "Auto-seed enabled; checking if DB appears empty..."
        if python -c "
import os
import sys
import pymysql

host=os.getenv('DB_HOST', 'db')
port=int(os.getenv('DB_PORT', '3306'))
user=os.getenv('DB_USER', 'root')
password=os.getenv('DB_PASSWORD', 'password')
database=os.getenv('DB_NAME', 'scheduling_system')

try:
    conn = pymysql.connect(host=host, port=port, user=user, password=password, database=database)
    with conn.cursor() as cur:
        # Use a stable, small master-data table as the 'empty DB' signal.
        cur.execute('SELECT COUNT(*) FROM departments')
        (count,) = cur.fetchone()
    conn.close()

    if int(count) == 0:
        print('DB appears empty (departments=0).')
        sys.exit(0)
    print(f'DB not empty (departments={count}); skipping seed.')
    sys.exit(1)
except Exception as e:
    # Safer default: do not purge if we cannot verify emptiness.
    print(f'Could not determine if DB is empty; skipping seed. Error: {e}')
    sys.exit(2)
"; then
            should_seed="1"
        fi
    fi

    if [ "$should_seed" = "1" ]; then
        if [ "$AUTO_SEED_SOURCE" = "csv" ]; then
            echo "Auto-seeding database from CSV source..."
            python seed.py final --purge-all --academic-year "${AUTO_SEED_ACADEMIC_YEAR:-2025}" --section-id "${AUTO_SEED_SECTION_ID:-A}"
            echo "Seeding completed successfully (csv source)."
        else
            echo "Auto-seeding database from seed_data/final_seed_snapshot.json..."
            if [ -f "seed_data/final_seed_snapshot.json" ]; then
                python seed_snapshot.py apply --in seed_data/final_seed_snapshot.json --purge
                echo "Seeding completed successfully (final snapshot source)."
            else
                echo "Warning: seed_data/final_seed_snapshot.json not found; skipping seed."
            fi
        fi
    fi
else
    echo "Auto-seed disabled (AUTO_SEED_ON_STARTUP=$AUTO_SEED)"
fi

echo "🚀 Starting FastAPI server..."
exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
