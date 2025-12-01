#!/bin/bash

# AutoGen Alpha Agents - Docker Startup Script

echo "🚀 Starting AutoGen Alpha Agents..."

# Check if .env exists
if [ ! -f .env ]; then
    echo "📝 Creating .env from .env.example..."
    cp .env.example .env
    echo "⚠️  Please edit .env file with your API keys before continuing"
    echo "   - OPENAI_API_KEY or GEMINI_API_KEY"
    read -p "Press Enter to continue after editing .env..."
fi

# Check if Docker is running
if ! docker info > /dev/null 2>&1; then
    echo "❌ Docker is not running. Please start Docker first."
    exit 1
fi

# Build and start services
echo "🔨 Building Docker images..."
docker-compose build

echo "🚀 Starting services..."
docker-compose up -d

# Wait for services to be ready
echo "⏳ Waiting for services to start..."
sleep 10

# Check health
echo "🔍 Checking system health..."
curl -s http://localhost:8000/health | python3 -m json.tool || echo "❌ API Gateway not ready yet"

echo ""
echo "✅ AutoGen Alpha Agents is starting up!"
echo ""
echo "📊 Services:"
echo "  • API Gateway: http://localhost:8000"
echo "  • Grafana: http://localhost:3000 (admin/admin123)"
echo "  • Prometheus: http://localhost:9094"
echo ""
echo "📖 Documentation:"
echo "  • API Docs: http://localhost:8000/docs"
echo "  • Health Check: http://localhost:8000/health"
echo ""
echo "🔧 Management:"
echo "  • View logs: docker-compose logs -f"
echo "  • Stop: docker-compose down"
echo "  • Restart: docker-compose restart"
echo ""
echo "🎯 Ready to analyze investments!"
