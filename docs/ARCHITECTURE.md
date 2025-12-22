# System Architecture

## Overview

AlphaAgents is a Multi-Agent AI System for Vietnamese stock market analysis and portfolio management.

## Architecture Diagram

![System Architecture](./images/architecture_diagram.jpg)

## Components

### Data Sources
- **vnstock3**: Vietnamese stock price API
- **RSS Feeds**: 10+ Vietnamese news sources
- **PDF/BCTC**: Financial reports processed via LlamaParse

### Processing Pipeline
- **Price Fetcher** (Port 8003): Fetches and stores price data
- **News Collector** (Port 8002): Aggregates news with time-decay weighting
- **ETL Pipeline**: LlamaParse → Chunking → OpenAI Embedding → Qdrant

### Multi-Agent Core
- **Sentiment Agent**: News analysis with time-decay weighting
- **Valuation Agent**: DCF + Monte Carlo + CVaR risk assessment
- **Fundamental Agent**: RAG-powered analysis from Vietnamese reports
- **Agent Debate**: Multi-round consensus mechanism

### Storage
- **Qdrant** (Port 6333): Vector database for RAG
- **PostgreSQL** (Port 5432): Metadata and user data
- **Redis** (Port 6379): Caching layer
- **Parquet**: Price data storage

### Output/Interface
- **API Gateway** (Port 8000): FastAPI REST endpoints
- **Agent Orchestrator** (Port 8001): Coordinates agent interactions
- **CLI Interface**: Command-line analysis tool
- **Mobile App**: React Native client

## Technology Stack

| Category | Technologies |
|----------|-------------|
| Framework | Microsoft AutoGen, FastAPI |
| LLM | OpenAI GPT-4 / Google Gemini |
| ML | XGBoost, LightGBM, scikit-learn |
| PDF Processing | LlamaParse Premium |
| Vector DB | Qdrant |
| Data | vnstock3, RSS Feeds |
| Infrastructure | Docker, PostgreSQL, Redis |
