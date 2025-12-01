"""
Mobile App Backend API
"""

import json
import logging
from datetime import datetime
from typing import List, Optional

import httpx
import psycopg2
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="AutoGen Alpha Agents Mobile API", version="1.0.0")

# Connections
http_client = None
db_connection = None


@app.on_event("startup")
async def startup_event():
    """Initialize connections"""
    global http_client, db_connection

    try:
        http_client = httpx.AsyncClient(timeout=30.0)
        logger.info("✅ HTTP client initialized")

        db_connection = psycopg2.connect(
            host="postgres",
            port=5432,
            database="autogen_db",
            user="autogen_user",
            password="autogen_pass",
        )
        logger.info("✅ PostgreSQL connected")
    except Exception as e:
        logger.error(f"❌ Connection error: {e}")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup connections"""
    if http_client:
        await http_client.aclose()
    if db_connection:
        db_connection.close()
    logger.info("🔌 Connections closed")


# CORS for mobile app
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure properly for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Pydantic models for mobile API
class MobileAnalysisRequest(BaseModel):
    ticker: str
    analysis_type: str = "full"  # full, quick, sentiment_only


class MobileAnalysisResponse(BaseModel):
    ticker: str
    recommendation: str
    confidence: float
    price_target: Optional[float] = None
    risk_level: str
    summary: str
    timestamp: datetime


class MobilePortfolioItem(BaseModel):
    ticker: str
    shares: int
    avg_price: float
    current_price: float
    value: float
    change: float
    change_pct: float


class MobilePortfolioResponse(BaseModel):
    total_value: float
    total_change: float
    total_change_pct: float
    positions: List[MobilePortfolioItem]


class MobileAlertRequest(BaseModel):
    ticker: str
    alert_type: str  # price_above, price_below, volume_spike, news_alert
    threshold: float
    is_active: bool = True


class MobileAlertResponse(BaseModel):
    alert_id: str
    ticker: str
    alert_type: str
    threshold: float
    current_value: float
    is_triggered: bool
    created_at: datetime


# Mobile-specific endpoints
@app.post("/mobile/analyze", response_model=MobileAnalysisResponse)
async def mobile_analyze(request: MobileAnalysisRequest):
    """Mobile-optimized analysis endpoint - uses real agent"""
    try:
        # Call agent orchestrator to do real analysis
        response = await http_client.post(
            "http://agent-orchestrator:8001/analyze",
            json={"ticker": request.ticker, "risk_profile": "risk_neutral"},
        )

        if response.status_code != 200:
            raise HTTPException(
                status_code=response.status_code, detail="Analysis failed"
            )

        task_data = response.json()
        task_id = task_data.get("task_id")

        # Wait a bit for analysis to complete (or check status)
        import asyncio

        await asyncio.sleep(2)

        # Get task status
        status_response = await http_client.get(
            f"http://agent-orchestrator:8001/task/{task_id}"
        )

        if status_response.status_code == 200:
            task_status = status_response.json()

            # Extract analysis result
            result = task_status.get("result")
            if result and isinstance(result, list) and len(result) > 0:
                analysis = result[0]  # Get first result
                return MobileAnalysisResponse(
                    ticker=request.ticker,
                    recommendation=analysis.get("action", "HOLD"),
                    confidence=analysis.get("confidence", 0.5),
                    price_target=analysis.get("target_price"),
                    risk_level=analysis.get("risk_level", "MEDIUM"),
                    summary=analysis.get("reasoning", f"Analysis for {request.ticker}"),
                    timestamp=datetime.now(),
                )

        # If analysis not ready, return fallback
        return MobileAnalysisResponse(
            ticker=request.ticker,
            recommendation="HOLD",
            confidence=0.5,
            price_target=None,
            risk_level="MEDIUM",
            summary=f"Analysis in progress for {request.ticker}",
            timestamp=datetime.now(),
        )

    except Exception as e:
        logger.error(f"Error in mobile analyze: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/mobile/portfolio", response_model=MobilePortfolioResponse)
async def mobile_portfolio():
    """Get mobile portfolio view - uses real data from database"""
    try:
        positions = []

        # Try to get from user_positions table
        try:
            with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute("""
                    SELECT ticker, shares, avg_price
                    FROM user_positions
                    ORDER BY ticker
                """)
                db_positions = cursor.fetchall()

                for pos in db_positions:
                    # Get current price
                    try:
                        response = await http_client.get(
                            f"http://price-fetcher:8003/price/{pos['ticker']}"
                        )
                        if response.status_code == 200:
                            price_data = response.json()
                            current_price = price_data.get(
                                "last_price", pos["avg_price"]
                            )
                        else:
                            current_price = pos["avg_price"]
                    except:
                        current_price = pos["avg_price"]

                    shares = pos["shares"] or 0
                    avg_price = pos["avg_price"] or 0
                    value = shares * current_price
                    change = (current_price - avg_price) * shares
                    change_pct = (
                        ((current_price - avg_price) / avg_price * 100)
                        if avg_price > 0
                        else 0
                    )

                    positions.append(
                        MobilePortfolioItem(
                            ticker=pos["ticker"],
                            shares=shares,
                            avg_price=avg_price,
                            current_price=current_price,
                            value=value,
                            change=change,
                            change_pct=change_pct,
                        )
                    )
        except Exception as e:
            # Table might not exist
            logger.debug(f"User positions not found: {e}")
            pass

        total_value = sum(p.value for p in positions)
        total_change = sum(p.change for p in positions)
        total_change_pct = (
            (total_change / (total_value - total_change) * 100)
            if (total_value - total_change) > 0
            else 0
        )

        return MobilePortfolioResponse(
            total_value=total_value,
            total_change=total_change,
            total_change_pct=round(total_change_pct, 2),
            positions=positions,
        )

    except Exception as e:
        logger.error(f"Error getting mobile portfolio: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/mobile/alerts", response_model=MobileAlertResponse)
async def create_mobile_alert(request: MobileAlertRequest):
    """Create mobile alert"""
    try:
        alert_id = f"alert_{request.ticker}_{datetime.now().timestamp()}"

        # Lấy giá hiện tại thực từ price-fetcher
        current_value = 0.0
        try:
            price_response = await http_client.get(
                f"http://price-fetcher:8003/price-chart/{request.ticker}?days=1"
            )
            if price_response.status_code == 200:
                price_data = price_response.json()
                if price_data.get("data") and len(price_data["data"]) > 0:
                    current_value = price_data["data"][-1]["close"]
        except Exception as e:
            logger.warning(f"Could not fetch current price for alert: {e}")

        return MobileAlertResponse(
            alert_id=alert_id,
            ticker=request.ticker,
            alert_type=request.alert_type,
            threshold=request.threshold,
            current_value=current_value,  # Giá thực từ API
            is_triggered=False,
            created_at=datetime.now(),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/mobile/alerts")
async def get_mobile_alerts():
    """Get user's mobile alerts"""
    try:
        # Lấy alerts từ database (nếu có bảng mobile_alerts)
        alerts = []
        try:
            with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
                # Kiểm tra xem bảng có tồn tại không
                cursor.execute("""
                    SELECT EXISTS (
                        SELECT FROM information_schema.tables 
                        WHERE table_name = 'mobile_alerts'
                    )
                """)
                table_exists = cursor.fetchone()[0]

                if table_exists:
                    cursor.execute("""
                        SELECT alert_id, ticker, alert_type, threshold, created_at
                        FROM mobile_alerts
                        ORDER BY created_at DESC
                        LIMIT 50
                    """)
                    db_alerts = cursor.fetchall()

                    for alert_row in db_alerts:
                        # Lấy giá hiện tại thực từ price-fetcher
                        current_value = 0.0
                        try:
                            price_response = await http_client.get(
                                f"http://price-fetcher:8003/price-chart/{alert_row['ticker']}?days=1"
                            )
                            if price_response.status_code == 200:
                                price_data = price_response.json()
                                if (
                                    price_data.get("data")
                                    and len(price_data["data"]) > 0
                                ):
                                    current_value = price_data["data"][-1]["close"]
                        except Exception as e:
                            logger.warning(f"Could not fetch current price: {e}")

                        # Kiểm tra xem alert có triggered không
                        is_triggered = False
                        if (
                            alert_row["alert_type"] == "price_above"
                            and current_value >= alert_row["threshold"]
                        ):
                            is_triggered = True
                        elif (
                            alert_row["alert_type"] == "price_below"
                            and current_value <= alert_row["threshold"]
                        ):
                            is_triggered = True

                        alerts.append(
                            MobileAlertResponse(
                                alert_id=alert_row["alert_id"],
                                ticker=alert_row["ticker"],
                                alert_type=alert_row["alert_type"],
                                threshold=alert_row["threshold"],
                                current_value=current_value,
                                is_triggered=is_triggered,
                                created_at=alert_row["created_at"],
                            )
                        )
        except Exception as e:
            logger.debug(f"Could not fetch alerts from database: {e}")

        return {"alerts": alerts}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/mobile/watchlist")
