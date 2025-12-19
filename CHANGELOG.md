# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Initial project structure cleanup
- Comprehensive README with architecture diagrams
- CONTRIBUTING.md guidelines
- Documentation structure in docs/ folder

### Changed
- Reorganized Python scripts into scripts/ directory
- Cleaned up 40+ redundant markdown documentation files
- Improved project organization

### Removed
- Temporary log files and evaluation outputs
- Duplicate ML model versions
- Obsolete documentation files

## [0.3.0] - 2024-12-XX

### Added
- **ThreeLayer V3 Improved Model**: Enhanced ML prediction with 100-day forecast
  - F1 Score improved from 0.65 to 0.75
  - Support for 10+ ticker symbols
  - 100+ engineered features
- **Multi-ticker ML Support**: Individual models per ticker
- **Enhanced Feature Engineering**: Technical + Fundamental features
- **Model Evaluation Framework**: Comprehensive testing and validation

### Changed
- Improved ML model architecture with 3-layer ensemble
- Optimized feature engineering pipeline
- Better handling of imbalanced datasets with SMOTE
- Enhanced hyperparameter tuning with Optuna

### Fixed
- Price data fetching reliability
- ML model prediction accuracy
- Data preprocessing edge cases

## [0.2.0] - 2024-11-XX

### Added
- **RAG Pipeline**: Financial report analysis with Qdrant
  - PDF/Excel ingestion
  - Semantic search capabilities
  - Context-aware answers
- **Fundamental Agent**: Deep financial analysis
- **News Collector Service**: RSS aggregation from 10+ sources
- **Time-decay Weighting**: Recent news prioritization
- **Credibility Scoring**: Source reliability weighting

### Changed
- Enhanced multi-agent debate system
- Improved sentiment analysis accuracy
- Better valuation metrics calculation

### Fixed
- News collection from Vietnamese sources
- RAG query performance optimization
- Database connection pooling issues

## [0.1.0] - 2024-10-XX

### Added
- **Multi-Agent System**: Sentiment, Valuation, Fundamental agents
- **Debate Orchestrator**: Multi-round consensus building
- **Risk Management**: Position sizing and compliance checks
- **Backtest Engine**: Historical performance simulation
- **Microservices Architecture**:
  - API Gateway
  - Agent Orchestrator
  - Price Fetcher
  - Dashboard UI
- **Data Adapters**: vnstock3, yfinance, Alpha Vantage
- **CLI Interface**: Quick analysis tool
- **Docker Support**: Containerized deployment
- **Prometheus Metrics**: Monitoring and observability

### Infrastructure
- PostgreSQL database setup
- Redis caching layer
- Qdrant vector database
- FastAPI services
- Basic authentication

---

## Version History

- **0.3.x**: ML model improvements & feature engineering
- **0.2.x**: RAG pipeline & news collection
- **0.1.x**: Initial multi-agent system & microservices

## Upgrade Guide

### From 0.2.x to 0.3.x

1. **Update dependencies:**
   ```bash
   pip install -r requirements.txt --upgrade
   ```

2. **Retrain ML models:**
   ```bash
   python scripts/train_ml_models.py --all
   ```

3. **Update .env configuration:**
   - No breaking changes to environment variables

### From 0.1.x to 0.2.x

1. **Setup Qdrant:**
   ```bash
   docker-compose up -d qdrant
   ```

2. **Add to .env:**
   ```
   QDRANT_URL=http://localhost:6333
   QDRANT_COLLECTION=financial_reports
   ```

3. **Ingest financial reports:**
   ```bash
   python -m src.rag.ingest --ticker FPT
   ```

## Contributors

A huge thank you to all contributors! 🎉

- [@username1](https://github.com/username1) - Core developer
- [@username2](https://github.com/username2) - ML models
- [@username3](https://github.com/username3) - Documentation

---

For detailed changes, see [commit history](https://github.com/yourusername/autogen-alphaagents/commits/main).
