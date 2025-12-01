"""
Periodic Analysis Scheduler Service
- Chạy phân tích định kỳ mỗi 3 giờ cho các ticker trong watchlist
- Lưu kết quả vào database để dashboard hiển thị
"""

import asyncio
import logging
import os
from datetime import timedelta
from typing import Any, Dict, List

import httpx
import psycopg2
import uvicorn
from fastapi import FastAPI, HTTPException
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel

from ..settings import WATCHLIST

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# FastAPI app
app = FastAPI(title="Periodic Analysis Scheduler", version="1.0.0")

# Connections
http_client: httpx.AsyncClient = None
db_connection = None

# Configuration
ANALYSIS_INTERVAL_HOURS = int(os.getenv("ANALYSIS_INTERVAL_HOURS", "24"))
AGENT_ORCHESTRATOR_URL = os.getenv(
    "AGENT_ORCHESTRATOR_URL", "http://agent-orchestrator:8001"
)


class HealthResponse(BaseModel):
    status: str
    last_run: str
    next_run: str
    tickers_analyzed: int


@app.on_event("startup")
async def startup_event():
    """Initialize connections"""
    global http_client, db_connection

    try:
        # HTTP client
        http_client = httpx.AsyncClient(timeout=300.0)  # 5 minutes timeout
        logger.info("✅ HTTP client initialized")

        # PostgreSQL connection
        db_connection = psycopg2.connect(
            host=os.getenv("DB_HOST", "postgres"),
            port=int(os.getenv("DB_PORT", "5432")),
            database=os.getenv("DB_NAME", "autogen_db"),
            user=os.getenv("DB_USER", "autogen_user"),
            password=os.getenv("DB_PASSWORD", "autogen_pass"),
        )
        db_connection.autocommit = True
        logger.info("✅ PostgreSQL connected")

        # Start background scheduler
        asyncio.create_task(periodic_analysis_loop())
        logger.info(
            f"✅ Periodic analysis scheduler started (interval: {ANALYSIS_INTERVAL_HOURS} hours)"
        )

    except Exception as e:
        logger.error(f"❌ Startup error: {e}")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup connections"""
    if http_client:
        await http_client.aclose()
    if db_connection:
        db_connection.close()
    logger.info("🔌 Connections closed")


async def run_analysis_for_tickers(tickers: List[str]) -> Dict[str, Any]:
    """Chạy phân tích cho danh sách tickers"""
    results = []
    success_count = 0
    failed_count = 0

    logger.info(f"🔄 Starting periodic analysis for {len(tickers)} tickers")

    for ticker in tickers:
        try:
            # Call agent orchestrator
            response = await http_client.post(
                f"{AGENT_ORCHESTRATOR_URL}/analyze",
                json={"ticker": ticker, "risk_profile": "risk_neutral"},
                timeout=300.0,
            )

            if response.status_code == 200:
                task_data = response.json()
                task_id = task_data.get("task_id")

                # Poll for completion (wait up to 5 minutes)
                max_attempts = 60
                completed = False

                for attempt in range(max_attempts):
                    await asyncio.sleep(5)  # Wait 5 seconds between polls

                    status_response = await http_client.get(
                        f"{AGENT_ORCHESTRATOR_URL}/task/{task_id}", timeout=10.0
                    )

                    if status_response.status_code == 200:
                        task_status = status_response.json()
                        status = task_status.get("status")

                        if status == "completed":
                            result = task_status.get("result")
                            if result:
                                results.append({"ticker": ticker, "result": result})
                                success_count += 1
                                logger.info(f"✅ Analysis completed for {ticker}")
                                completed = True
                                break
                        elif status == "error":
                            error_msg = task_status.get("error", "Unknown error")
                            logger.error(
                                f"❌ Analysis failed for {ticker}: {error_msg}"
                            )
                            failed_count += 1
                            completed = True
                            break

                if not completed:
                    logger.warning(f"⏱️ Analysis timeout for {ticker}")
                    failed_count += 1

            else:
                logger.error(
                    f"❌ Failed to start analysis for {ticker}: {response.status_code}"
                )
                failed_count += 1

        except Exception as e:
            logger.error(f"❌ Error analyzing {ticker}: {e}")
            failed_count += 1

    logger.info(
        f"📊 Periodic analysis complete: {success_count} success, {failed_count} failed"
    )

    return {
        "success_count": success_count,
        "failed_count": failed_count,
        "results": results,
    }


async def periodic_analysis_loop():
    """Vòng lặp chạy phân tích định kỳ"""
    while True:
        try:
            # Chờ đến interval
            await asyncio.sleep(ANALYSIS_INTERVAL_HOURS * 3600)

            # Chạy phân tích cho tất cả tickers trong watchlist
            analysis_result = await run_analysis_for_tickers(WATCHLIST)

            # Log kết quả
            logger.info(
                f"📈 Periodic analysis completed: {analysis_result['success_count']}/{len(WATCHLIST)} successful"
            )

        except Exception as e:
            logger.error(f"❌ Periodic analysis loop error: {e}")
            # Wait 1 hour before retry on error
            await asyncio.sleep(3600)


@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint"""
    try:
        # Get last run time from database
        last_run = None
        next_run = None
        tickers_analyzed = 0

        with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT MAX(completed_at) as last_run
                FROM analysis_tasks
                WHERE status = 'completed'
            """
            )
            result = cursor.fetchone()
            if result and result["last_run"]:
                last_run = result["last_run"].isoformat()
                next_run = (
                    result["last_run"] + timedelta(hours=ANALYSIS_INTERVAL_HOURS)
                ).isoformat()

            cursor.execute(
                """
                SELECT COUNT(DISTINCT tickers) as count
                FROM analysis_tasks
                WHERE status = 'completed'
                AND completed_at > NOW() - INTERVAL '24 hours'
            """
            )
            result = cursor.fetchone()
            tickers_analyzed = result["count"] if result else 0

        return HealthResponse(
            status="healthy",
            last_run=last_run or "Never",
            next_run=next_run or "Not scheduled",
            tickers_analyzed=tickers_analyzed,
        )

    except Exception as e:
        logger.error(f"❌ Health check error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/trigger-now")
async def trigger_analysis_now():
    """Trigger analysis ngay lập tức (manual)"""
    try:
        result = await run_analysis_for_tickers(WATCHLIST)
        return {
            "message": "Analysis triggered",
            "success_count": result["success_count"],
            "failed_count": result["failed_count"],
        }
    except Exception as e:
        logger.error(f"❌ Trigger error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8011)
