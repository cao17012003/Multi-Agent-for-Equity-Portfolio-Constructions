"""
Real-time Web Dashboard for AutoGen Alpha Agents
"""

import asyncio
import json
import logging
from datetime import datetime
from typing import List, Optional

import httpx
import psycopg2
import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel


class TriggerAnalysisRequest(BaseModel):
    tickers: Optional[List[str]] = None


class ChatRequest(BaseModel):
    message: str
    ticker: str


# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="AutoGen Alpha Agents Dashboard", version="2.0.0")

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Connections
http_client = None
db_connection = None


# WebSocket connection manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast(self, message: str):
        for connection in self.active_connections:
            try:
                await connection.send_text(message)
            except:
                pass


manager = ConnectionManager()

# Templates
templates = Jinja2Templates(directory="templates")


@app.on_event("startup")
async def startup_event():
    """Initialize connections"""
    global http_client, db_connection

    try:
        # HTTP client for calling other services
        http_client = httpx.AsyncClient(timeout=30.0)
        logger.info("✅ HTTP client initialized")

        # PostgreSQL connection with autocommit to avoid transaction issues
        db_connection = psycopg2.connect(
            host="postgres",
            port=5432,
            database="autogen_db",
            user="autogen_user",
            password="autogen_pass",
        )
        db_connection.autocommit = (
            True  # Enable autocommit to avoid transaction abort issues
        )
        
        # Initialize chat_history table
        with db_connection.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS chat_history (
                    id SERIAL PRIMARY KEY,
                    user_message TEXT NOT NULL,
                    bot_response JSONB NOT NULL,
                    ticker VARCHAR(10),
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_chat_timestamp ON chat_history(timestamp DESC);
            """)
            
        logger.info("✅ PostgreSQL connected and chat_history initialized")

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


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    """Main dashboard page"""
    return templates.TemplateResponse("dashboard.html", {"request": request})


@app.get("/chatbot", response_class=HTMLResponse)
async def chatbot_page(request: Request):
    """Chatbot page"""
    return templates.TemplateResponse("chatbot.html", {"request": request})


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "dashboard"}


@app.post("/api/trigger-analysis")
async def trigger_analysis(request: Optional[TriggerAnalysisRequest] = None):
    """Trigger analysis if no completed analyses exist"""
    try:
        # Check if we have completed analyses
        with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("""
                SELECT COUNT(*) as count FROM analysis_tasks
                WHERE status = 'completed' AND result IS NOT NULL
            """)
            completed_count = cursor.fetchone()["count"] or 0

        # If no completed analyses, trigger new analysis
        if completed_count == 0:
            analysis_tickers = (
                request.tickers if request and request.tickers else None
            ) or ["FPT", "SAM", "ELC"]  # Default watchlist (pure tech)

            try:
                response = await http_client.post(
                    "http://agent-orchestrator:8001/analyze",
                    json={"tickers": analysis_tickers, "risk_profile": "risk_neutral"},
                    timeout=30.0,
                )

                if response.status_code == 200:
                    task_data = response.json()
                    return {
                        "message": f"Analysis triggered for {len(analysis_tickers)} tickers",
                        "task_id": task_data.get("task_id"),
                        "status": "started",
                    }
                else:
                    return {
                        "message": "Failed to trigger analysis",
                        "error": response.text,
                    }
            except Exception as e:
                logger.error(f"Error triggering analysis: {e}")
                return {"message": "Failed to trigger analysis", "error": str(e)}
        else:
            return {
                "message": f"Already have {completed_count} completed analyses",
                "skip": True,
            }

    except Exception as e:
        logger.error(f"Error in trigger analysis: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time updates"""
    await manager.connect(websocket)
    try:
        while True:
            # Keep connection alive
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)


