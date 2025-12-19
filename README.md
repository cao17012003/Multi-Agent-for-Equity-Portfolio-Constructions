Tuyệt—đây là **bản tóm tắt đầy đủ** cho dự án multi-agent quản lý danh mục theo thị trường Việt Nam, gom lại mọi thứ mình đã làm & đề xuất (kỹ thuật, framework, cách triển khai, dữ liệu, vận hành, kiểm thử, mở rộng).

<div align="center">

**Hệ thống Multi-Agent AI cho Phân tích & Giao dịch Chứng khoán Việt Nam**

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![AutoGen](https://img.shields.io/badge/AutoGen-Multi--Agent-green.svg)](https://github.com/microsoft/autogen)

</div>

## Tổng quan

Autogen AlphaAgents là một hệ thống multi-agent intelligence sử dụng AutoGen framework để phân tích thị trường chứng khoán Việt Nam. Hệ thống kết hợp 3 agent chuyên môn (Sentiment, Valuation, Fundamental) tranh luận đa vòng để đưa ra quyết định đầu tư, kèm theo cơ chế quản lý rủi ro và compliance tự động.

### Kiến trúc hệ thống

```
┌─────────────────────────────────────────────────────────────┐
│                    API Gateway (Port 8000)                   │
└───────────────────────┬─────────────────────────────────────┘
                        │
        ┌───────────────┼───────────────┬────────────┐
        │               │               │            │
┌───────▼──────┐ ┌─────▼──────┐ ┌─────▼─────┐ ┌───▼────┐
│   Agent      │ │    News    │ │   Price   │ │  Auth  │
│ Orchestrator │ │ Collector  │ │  Fetcher  │ │Service │
│  (Port 8001) │ │(Port 8002) │ │(Port 8003)│ │(8008)  │
└──────┬───────┘ └─────┬──────┘ └─────┬─────┘ └────────┘
       │               │              │
       │          ┌────▼────┐    ┌────▼─────┐
       │          │PostgreSQL│    │  Parquet │
       │          │   DB    │    │  Storage │
       │          └─────────┘    └──────────┘
       │
┌──────▼────────────────────────────────────┐
│        Multi-Agent Debate System          │
│  ┌──────────┐ ┌──────────┐ ┌───────────┐ │
│  │Sentiment │ │Valuation │ │Fundamental│ │
│  │  Agent   │ │  Agent   │ │   Agent   │ │
│  └──────────┘ └──────────┘ └───────────┘ │
│              ┌──────────┐                 │
│              │Risk Mgmt │                 │
│              │& Compliance                │
│              └──────────┘                 │
└───────────────────────────────────────────┘
```

## Tính năng chính

### 🤖 Multi-Agent Debate System

- **3 Agent chuyên môn**: Sentiment Analysis, Valuation Analysis, Fundamental Analysis
- **Tranh luận đa vòng**: Agents thảo luận, phản biện lẫn nhau để đạt consensus
- **RAG-Powered**: Fundamental Agent tích hợp RAG (Retrieval Augmented Generation) với Qdrant/Chroma

### 📊 Machine Learning Predictions

- **ThreeLayer V3 Model**: Mô hình 3-layer ensemble (XGBoost + LightGBM + CatBoost)
- **100-day Forecast**: Dự đoán xu hướng giá 100 ngày tương lai
- **Multi-ticker Support**: Hỗ trợ đa mã chứng khoán với model riêng biệt
- **Feature Engineering**: 100+ features kỹ thuật và cơ bản

### 📈 Dữ liệu thị trường

- **Giá realtime**: Tích hợp vnstock3, yfinance, Alpha Vantage
- **Tin tức**: RSS feeds từ 10+ nguồn tin uy tín
- **Báo cáo tài chính**: Ingest PDF/Excel BCTC qua RAG pipeline
- **Time-decay weighting**: Tin tức gần hơn có trọng số cao hơn

### ⚙️ Risk Management & Compliance

- **Position sizing**: Giới hạn tỷ trọng tối đa mỗi mã
- **Liquidity filtering**: Loại bỏ cổ phiếu thanh khoản thấp
- **Sector limits**: Giới hạn phân bổ theo ngành
- **Risk profiles**: Conservative, Moderate, Aggressive

### 🔄 Backtesting Engine

- **Historical simulation**: Backtest trên dữ liệu lịch sử
- **Multiple frequencies**: Daily, Weekly, Monthly rebalancing
- **Performance metrics**: Sharpe ratio, Max DD, Win rate, etc.
- **Portfolio tracking**: Theo dõi danh mục theo thời gian

## Cấu trúc thư mục

```
autogen-alphaagents/
├── src/                          # Source code chính
│   ├── agents/                   # Multi-agent system
│   │   ├── sentiment_agent.py    # Phân tích tâm lý thị trường
│   │   ├── valuation_agent.py    # Định giá cổ phiếu
│   │   ├── fundamental_agent.py  # Phân tích cơ bản
│   │   ├── ml_predictor_threelayer_v3_improved.py  # ML prediction
│   │   └── debate.py             # Debate orchestrator
│   ├── services/                 # Microservices
│   │   ├── api_gateway.py        # API Gateway
│   │   ├── agent_orchestrator.py # Agent coordination
│   │   ├── news_collector.py     # News aggregation
│   │   └── price_fetcher.py      # Price data service
│   ├── datafeed/                 # Data adapters
│   ├── rag/                      # RAG pipeline
│   ├── backtest/                 # Backtesting engine
│   └── app.py                    # CLI interface
├── scripts/                      # Utility scripts
│   ├── fetch_prices.py           # Fetch price data
│   ├── train_ml_models.py        # Train ML models
│   └── run_real_evaluation.py    # Evaluation scripts
├── data/                         # Data storage
│   ├── prices/                   # Price data (Parquet)
│   ├── ml_models/                # Trained ML models
│   └── raw_reports/              # Financial reports
├── docs/                         # Documentation
├── tests/                        # Unit tests
└── docker/                       # Docker configs
```

## Cài đặt & Khởi chạy

### Yêu cầu hệ thống

- Python 3.11+
- PostgreSQL 13+
- Redis 6+
- 8GB RAM (16GB khuyến nghị)
- 10GB ổ đĩa trống

### Bước 1: Clone repository

```bash
git clone https://github.com/yourusername/autogen-alphaagents.git
cd autogen-alphaagents
```

### Bước 2: Cài đặt dependencies

```bash
# Tạo virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
# hoặc
venv\Scripts\activate  # Windows

# Cài đặt packages
pip install -r requirements.txt
```

### Bước 3: Cấu hình môi trường

```bash
# Copy file cấu hình mẫu
cp .env.example .env

# Chỉnh sửa .env với editor
nano .env
```

Các biến môi trường quan trọng:

```env
# LLM Provider (openai hoặc gemini)
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o

# Database
DB_HOST=localhost
DB_PORT=5432
DB_NAME=alphaagents
DB_USER=postgres
DB_PASSWORD=your_password

# Redis
REDIS_HOST=localhost
REDIS_PORT=6379

# Vector DB (Qdrant)
QDRANT_URL=http://localhost:6333
QDRANT_COLLECTION=financial_reports

# Security
AUTH_SECRET_KEY=your-secret-key-here
```

### Bước 4: Khởi động services

**Option 1: Docker Compose (khuyến nghị)**

```bash
docker-compose up -d
```

**Option 2: Manual**

```bash
# Terminal 1: API Gateway
uvicorn src.services.api_gateway:app --host 0.0.0.0 --port 8000

# Terminal 2: Agent Orchestrator
uvicorn src.services.agent_orchestrator:app --host 0.0.0.0 --port 8001

# Terminal 3: News Collector
uvicorn src.services.news_collector:app --host 0.0.0.0 --port 8002

# Terminal 4: Price Fetcher
uvicorn src.services.price_fetcher:app --host 0.0.0.0 --port 8003
```

## Sử dụng

### CLI - Phân tích nhanh

**Phân tích 1 mã cổ phiếu:**

```bash
python -m src.app --ticker FPT --risk-profile moderate
```

**Phân tích watchlist:**

```bash
python -m src.app --watchlist
```

**Lưu kết quả ra JSON:**

```bash
python -m src.app --ticker VNM --output analysis.json
```

### API - Tích hợp hệ thống

**Analyze endpoint:**

```bash
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "ticker": "FPT",
    "risk_profile": "moderate"
  }'
```

**Multi-agent debate:**

```bash
curl -X POST http://localhost:8000/api/v1/debate \
  -H "Content-Type: application/json" \
  -d '{
    "tickers": ["FPT", "VNM", "VCB"],
    "max_rounds": 3
  }'
```

### Backtesting

```bash
python -m src.backtest.run_backtest \
  --universe FPT,VCB,VNM,HPG,VIC \
  --start 2023-01-01 \
  --end 2024-12-31 \
  --freq W \
  --output backtest_result.json
```

### Training ML Models

```bash
# Train model cho 1 mã cụ thể
python scripts/train_ml_models.py --ticker FPT

# Train cho tất cả tickers trong watchlist
python scripts/train_ml_models.py --all
```

## Cập nhật dữ liệu

### Fetch giá

```bash
# Fetch 1 năm dữ liệu cho FPT
python scripts/fetch_prices.py --ticker FPT --days 365

# Fetch cho tất cả watchlist
python scripts/fetch_prices.py --watchlist
```

### Fetch tin tức

```bash
# Thu thập 200 tin mới nhất
python -m src.news.collector --limit 200

# Continuous mode (chạy liên tục)
python -m src.news.collector --continuous
```

### Import báo cáo tài chính (RAG)

```bash
# Đặt PDF/Excel vào data/raw_reports/TICKER/
# Sau đó ingest:
python -m src.rag.ingest --ticker FPT
```

## Testing

```bash
# Run all tests
pytest tests/

# Run specific test suite
pytest tests/test_agents.py

# Run with coverage
pytest --cov=src tests/
```

## Monitoring & Logging

### Prometheus Metrics

- Agent Orchestrator: `http://localhost:8001/metrics`
- News Collector: `http://localhost:8002/metrics`

### Application Logs

Logs được lưu trong `logs/` directory:

- `logs/app.log`: Application logs
- `logs/rag/`: RAG pipeline logs
- `logs/backtest/`: Backtest results

## Đóng góp

Chúng tôi hoan nghênh mọi đóng góp! Vui lòng xem [CONTRIBUTING.md](CONTRIBUTING.md) để biết thêm chi tiết.

## Tài liệu

- [Architecture Documentation](docs/ARCHITECTURE.md)
- [API Reference](docs/API.md)
- [ML Model Documentation](docs/ML_MODELS.md)
- [Deployment Guide](docs/DEPLOYMENT.md)

## License

Dự án này được phân phối dưới giấy phép MIT. Xem file [LICENSE](LICENSE) để biết thêm chi tiết.

## Liên hệ

- GitHub Issues: [https://github.com/yourusername/autogen-alphaagents/issues](https://github.com/yourusername/autogen-alphaagents/issues)
- Email: your.email@example.com

## Acknowledgments

- [Microsoft AutoGen](https://github.com/microsoft/autogen) - Multi-agent framework
- [vnstock3](https://github.com/thinh-vu/vnstock) - Vietnam stock data
- [Qdrant](https://qdrant.tech/) - Vector database
- [FastAPI](https://fastapi.tiangolo.com/) - Modern web framework

---

<div align="center">
Made with ❤️ in Vietnam
</div>
