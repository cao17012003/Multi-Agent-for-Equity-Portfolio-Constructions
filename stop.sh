#!/bin/bash

# AutoGen Alpha Agents - Docker Stop Script

echo "🛑 Stopping AutoGen Alpha Agents..."

# Stop all services
docker-compose down

echo "✅ All services stopped!"

# Optional: Remove volumes (uncomment if needed)
# echo "🗑️  Removing volumes..."
# docker-compose down -v

# Optional: Remove images (uncomment if needed)
# echo "🗑️  Removing images..."
# docker-compose down --rmi all

echo "🎯 System stopped successfully!"
