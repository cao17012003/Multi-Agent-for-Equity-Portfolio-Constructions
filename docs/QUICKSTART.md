# Quick Start Guide

Hướng dẫn nhanh để chạy Autogen AlphaAgents trong 10 phút.

## 1. Cài đặt nhanh

### Prerequisites
```bash
# Cài Python 3.11+
python --version  # Phải >= 3.11

# Cài Docker (optional, cho services)
docker --version
docker-compose --version
```

### Clone & Install
```bash
git clone https://github.com/yourusername/autogen-alphaagents.git
cd autogen-alphaagents

# Tạo virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
# hoặc venv\Scripts\activate  # Windows

# Cài dependencies
pip install -r requirements.txt
```

## 2. Cấu hình môi trường

```bash
# Copy .env mẫu
cp .env.example .env

# Chỉnh sửa .env
nano .env
```

**Cấu hình tối thiểu:**
```env
# LLM (bắt buộc)
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-your-key-here
OPENAI_MODEL=gpt-4o

# Database (optional cho CLI)
DB_HOST=localhost
DB_PORT=5432
DB_NAME=alphaagents
DB_USER=postgres
DB_PASSWORD=postgres
```

## 3. Chạy thử CLI

### Phân tích 1 mã cổ phiếu

```bash
python -m src.app --ticker FPT --risk-profile moderate
```

**Kết quả mẫu:**
```
=== PHÂN TÍCH FPT ===

💭 Sentiment Analysis:
- Tâm lý: POSITIVE (0.75)
- Nguồn: 15 tin tức gần đây
- Highlights: Kết quả kinh doanh Q4 tốt, mở rộng thị trường AI

📊 Valuation Analysis:
- P/E: 12.5 (thấp hơn ngành 15.2)
- P/B: 2.8
- Định giá: UNDERVALUED

📈 Fundamental Analysis:
- ROE: 18.5%
- Tăng trưởng doanh thu: +15% YoY
- Nợ/Vốn: 0.42 (an toàn)

🎯 CONSENSUS: BUY
- Confidence: 0.82
- Target allocation: 8.5%
```

### Phân tích watchlist

```bash
python -m src.app --watchlist
```

Sẽ phân tích tất cả mã trong `WATCHLIST` (file [src/settings.py](../src/settings.py)):
- FPT, VNM, VCB, HPG, VIC, ...

## 4. Fetch dữ liệu

### Giá cổ phiếu

```bash
# Fetch 1 năm dữ liệu cho FPT
python scripts/fetch_prices.py --ticker FPT --days 365

# Fetch cho tất cả watchlist
python scripts/fetch_prices.py --watchlist
```

Dữ liệu lưu tại: `data/prices/FPT.parquet`

### Tin tức

```bash
# Thu thập 200 tin mới nhất
python -m src.news.collector --limit 200
```

Tin lưu tại: `data/news/`

## 5. Chạy Microservices (Optional)

### Option A: Docker Compose (dễ nhất)

```bash
docker-compose up -d
```

Services sẽ chạy tại:
- API Gateway: http://localhost:8000
- Dashboard: http://localhost:8006
- Metrics: http://localhost:8001/metrics

### Option B: Manual

```bash
# Terminal 1: Start PostgreSQL & Redis
docker-compose up -d postgres redis

# Terminal 2: API Gateway
uvicorn src.services.api_gateway:app --host 0.0.0.0 --port 8000

# Terminal 3: Agent Orchestrator
uvicorn src.services.agent_orchestrator:app --host 0.0.0.0 --port 8001

# Terminal 4: Dashboard
uvicorn src.services.dashboard:app --host 0.0.0.0 --port 8006
```

### Test API

```bash
# Health check
curl http://localhost:8000/health

# Analyze ticker
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Content-Type: application/json" \
  -d '{"ticker": "FPT", "risk_profile": "moderate"}'
```

## 6. ML Model Training (Advanced)

### Train model cho 1 ticker

```bash
python scripts/train_ml_models.py --ticker FPT
```

Model lưu tại: `data/ml_models/FPT_threelayer_v3_improved_100d.joblib`

### Evaluate model

```bash
python scripts/evaluate_ml_model.py --ticker FPT
```

## 7. Backtest

```bash
python -m src.backtest.run_backtest \
  --universe FPT,VCB,VNM \
  --start 2023-01-01 \
  --end 2024-12-31 \
  --freq W \
  --output backtest_result.json
```

**Kết quả:**
```json
{
  "total_return": 0.245,
  "sharpe_ratio": 1.82,
  "max_drawdown": -0.158,
  "win_rate": 0.64,
  "trades": 156
}
```

## Troubleshooting

### Lỗi thường gặp

**1. ModuleNotFoundError**
```bash
# Đảm bảo đã activate venv
source venv/bin/activate
pip install -r requirements.txt
```

**2. LLM API Error**
```bash
# Kiểm tra API key trong .env
cat .env | grep API_KEY
```

**3. Database connection error**
```bash
# Start PostgreSQL
docker-compose up -d postgres

# Kiểm tra connection
psql -h localhost -U postgres -d alphaagents
```

**4. Port already in use**
```bash
# Tìm process đang dùng port
lsof -i :8000

# Kill process
kill -9 <PID>
```

## Next Steps

- 📖 Đọc [Architecture Documentation](ARCHITECTURE.md)
- 🔌 Xem [API Reference](API.md)
- 🤖 Tìm hiểu [ML Models](ML_MODELS.md)
- 🚀 Xem [Deployment Guide](DEPLOYMENT.md)

## Cần trợ giúp?

- 📧 Email: your.email@example.com
- 💬 GitHub Discussions: [Link](https://github.com/yourusername/autogen-alphaagents/discussions)
- 🐛 Issues: [Link](https://github.com/yourusername/autogen-alphaagents/issues)