@app.get("/api/status")
async def get_system_status():
    """Get current system status from real services"""
    try:
        services = {}
        active_analyses = 0
        total_analyses_today = 0

        # Check API Gateway
        try:
            response = await http_client.get("http://api-gateway:8000/health")
            if response.status_code == 200:
                services["api_gateway"] = "healthy"
            else:
                services["api_gateway"] = "unhealthy"
        except:
            services["api_gateway"] = "unhealthy"

        # Check Agent Orchestrator
        try:
            response = await http_client.get("http://agent-orchestrator:8001/health")
            if response.status_code == 200:
                data = response.json()
                services["agent_orchestrator"] = data.get("status", "unknown")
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

        # Check Price Fetcher
        try:
            response = await http_client.get("http://price-fetcher:8003/health")
            if response.status_code == 200:
                services["price_fetcher"] = "healthy"
            else:
                services["price_fetcher"] = "unhealthy"
        except:
            services["price_fetcher"] = "unhealthy"

        # Check Database with rollback on error
        try:
            with db_connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                services["database"] = "healthy"
        except Exception as e:
            logger.error(f"Database health check error: {e}")
            services["database"] = "unhealthy"
            # Rollback if autocommit is off
            try:
                db_connection.rollback()
            except:
                pass

        # Get real stats from database with rollback on error
        try:
            with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
                # Active analyses (running + pending)
                cursor.execute("""
                    SELECT COUNT(*) as count FROM analysis_tasks
                    WHERE status IN ('running', 'pending')
                """)
                active_analyses = cursor.fetchone()["count"] or 0

                # Total analyses today
                cursor.execute("""
                    SELECT COUNT(*) as count FROM analysis_tasks
                    WHERE DATE(created_at) = CURRENT_DATE
                """)
                total_analyses_today = cursor.fetchone()["count"] or 0
        except Exception as e:
            logger.error(f"Error getting stats: {e}")
            try:
                db_connection.rollback()
            except:
                pass

        # Get system load from agent orchestrator stats
        system_load = 0.0
        try:
            response = await http_client.get("http://agent-orchestrator:8001/stats")
            if response.status_code == 200:
                stats = response.json()
                # Calculate load based on active vs total tasks
                total_tasks = stats.get("total_tasks", 0)
                active_tasks = stats.get("active_tasks", 0)
                if total_tasks > 0:
                    system_load = min(active_tasks / max(total_tasks, 1), 1.0)
        except:
            pass

        return {
            "timestamp": datetime.now().isoformat(),
            "services": services,
            "active_analyses": active_analyses,
            "total_analyses_today": total_analyses_today,
            "system_load": round(system_load, 2),
        }

    except Exception as e:
        logger.error(f"Error getting system status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/price-chart/{ticker}")
async def get_price_chart(ticker: str, days: int = 365):
    """Lấy dữ liệu giá cho biểu đồ từ price-fetcher service"""
    try:
        ticker = ticker.upper()

        # Call price-fetcher service
        response = await http_client.get(
            f"http://price-fetcher:8003/price-chart/{ticker}",
            params={"days": days},
            timeout=30.0,
        )

        if response.status_code == 200:
            return response.json()
        else:
            raise HTTPException(
                status_code=response.status_code,
                detail=f"Price fetcher error: {response.text}",
            )

    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Price fetcher timeout")
    except Exception as e:
        logger.error(f"❌ Error getting price chart for {ticker}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/analyses")
