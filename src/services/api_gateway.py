"""
API Gateway Service - Entry point cho toàn bộ hệ thống
"""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx
import psycopg2
import redis
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# FastAPI app
app = FastAPI(
    title="AutoGen Alpha Agents API",
    description="Multi-agent investment analysis system",
    version="1.0.0",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Database connections
redis_client = None
db_connection = None
http_client = None


class AnalysisRequest(BaseModel):
    ticker: Optional[str] = None
    tickers: Optional[List[str]] = None
    risk_profile: str = "risk_neutral"


class DebateRequest(BaseModel):
    """Request cho endpoint /debate - test full luồng Multi-Round Debate"""
    ticker: str
    question: Optional[str] = None
    max_rounds: int = 3


class QuestionRequest(BaseModel):
    question: str
    ticker: Optional[str] = None  # Optional: nếu không có, sẽ tự động detect từ câu hỏi


class QuestionResponse(BaseModel):
    answer: str
    ticker: Optional[str] = None
    sources: List[Dict[str, Any]] = []
    confidence: float = 0.0


class HealthResponse(BaseModel):
    status: str
    timestamp: str
    services: Dict[str, str]


@app.on_event("startup")
async def startup_event():
    """Initialize connections"""
    global redis_client, db_connection, http_client

    try:
        # Redis connection
        redis_client = redis.Redis(host="redis", port=6379, db=0, decode_responses=True)
        redis_client.ping()
        logger.info("✅ Redis connected")

        # PostgreSQL connection
        db_connection = psycopg2.connect(
            host="postgres",
            port=5432,
            database="autogen_db",
            user="autogen_user",
            password="autogen_pass",
        )
        logger.info("✅ PostgreSQL connected")

        # HTTP client (no global timeout; per-request can override)
        http_client = httpx.AsyncClient(timeout=None)
        logger.info("✅ HTTP client initialized (no timeout)")

    except Exception as e:
        logger.error(f"❌ Connection error: {e}")
        raise


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup connections"""
    if db_connection:
        db_connection.close()
    if http_client:
        await http_client.aclose()
    logger.info("🔌 Connections closed")


@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint"""
    services = {}

    # Check Redis
    try:
        redis_client.ping()
        services["redis"] = "healthy"
    except:
        services["redis"] = "unhealthy"

    # Check PostgreSQL
    try:
        with db_connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        services["postgresql"] = "healthy"
    except:
        services["postgresql"] = "unhealthy"

    # Check Agent Orchestrator
    try:
        response = await http_client.get("http://agent-orchestrator:8001/health")
        if response.status_code == 200:
            services["agent_orchestrator"] = "healthy"
        else:
            services["agent_orchestrator"] = "unhealthy"
    except:
        services["agent_orchestrator"] = "unhealthy"

    # Check News Collector
    try:
        response = await http_client.get("http://news-collector:8002/health")
        if response.status_code == 200:
            services["news_collector"] = "healthy"
        else:
            services["news_collector"] = "unhealthy"
    except:
        services["news_collector"] = "unhealthy"

    # Overall status
    status = (
        "healthy" if all(s == "healthy" for s in services.values()) else "unhealthy"
    )

    return HealthResponse(
        status=status, timestamp=datetime.now().isoformat(), services=services
    )


@app.post("/analyze")
async def analyze(request: AnalysisRequest):
    """Start analysis through agent orchestrator"""
    try:
        # Forward request to agent orchestrator
        response = await http_client.post(
            "http://agent-orchestrator:8001/analyze", json=request.dict()
        )

        if response.status_code != 200:
            raise HTTPException(status_code=response.status_code, detail=response.text)

        return response.json()

    except httpx.RequestError as e:
        logger.error(f"❌ Request error: {e}")
        raise HTTPException(status_code=503, detail="Agent orchestrator unavailable")
    except Exception as e:
        logger.error(f"❌ Analysis error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/debate")
async def run_debate(request: DebateRequest):
    """
    🎯 TEST FULL LUỒNG MULTI-ROUND DEBATE

    Endpoint chạy Multi-Round Debate giữa 3 agents:
    - Sentiment Agent: Phân tích tin tức, sentiment
    - Valuation Agent: Phân tích giá, định giá
    - Fundamental Agent: Phân tích BCTC, cơ bản

    Sau đó Orchestrator tổng hợp và đưa ra quyết định.

    ⚠️ Thời gian xử lý: 30-120 giây (tùy số rounds)

    Ví dụ request:
    ```json
    {
        "ticker": "FPT",
        "question": "Hãy phân tích toàn diện mã FPT",
        "max_rounds": 3
    }
    ```
    """
    try:
        # Forward to agent orchestrator với timeout dài hơn (2 phút)
        response = await http_client.post(
            "http://agent-orchestrator:8001/debate",
            json=request.dict(),
            timeout=None  # Không giới hạn để tiện debug các phiên debate dài
        )

        if response.status_code != 200:
            raise HTTPException(status_code=response.status_code, detail=response.text)

        return response.json()

    except httpx.TimeoutException:
        logger.error("❌ Debate timeout - quá 2 phút")
        raise HTTPException(status_code=504, detail="Debate timeout - vui lòng thử lại với max_rounds nhỏ hơn")
    except httpx.RequestError as e:
        logger.error(f"❌ Request error: {e}")
        raise HTTPException(status_code=503, detail="Agent orchestrator unavailable")
    except Exception as e:
        logger.error(f"❌ Debate error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/task/{task_id}")
async def get_task_status(task_id: str):
    """Get task status through agent orchestrator"""
    try:
        response = await http_client.get(
            f"http://agent-orchestrator:8001/task/{task_id}"
        )

        if response.status_code == 404:
            raise HTTPException(status_code=404, detail="Task not found")
        elif response.status_code != 200:
            raise HTTPException(status_code=response.status_code, detail=response.text)

        return response.json()

    except httpx.RequestError as e:
        logger.error(f"❌ Request error: {e}")
        raise HTTPException(status_code=503, detail="Agent orchestrator unavailable")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Get task status error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/tasks")
async def list_tasks(limit: int = 10, status: Optional[str] = None):
    """List tasks through agent orchestrator"""
    try:
        params = {"limit": limit}
        if status:
            params["status"] = status

        response = await http_client.get(
            "http://agent-orchestrator:8001/tasks", params=params
        )

        if response.status_code != 200:
            raise HTTPException(status_code=response.status_code, detail=response.text)

        return response.json()

    except httpx.RequestError as e:
        logger.error(f"❌ Request error: {e}")
        raise HTTPException(status_code=503, detail="Agent orchestrator unavailable")
    except Exception as e:
        logger.error(f"❌ List tasks error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/news/collect")
async def collect_news(force: bool = False):
    """Trigger news collection"""
    try:
        response = await http_client.post(
            "http://news-collector:8002/collect", json={"force": force}
        )

        if response.status_code != 200:
            raise HTTPException(status_code=response.status_code, detail=response.text)

        return response.json()

    except httpx.RequestError as e:
        logger.error(f"❌ Request error: {e}")
        raise HTTPException(status_code=503, detail="News collector unavailable")
    except Exception as e:
        logger.error(f"❌ News collection error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/news/status")
async def get_news_status():
    """Get news collector status"""
    try:
        response = await http_client.get("http://news-collector:8002/status")

        if response.status_code != 200:
            raise HTTPException(status_code=response.status_code, detail=response.text)

        return response.json()

    except httpx.RequestError as e:
        logger.error(f"❌ Request error: {e}")
        raise HTTPException(status_code=503, detail="News collector unavailable")
    except Exception as e:
        logger.error(f"❌ Get news status error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/stats")
async def get_system_stats():
    """Get system-wide statistics"""
    try:
        # Get stats from all services
        stats = {}

        # Agent orchestrator stats
        try:
            response = await http_client.get("http://agent-orchestrator:8001/stats")
            if response.status_code == 200:
                stats["agent_orchestrator"] = response.json()
        except:
            stats["agent_orchestrator"] = {"error": "unavailable"}

        # News collector stats
        try:
            response = await http_client.get("http://news-collector:8002/stats")
            if response.status_code == 200:
                stats["news_collector"] = response.json()
        except:
            stats["news_collector"] = {"error": "unavailable"}

        # Database stats
        try:
            with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
                # Total records
                cursor.execute("SELECT COUNT(*) as total FROM analysis_tasks")
                total_tasks = cursor.fetchone()["total"]

                cursor.execute("SELECT COUNT(*) as total FROM news_collection_logs")
                total_news = cursor.fetchone()["total"]

                stats["database"] = {
                    "total_analysis_tasks": total_tasks,
                    "total_news_collections": total_news,
                }
        except:
            stats["database"] = {"error": "unavailable"}

        return {"timestamp": datetime.now().isoformat(), "stats": stats}

    except Exception as e:
        logger.error(f"❌ Get system stats error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/ask", response_model=QuestionResponse)
async def ask_question(request: QuestionRequest):
    """
    Q&A endpoint: Trả lời câu hỏi của người dùng dựa trên dữ liệu đã thu thập

    Ví dụ câu hỏi:
    - "Giá hiện tại của FPT là bao nhiêu?"
    - "Tin tức gần đây về SAM như thế nào?"
    - "FPT có nên mua không?"
    - "So sánh giá của FPT và SAM"
    """
    try:
        import re

        from src.agents.tools import load_news_data, load_price_data
        from src.llm.client import llm_client

        question = request.question.strip()
        if not question:
            raise HTTPException(status_code=400, detail="Câu hỏi không được để trống")

        # 1. Phát hiện ticker từ câu hỏi hoặc từ request
        ticker = request.ticker
        if not ticker:
            # Tự động detect ticker từ câu hỏi
            ticker_pattern = r"\b([A-Z]{2,5})\b"
            matches = re.findall(ticker_pattern, question.upper())
            from src.settings import WATCHLIST

            for match in matches:
                if match in WATCHLIST:
                    ticker = match
                    break

        # 2. Thu thập dữ liệu liên quan
        context_data = {
            "question": question,
            "ticker": ticker,
            "price_data": None,
            "news_data": None,
            "price_stats": None,
        }

        if ticker:
            # Lấy dữ liệu giá
            try:
                price_df = load_price_data(ticker)
                if price_df is not None and not price_df.empty:
                    context_data["price_data"] = {
                        "current_price": float(price_df["Close"].iloc[-1]),
                        "latest_date": str(price_df.index[-1]),
                        "price_change_1d": float(
                            (price_df["Close"].iloc[-1] - price_df["Close"].iloc[-2])
                            / price_df["Close"].iloc[-2]
                            * 100
                        )
                        if len(price_df) > 1
                        else 0.0,
                        "volume": int(price_df["Volume"].iloc[-1])
                        if "Volume" in price_df.columns
                        else 0,
                        "data_points": len(price_df),
                    }

                    # Tính price stats nếu có đủ dữ liệu
                    if len(price_df) >= 30:
                        from src.agents.tools import compute_price_stats

                        price_stats, _ = compute_price_stats(ticker)
                        if price_stats:
                            context_data["price_stats"] = {
                                "ann_return": price_stats.ann_return,
                                "ann_vol": price_stats.ann_vol,
                                "sharpe": price_stats.sharpe,
                                "max_drawdown": price_stats.max_drawdown,
                            }
            except Exception as e:
                logger.warning(f"Error loading price data for {ticker}: {e}")

            # Lấy tin tức gần đây
            try:
                news_items = load_news_data(ticker)
                if news_items:
                    # Lấy top 5 tin tức gần đây nhất
                    recent_news = sorted(
                        news_items, key=lambda x: x.get("published_ts", 0), reverse=True
                    )[:5]
                    context_data["news_data"] = [
                        {
                            "title": item.get("title", ""),
                            "summary": item.get("summary", ""),
                            "sentiment": item.get("sentiment", {}),
                            "published_at": item.get("published_at", ""),
                            "source": item.get("source", ""),
                        }
                        for item in recent_news
                    ]
            except Exception as e:
                logger.warning(f"Error loading news data for {ticker}: {e}")

        # 3. Tạo prompt cho LLM
        context_str = f"""
Câu hỏi của người dùng: {question}
"""

        if ticker:
            context_str += f"\nMã chứng khoán: {ticker}\n"

        if context_data["price_data"]:
            price = context_data["price_data"]
            context_str += f"""
Dữ liệu giá:
- Giá hiện tại: {price["current_price"]:,.0f} VND
- Ngày: {price["latest_date"]}
- Thay đổi 1 ngày: {price["price_change_1d"]:+.2f}%
- Khối lượng: {price["volume"]:,}
- Số điểm dữ liệu: {price["data_points"]}
"""

        if context_data["price_stats"]:
            stats = context_data["price_stats"]
            context_str += f"""
Thống kê giá:
- Lợi suất năm: {stats["ann_return"]:.2%}
- Độ biến động: {stats["ann_vol"]:.2%}
- Sharpe ratio: {stats["sharpe"]:.2f}
- Max drawdown: {stats["max_drawdown"]:.2%}
"""

        if context_data["news_data"]:
            context_str += "\nTin tức gần đây:\n"
            for i, news in enumerate(context_data["news_data"], 1):
                sentiment = news.get("sentiment", {})
                context_str += f"""
{i}. {news.get("title", "N/A")}
   - Tóm tắt: {news.get("summary", "N/A")}
   - Sentiment: {sentiment.get("label", "neu")} (score: {sentiment.get("score", 0.5):.2f})
   - Nguồn: {news.get("source", "N/A")}
   - Ngày: {news.get("published_at", "N/A")}
"""

        if not context_data["price_data"] and not context_data["news_data"]:
            context_str += "\nLưu ý: Không có dữ liệu về mã chứng khoán này hoặc mã không được chỉ định."

        # 4. Gọi LLM để tạo câu trả lời
        qa_prompt = f"""Bạn là một trợ lý tài chính chuyên nghiệp. Hãy trả lời câu hỏi của người dùng dựa trên dữ liệu được cung cấp.

{context_str}

Yêu cầu:
- Trả lời bằng tiếng Việt, tự nhiên và dễ hiểu
- Chỉ sử dụng dữ liệu được cung cấp, không bịa đặt
- Nếu không có dữ liệu, hãy nói rõ
- Đưa ra số liệu cụ thể khi có thể
- Giữ câu trả lời ngắn gọn (2-4 câu)
- QUAN TRỌNG: Chỉ trả về câu trả lời bằng text thuần túy, KHÔNG trả về JSON hoặc format đặc biệt

Câu trả lời:"""

        try:
            # Gọi LLM để tạo text response
            answer = await llm_client.generate_text(qa_prompt)

            # Clean up answer
            answer = answer.strip()
            if not answer or len(answer) < 10:
                answer = "Xin lỗi, tôi không thể tạo câu trả lời từ dữ liệu hiện có."

        except Exception as e:
            logger.error(f"Error calling LLM: {e}")
            # Fallback answer
            if context_data["price_data"]:
                price = context_data["price_data"]
                answer = f"Giá hiện tại của {ticker} là {price['current_price']:,.0f} VND (ngày {price['latest_date']})."
            else:
                answer = (
                    "Xin lỗi, tôi không thể truy cập dữ liệu để trả lời câu hỏi này."
                )

        # 5. Tính confidence dựa trên dữ liệu có sẵn
        confidence = 0.5  # Base confidence
        if context_data["price_data"]:
            confidence += 0.3
        if context_data["news_data"]:
            confidence += 0.2
        if context_data["price_stats"]:
            confidence += 0.1
        confidence = min(confidence, 1.0)

        # 6. Tạo sources list
        sources = []
        if context_data["price_data"]:
            sources.append(
                {
                    "type": "price",
                    "ticker": ticker,
                    "date": context_data["price_data"]["latest_date"],
                }
            )
        if context_data["news_data"]:
            sources.append(
                {
                    "type": "news",
                    "ticker": ticker,
                    "count": len(context_data["news_data"]),
                }
            )

        return QuestionResponse(
            answer=answer,
            ticker=ticker,
            sources=sources,
            confidence=round(confidence, 2),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Q&A error: {e}")
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Lỗi khi xử lý câu hỏi: {str(e)}")


@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "AutoGen Alpha Agents API",
        "version": "1.0.0",
        "timestamp": datetime.now().isoformat(),
        "endpoints": {
            "health": "/health",
            "debate": "/debate ⭐ TEST FULL MULTI-ROUND DEBATE",
            "analyze": "/analyze (background task)",
            "ask": "/ask (Q&A đơn giản)",
            "tasks": "/tasks",
            "news": "/news/collect",
            "stats": "/stats",
        },
    }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