async def get_mobile_watchlist():
    """Get mobile watchlist - uses real data from recent analyses"""
    try:
        watchlist = []

        # Get recent completed analyses
        try:
            with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute("""
                    SELECT result, completed_at
                    FROM analysis_tasks
                    WHERE status = 'completed' AND result IS NOT NULL
                    ORDER BY completed_at DESC
                    LIMIT 20
                """)
                tasks = cursor.fetchall()

                ticker_data = {}
                for task in tasks:
                    try:
                        result_data = task["result"]
                        if isinstance(result_data, str):
                            result_data = json.loads(result_data)

                        if isinstance(result_data, list):
                            for item in result_data:
                                ticker = item.get("ticker")
                                if ticker and ticker not in ticker_data:
                                    ticker_data[ticker] = item
                        elif isinstance(result_data, dict):
                            ticker = result_data.get("ticker")
                            if ticker and ticker not in ticker_data:
                                ticker_data[ticker] = result_data
                    except:
                        continue

                # Get current prices and build watchlist
                for ticker, data in list(ticker_data.items())[:20]:
                    try:
                        response = await http_client.get(
                            f"http://price-fetcher:8003/price/{ticker}"
                        )
                        if response.status_code == 200:
                            price_data = response.json()
                            current_price = price_data.get("last_price", 0)
                            # Calculate change if we have previous price
                            change = 0
                            change_pct = 0
                        else:
                            current_price = 0
                            change = 0
                            change_pct = 0
                    except:
                        current_price = 0
                        change = 0
                        change_pct = 0

                    watchlist.append(
                        {
                            "ticker": ticker,
                            "name": ticker,  # Could get from a mapping
                            "current_price": current_price,
                            "change": change,
                            "change_pct": change_pct,
                            "recommendation": data.get("action", "HOLD"),
                            "confidence": data.get("confidence", 0.5),
                        }
                    )
        except Exception as e:
            logger.error(f"Error getting watchlist: {e}")

        return {"watchlist": watchlist}

    except Exception as e:
        logger.error(f"Error getting mobile watchlist: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/mobile/news/{ticker}")