async def get_recent_analyses(limit: int = 10, auto_trigger: bool = False):
    """Get recent analysis results from database - CHỈ DỮ LIỆU THỰC"""
    try:
        analyses = []

        with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
            # Get recent completed analyses
            cursor.execute(
                """
                SELECT task_id, tickers, result, created_at, completed_at
                FROM analysis_tasks
                WHERE status = 'completed' AND result IS NOT NULL
                ORDER BY completed_at DESC
                LIMIT %s
            """,
                (limit,),
            )

            tasks = cursor.fetchall()

            # If no completed analyses and auto_trigger enabled, trigger analysis
            if len(tasks) == 0 and auto_trigger:
                try:
                    await http_client.post(
                        "http://agent-orchestrator:8001/analyze",
                        json={
                            "tickers": ["FPT", "SAM"],
                            "risk_profile": "risk_neutral",
                        },
                        timeout=5.0,
                    )
                except:
                    pass  # Don't fail if trigger fails

            for task in tasks:
                try:
                    # Parse result (JSON format)
                    result_data = task["result"]
                    if isinstance(result_data, str):
                        result_data = json.loads(result_data)
                    elif result_data is None:
                        continue

                    # Extract individual ticker analyses from agent result structure
                    if isinstance(result_data, list):
                        for item in result_data:
                            if isinstance(item, dict):
                                # Get final_recommendation from agent result
                                final_rec = item.get("final_recommendation", {})
                                if not isinstance(final_rec, dict):
                                    final_rec = {}

                                # Extract data from final_recommendation (dữ liệu THỰC từ agents)
                                action = final_rec.get(
                                    "action", item.get("action", "HOLD")
                                )
                                confidence = final_rec.get(
                                    "confidence",
                                    item.get(
                                        "confidence_score", item.get("confidence", 0.5)
                                    ),
                                )
                                reasoning = final_rec.get(
                                    "reasoning", item.get("debate_summary", "")
                                )

                                # Get supporting data for price change
                                supporting_data = {}
                                if isinstance(item.get("agent_contributions"), list):
                                    for contrib in item.get("agent_contributions", []):
                                        if isinstance(contrib, dict) and contrib.get(
                                            "supporting_data"
                                        ):
                                            supporting_data = contrib.get(
                                                "supporting_data", {}
                                            )
                                            break

                                # Calculate price change if we have current_price
                                price_change = 0.0
                                if "current_price" in supporting_data:
                                    current_price = supporting_data.get(
                                        "current_price", 0
                                    )
                                    # You might want to compare with previous price here
                                    # For now, just return 0 or calculate from available data

                                analyses.append(
                                    {
                                        "ticker": item.get("ticker", "UNKNOWN"),
                                        "action": action,
                                        "confidence": confidence,
                                        "timestamp": task["completed_at"].isoformat()
                                        if task["completed_at"]
                                        else task["created_at"].isoformat(),
                                        "price_change": price_change,
                                        "reasoning": reasoning,
                                        "target_weight": final_rec.get(
                                            "target_weight", 0.0
                                        ),
                                        "risk_level": final_rec.get(
                                            "risk_level", "MEDIUM"
                                        ),
                                        "debate_history": item.get("debate_history", []),
                                    }
                                )
                    elif isinstance(result_data, dict):
                        # Single analysis result
                        final_rec = result_data.get("final_recommendation", {})
                        analyses.append(
                            {
                                "ticker": result_data.get("ticker", "UNKNOWN"),
                                "action": final_rec.get(
                                    "action", result_data.get("action", "HOLD")
                                ),
                                "confidence": final_rec.get(
                                    "confidence", result_data.get("confidence", 0.5)
                                ),
                                "timestamp": task["completed_at"].isoformat()
                                if task["completed_at"]
                                else task["created_at"].isoformat(),
                                "price_change": 0.0,
                                "reasoning": final_rec.get(
                                    "reasoning", result_data.get("debate_summary", "")
                                ),
                                "debate_history": result_data.get("debate_history", []),
                            }
                        )

                except Exception as e:
                    logger.error(
                        f"Error parsing result for task {task['task_id']}: {e}"
                    )
                    continue

        # Sort by timestamp descending
        analyses.sort(key=lambda x: x["timestamp"], reverse=True)

        # CHỈ TRẢ VỀ DỮ LIỆU THỰC - KHÔNG CÓ MOCK DATA
        return {"analyses": analyses[:limit]}

    except Exception as e:
        logger.error(f"Error getting analyses: {e}")
        try:
            db_connection.rollback()
        except:
            pass
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/portfolio")
async def get_portfolio_status():
    """Get current portfolio status from database"""
    try:
        # Try to get portfolio from auth-service first (if user positions exist)
        positions = []
        total_value = 0.0

        try:
            # Check if we have user positions in database
            with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
                # Try to get from user_positions table if exists
                try:
                    cursor.execute("""
                        SELECT ticker, shares, avg_price
                        FROM user_positions
                        ORDER BY ticker
                    """)
                    db_positions = cursor.fetchall()

                    # Get current prices from price fetcher
                    for pos in db_positions:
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
                            {
                                "ticker": pos["ticker"],
                                "weight": 0.0,  # Will calculate after total_value
                                "value": value,
                                "shares": shares,
                                "change": change,
                                "change_pct": change_pct,
                            }
                        )
                        total_value += value

                    # Calculate weights
                    if total_value > 0:
                        for pos in positions:
                            pos["weight"] = pos["value"] / total_value

                except Exception as e:
                    # Table might not exist, that's okay - rollback transaction
                    logger.debug(f"User positions table not found: {e}")
                    try:
                        db_connection.rollback()
                    except:
                        pass
                    pass
        except Exception as e:
            logger.error(f"Error getting portfolio: {e}")
            try:
                db_connection.rollback()
            except:
                pass

        # CHỈ TRẢ VỀ DỮ LIỆU THỰC - KHÔNG SIMULATE
        # Nếu không có user positions, trả về empty portfolio

        # Calculate daily change
        total_change = sum(p.get("change", 0) for p in positions)
        daily_change_pct = (
            (total_change / (total_value - total_change) * 100)
            if (total_value - total_change) > 0
            else 0
        )

        return {
            "total_value": total_value,
            "daily_change": total_change,
            "daily_change_pct": round(daily_change_pct, 2),
            "positions": positions,  # Chỉ trả về positions thực từ database
        }

    except Exception as e:
        logger.error(f"Error getting portfolio status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/chat/analyze")
