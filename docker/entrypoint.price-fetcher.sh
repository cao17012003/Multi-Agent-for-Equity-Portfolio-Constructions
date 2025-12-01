#!/bin/bash
set -e

echo "=========================================="
echo "🚀 Price Fetcher Container Starting..."
echo "=========================================="

# Wait for PostgreSQL to be ready (with timeout)
echo "⏳ Waiting for PostgreSQL to be ready..."
MAX_WAIT=60
WAIT_COUNT=0
until python -c "import psycopg2; psycopg2.connect(host='postgres', port=5432, database='autogen_db', user='autogen_user', password='autogen_pass')" 2>/dev/null; do
    WAIT_COUNT=$((WAIT_COUNT + 2))
    if [ $WAIT_COUNT -ge $MAX_WAIT ]; then
        echo "❌ Timeout waiting for PostgreSQL after ${MAX_WAIT}s"
        exit 1
    fi
    echo "   PostgreSQL is unavailable - sleeping (${WAIT_COUNT}s/${MAX_WAIT}s)"
    sleep 2
done
echo "✅ PostgreSQL is ready!"

# Run init script to fetch initial price data
if [ "${SKIP_INIT_FETCH:-0}" != "1" ]; then
    echo ""
    echo "=========================================="
    echo "📊 Running initial price data fetch..."
    echo "=========================================="
    python scripts/init_fetch_prices.py || {
        echo "⚠️ Warning: Initial fetch had some failures, but continuing..."
    }
    echo ""
else
    echo "⏭️  Skipping initial fetch (SKIP_INIT_FETCH=1)"
fi

# Start the price fetcher service
echo "=========================================="
echo "🚀 Starting Price Fetcher Service..."
echo "=========================================="
exec "$@"