async def get_mobile_news(ticker: str):
    """Get mobile news for specific ticker - uses real news from database"""
    try:
        news = []

        # Get news from database
        try:
            with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    SELECT title, summary, sentiment, published_at, source_url
                    FROM news_items
                    WHERE ticker = %s OR title ILIKE %s
                    ORDER BY published_at DESC
                    LIMIT 10
                """,
                    (ticker, f"%{ticker}%"),
                )

                news_items = cursor.fetchall()

                for item in news_items:
                    news.append(
                        {
                            "title": item["title"],
                            "summary": item["summary"] or item["title"],
                            "sentiment": item.get("sentiment", "neutral"),
                            "published_at": item["published_at"].isoformat()
                            if item["published_at"]
                            else datetime.now().isoformat(),
                            "source": item.get("source_url", "Unknown"),
                        }
                    )
        except Exception as e:
            # Table might not exist
            logger.debug(f"News table not found: {e}")
            # Try to get from news collector
            try:
                response = await http_client.get(
                    f"http://news-collector:8002/news/{ticker}"
                )
                if response.status_code == 200:
                    news_data = response.json()
                    news = news_data.get("news", [])
            except:
                pass

        return {"news": news}

    except Exception as e:
        logger.error(f"Error getting mobile news: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/mobile/health")
async def mobile_health():
    """Mobile app health check"""
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "version": "1.0.0",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8007)
