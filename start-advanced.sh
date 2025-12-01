#!/bin/bash

# AutoGen Alpha Agents - Advanced System Startup Script
# Version 2.0.0

set -e

echo "🚀 AutoGen Alpha Agents - Advanced System Startup"
echo "=================================================="

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Function to print colored output
print_status() {
    echo -e "${GREEN}✅ $1${NC}"
}

print_warning() {
    echo -e "${YELLOW}⚠️  $1${NC}"
}

print_error() {
    echo -e "${RED}❌ $1${NC}"
}

print_info() {
    echo -e "${BLUE}ℹ️  $1${NC}"
}

# Check if Docker is running
if ! docker info > /dev/null 2>&1; then
    print_error "Docker is not running. Please start Docker first."
    exit 1
fi

print_status "Docker is running"

# Check if .env file exists
if [ ! -f .env ]; then
    print_warning ".env file not found. Creating from .env.example..."
    cp .env.example .env
    print_warning "Please edit .env file with your API keys before proceeding."
    read -p "Press Enter to continue after editing .env file..."
fi

# Create necessary directories
print_info "Creating data directories..."
mkdir -p data/news data/prices logs templates

# Build and start services
print_info "Building Docker images..."
docker-compose build --no-cache

print_info "Starting core services..."
docker-compose up -d postgres redis chromadb prometheus grafana

print_info "Waiting for core services to be ready..."
sleep 10

print_info "Starting application services..."
docker-compose up -d news-collector price-fetcher agent-orchestrator api-gateway

print_info "Starting enhanced services..."
docker-compose up -d dashboard mobile-api scheduler

print_info "Waiting for all services to be ready..."
sleep 15

# Health check
print_info "Performing health checks..."

services=(
    "autogen_postgres:5433"
    "autogen_redis:6379"
    "autogen_api_gateway:8002"
    "autogen_agent_orchestrator:8003"
    "autogen_news_collector:8004"
    "autogen_price_fetcher:8005"
    "autogen_dashboard:8006"
    "autogen_mobile_api:8007"
    "autogen_prometheus:9090"
    "autogen_grafana:3000"
)

all_healthy=true

for service in "${services[@]}"; do
    name=$(echo $service | cut -d: -f1)
    port=$(echo $service | cut -d: -f2)
    
    if curl -s http://localhost:$port/health > /dev/null 2>&1 || \
       curl -s http://localhost:$port > /dev/null 2>&1; then
        print_status "$name is healthy"
    else
        print_warning "$name may not be ready yet"
        all_healthy=false
    fi
done

echo ""
echo "🎯 SYSTEM STATUS SUMMARY"
echo "========================"

if [ "$all_healthy" = true ]; then
    print_status "All services are running!"
else
    print_warning "Some services may still be starting up"
fi

echo ""
echo "🌐 ACCESS POINTS:"
echo "================="
echo "📊 Main API Gateway:     http://localhost:8002"
echo "📖 API Documentation:    http://localhost:8002/docs"
echo "🤖 Agent Orchestrator:   http://localhost:8003"
echo "📰 News Collector:       http://localhost:8004"
echo "💰 Price Fetcher:        http://localhost:8005"
echo "📱 Dashboard:            http://localhost:8006"
echo "📱 Mobile API:           http://localhost:8007"
echo "📈 Prometheus:           http://localhost:9090"
echo "📊 Grafana:              http://localhost:3000 (admin/admin123)"
echo "🗄️  PostgreSQL:          localhost:5433"
echo "🔄 Redis:                localhost:6379"
echo "🧠 ChromaDB:             localhost:8001"

echo ""
echo "🧪 QUICK TESTS:"
echo "==============="
echo "Test Price Fetcher:"
echo "curl -X POST http://localhost:8005/fetch-price -H 'Content-Type: application/json' -d '{\"ticker\": \"VNM\"}'"
echo ""
echo "Test Agent Analysis:"
echo "curl -X POST http://localhost:8002/analyze -H 'Content-Type: application/json' -d '{\"ticker\": \"VNM\"}'"
echo ""
echo "Test Mobile API:"
echo "curl http://localhost:8007/mobile/watchlist"

echo ""
echo "📱 MOBILE APP DEVELOPMENT:"
echo "=========================="
echo "The mobile API is ready for integration with:"
echo "- React Native"
echo "- Flutter" 
echo "- Swift (iOS)"
echo "- Kotlin (Android)"
echo ""
echo "API Base URL: http://localhost:8007"
echo "Documentation: http://localhost:8007/docs"

echo ""
echo "🔧 MONITORING & ANALYTICS:"
echo "=========================="
echo "- Real-time monitoring: Grafana dashboard"
echo "- Metrics collection: Prometheus"
echo "- Advanced analytics: Integrated in agent system"
echo "- Risk management: Built-in compliance checks"

echo ""
print_status "AutoGen Alpha Agents Advanced System is ready!"
echo ""
echo "Next steps:"
echo "1. Configure your API keys in .env file"
echo "2. Test the system with the provided curl commands"
echo "3. Access Grafana dashboard for monitoring"
echo "4. Start developing your mobile app"
echo "5. Customize the analysis algorithms"
echo ""
echo "Happy trading! 🚀📈"
