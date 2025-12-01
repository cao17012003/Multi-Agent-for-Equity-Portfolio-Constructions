#!/bin/bash

# AutoGen Alpha Agents - Complete Restart Script
# Script này sẽ dừng tất cả, clean up, và start lại từ đầu

set -e  # Exit on error

echo "🔄 AutoGen Alpha Agents - Complete Restart"
echo "=========================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Step 1: Check Docker
echo "📋 Step 1: Checking Docker..."
if ! docker info > /dev/null 2>&1; then
    echo -e "${RED}❌ Docker is not running. Please start Docker first.${NC}"
    exit 1
fi
echo -e "${GREEN}✅ Docker is running${NC}"
echo ""

# Step 2: Stop existing services
echo "📋 Step 2: Stopping existing services..."
docker-compose down 2>/dev/null || true
echo -e "${GREEN}✅ All services stopped${NC}"
echo ""

# Step 3: Check .env file
echo "📋 Step 3: Checking environment configuration..."
if [ ! -f .env ]; then
    echo -e "${YELLOW}⚠️  .env file not found${NC}"
    if [ -f .env.example ]; then
        echo "📝 Creating .env from .env.example..."
        cp .env.example .env
        echo -e "${YELLOW}⚠️  Please edit .env file with your API keys:${NC}"
        echo "   - OPENAI_API_KEY or GEMINI_API_KEY"
        echo "   - GEMINI_API_KEY (if using Gemini)"
        echo ""
        read -p "Press Enter after editing .env file (or Ctrl+C to cancel)..."
    else
        echo -e "${RED}❌ .env.example not found. Cannot create .env${NC}"
        exit 1
    fi
else
    echo -e "${GREEN}✅ .env file exists${NC}"
fi
echo ""

# Step 4: Clean up old containers and images (optional)
read -p "Do you want to remove old containers and images? (y/N): " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo "🧹 Cleaning up old containers and images..."
    docker-compose down --rmi all -v 2>/dev/null || true
    echo -e "${GREEN}✅ Cleanup complete${NC}"
    echo ""
fi

# Step 5: Build images
echo "📋 Step 4: Building Docker images..."
echo "This may take a few minutes..."
docker-compose build --no-cache
echo -e "${GREEN}✅ Build complete${NC}"
echo ""

# Step 6: Start services
echo "📋 Step 5: Starting services..."
docker-compose up -d
echo -e "${GREEN}✅ Services started${NC}"
echo ""

# Step 7: Wait for services to be ready
echo "📋 Step 6: Waiting for services to initialize..."
echo "⏳ Waiting 30 seconds for services to start..."
sleep 30

# Step 8: Check health
echo "📋 Step 7: Checking service health..."
echo ""

# Check PostgreSQL
echo -n "  • PostgreSQL: "
if docker exec autogen_postgres pg_isready -U autogen_user -d autogen_db > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Healthy${NC}"
else
    echo -e "${RED}❌ Unhealthy${NC}"
fi

# Check Redis
echo -n "  • Redis: "
if docker exec autogen_redis redis-cli ping > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Healthy${NC}"
else
    echo -e "${RED}❌ Unhealthy${NC}"
fi

# Check API Gateway
echo -n "  • API Gateway: "
if curl -s http://localhost:8002/health > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Healthy${NC}"
else
    echo -e "${YELLOW}⏳ Starting...${NC}"
fi

# Check Agent Orchestrator
echo -n "  • Agent Orchestrator: "
if curl -s http://localhost:8003/health > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Healthy${NC}"
else
    echo -e "${YELLOW}⏳ Starting...${NC}"
fi

# Check News Collector
echo -n "  • News Collector: "
if curl -s http://localhost:8004/health > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Healthy${NC}"
else
    echo -e "${YELLOW}⏳ Starting...${NC}"
fi

# Check Price Fetcher
echo -n "  • Price Fetcher: "
if curl -s http://localhost:8005/health > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Healthy${NC}"
else
    echo -e "${YELLOW}⏳ Starting...${NC}"
fi

# Check Dashboard
echo -n "  • Dashboard: "
if curl -s http://localhost:8006/health > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Healthy${NC}"
else
    echo -e "${YELLOW}⏳ Starting...${NC}"
fi

# Check Periodic Analysis Scheduler
echo -n "  • Periodic Analysis Scheduler: "
if curl -s http://localhost:8011/health > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Healthy${NC}"
else
    echo -e "${YELLOW}⏳ Starting...${NC}"
fi

echo ""
echo "=========================================="
echo -e "${GREEN}✅ Restart Complete!${NC}"
echo ""
echo "📊 Services URLs:"
echo "  • Dashboard: http://localhost:8006"
echo "  • API Gateway: http://localhost:8002"
echo "  • Agent Orchestrator: http://localhost:8003"
echo "  • News Collector: http://localhost:8004"
echo "  • Price Fetcher: http://localhost:8005"
echo "  • Periodic Analysis Scheduler: http://localhost:8011"
echo "  • Prometheus: http://localhost:9094"
echo "  • Grafana: http://localhost:3000 (admin/admin123)"
echo ""
echo "📖 Useful Commands:"
echo "  • View logs: docker-compose logs -f [service-name]"
echo "  • Stop all: docker-compose down"
echo "  • Restart service: docker-compose restart [service-name]"
echo "  • Check status: docker-compose ps"
echo ""
echo "🔍 Check logs if services are not healthy:"
echo "  docker-compose logs [service-name]"
echo ""