async def chat_analyze(request: ChatRequest):
    """Analyze ticker from chat request"""
    try:
        ticker = request.ticker.upper()
        logger.info(f"🤖 Chat request for ticker: {ticker}")

        # Call agent-orchestrator service instead of running locally
        # This ensures we use the service that has access to data volumes
        orchestrator_url = "http://agent-orchestrator:8001"

        # Start analysis task
        response = await http_client.post(
            f"{orchestrator_url}/analyze",
            json={"ticker": ticker, "risk_profile": "risk_neutral"},
            timeout=300.0,
        )

        if response.status_code != 200:
            raise HTTPException(
                status_code=response.status_code,
                detail=f"Agent orchestrator error: {response.text}",
            )

        task_data = response.json()
        task_id = task_data.get("task_id")
        logger.info(f"📋 Task started: {task_id}")

        # Poll for task completion (wait up to 300 seconds)
        max_attempts = 300
        for attempt in range(max_attempts):
            await asyncio.sleep(1)

            status_response = await http_client.get(
                f"{orchestrator_url}/task/{task_id}", timeout=10.0
            )

            if status_response.status_code == 200:
                task_status = status_response.json()
                status = task_status.get("status")

                if status == "completed":
                    result = task_status.get("result")
                    if result and isinstance(result, list) and len(result) > 0:
                        # Return first result (single ticker analysis)
                        logger.info(f"✅ Analysis completed for {ticker}")
        # Save to chat history
        try:
            with db_connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO chat_history (user_message, bot_response, ticker)
                    VALUES (%s, %s, %s)
                    """,
                    (request.message, json.dumps(result[0]), ticker)
                )
        except Exception as e:
            logger.error(f"Error saving chat history: {e}")

        return result[0]

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Error in chat analyze: {e}")
        import traceback

        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/chat/history")
async def get_chat_history(limit: int = 50):
    """Get chat history"""
    try:
        with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT user_message, bot_response, ticker, timestamp
                FROM chat_history
                ORDER BY timestamp ASC
                LIMIT %s
                """,
                (limit,)
            )
            history = cursor.fetchall()
            
            # Format history
            formatted_history = []
            for item in history:
                formatted_history.append({
                    "user_message": item["user_message"],
                    "bot_response": item["bot_response"], # Already JSONB, psycopg2 handles it
                    "ticker": item["ticker"],
                    "timestamp": item["timestamp"].isoformat()
                })
                
            return {"history": formatted_history}
            
    except Exception as e:
        logger.error(f"Error getting chat history: {e}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8006)
