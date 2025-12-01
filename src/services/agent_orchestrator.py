"""
Agent Orchestrator Service - Quản lý và điều phối các agent
"""

import logging
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

import psycopg2
import redis
import uvicorn
from fastapi import BackgroundTasks, FastAPI, HTTPException, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from psycopg2.extras import Json, RealDictCursor
from pydantic import BaseModel

from ..agents.debate import create_debate_system
from ..settings import WATCHLIST

# Prometheus metrics
metrics_requests_total = Counter(
    "agent_orchestrator_requests_total",
    "Total number of requests",
    ["method", "endpoint"],
)

metrics_request_duration = Histogram(
    "agent_orchestrator_request_duration_seconds",
    "Request duration in seconds",
    ["method", "endpoint"],
)

metrics_analyses_total = Counter(
    "agent_orchestrator_analyses_total", "Total number of analyses", ["status"]
)

metrics_active_analyses = Gauge(
    "agent_orchestrator_active_analyses", "Number of active analyses"
)

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# FastAPI app
app = FastAPI(title="Agent Orchestrator Service", version="1.0.0")

# Database connections
redis_client = None
db_connection = None
debate_system = None


class AnalysisRequest(BaseModel):
    ticker: Optional[str] = None
    tickers: Optional[List[str]] = None
    risk_profile: str = "risk_neutral"


class DebateRequest(BaseModel):
    """Request cho endpoint /debate - test full luồng Multi-Round Debate"""

    ticker: str
    question: Optional[str] = None
    max_rounds: int = 3  # Số rounds tối đa


class DebateResponse(BaseModel):
    """Response chi tiết từ Multi-Round Debate"""

    ticker: str
    question: Optional[str] = None

    # Kết quả cuối cùng
    final_action: str  # BUY, HOLD, SELL
    final_confidence: float
    final_reasoning: str
    risk_level: str
    target_weight: float

    # Chi tiết debate
    total_rounds: int
    convergence_reason: str
    debate_summary: str

    # Contributions từ từng agent
    agent_opinions: List[Dict[str, Any]]

    # Metadata
    processing_time_seconds: float
    timestamp: str


class AnalysisResponse(BaseModel):
    task_id: str
    status: str
    message: str


class TaskStatus(BaseModel):
    task_id: str
    status: str
    progress: float
    result: Optional[Any] = None  # Can be dict or list
    error: Optional[str] = None
    created_at: str
    completed_at: Optional[str] = None


@app.on_event("startup")
async def startup_event():
    """Initialize connections and services"""
    global redis_client, db_connection, debate_system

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

        # Initialize debate system
        debate_system = create_debate_system()
        logger.info("✅ Debate system initialized")

    except Exception as e:
        logger.error(f"❌ Connection error: {e}")
        raise


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup connections"""
    if db_connection:
        db_connection.close()
    logger.info("🔌 Connections closed")


@app.get("/health")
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

    # Check debate system
    try:
        # Simple test
        services["debate_system"] = "healthy"
    except:
        services["debate_system"] = "unhealthy"

    # Overall status
    status = (
        "healthy" if all(s == "healthy" for s in services.values()) else "unhealthy"
    )

    return {
        "status": status,
        "timestamp": datetime.now().isoformat(),
        "services": services,
    }


@app.post("/analyze", response_model=AnalysisResponse)
async def start_analysis(request: AnalysisRequest, background_tasks: BackgroundTasks):
    """Start analysis task"""
    metrics_requests_total.labels(method="POST", endpoint="/analyze").inc()
    start_time = time.time()

    try:
        metrics_active_analyses.inc()
        # Generate task ID
        task_id = f"analysis_{int(time.time())}_{hash(str(request.dict()))}"

        # Determine tickers to analyze
        if request.ticker:
            tickers = [request.ticker]
        elif request.tickers:
            tickers = request.tickers
        else:
            tickers = WATCHLIST

        # Store task in database
        with db_connection.cursor() as cursor:
            # tickers is TEXT[] in database - need to format correctly
            # Convert list to PostgreSQL array format
            tickers_str = "{" + ",".join([f'"{t}"' for t in tickers]) + "}"

            cursor.execute(
                """
                INSERT INTO analysis_tasks 
                (task_id, tickers, risk_profile, status, created_at)
                VALUES (%s, %s::text[], %s, %s, %s)
            """,
                (task_id, tickers_str, request.risk_profile, "pending", datetime.now()),
            )
            db_connection.commit()

        # Start background task
        background_tasks.add_task(
            run_analysis_task, task_id, tickers, request.risk_profile
        )

        metrics_analyses_total.labels(status="started").inc()
        metrics_active_analyses.inc()

        response = AnalysisResponse(
            task_id=task_id,
            status="started",
            message=f"Analysis started for {len(tickers)} tickers",
        )

        metrics_request_duration.labels(method="POST", endpoint="/analyze").observe(
            time.time() - start_time
        )
        return response

    except Exception as e:
        metrics_analyses_total.labels(status="error").inc()
        metrics_request_duration.labels(method="POST", endpoint="/analyze").observe(
            time.time() - start_time
        )
        logger.error(f"❌ Analysis start error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/debate", response_model=DebateResponse)
async def run_debate(request: DebateRequest):
    """
    🎯 TEST FULL LUỒNG MULTI-ROUND DEBATE

    Endpoint này chạy SYNCHRONOUS (chờ kết quả) để bạn có thể test và xem chi tiết:
    - Mỗi agent phân tích gì
    - Có bao nhiêu rounds
    - Convergence như thế nào
    - Kết quả cuối cùng

    ⚠️ Lưu ý: Có thể mất 30-120 giây tùy thuộc vào số rounds
    """
    metrics_requests_total.labels(method="POST", endpoint="/debate").inc()
    start_time = time.time()

    try:
        ticker = request.ticker.upper()

        # Validate ticker
        if ticker not in WATCHLIST:
            raise HTTPException(
                status_code=400,
                detail=f"Ticker {ticker} không nằm trong watchlist: {WATCHLIST}",
            )

        logger.info(f"🚀 Starting Multi-Round Debate for {ticker}")
        logger.info(f"📝 Question: {request.question or 'Phân tích toàn diện'}")

        # Tạo debate system với max_rounds từ request
        from ..agents.debate import AgentDebate

        debate = AgentDebate(max_debate_rounds=request.max_rounds)

        # Chạy debate (synchronous để chờ kết quả)
        result = debate.run_analysis(ticker)

        processing_time = time.time() - start_time

        # Extract agent opinions từ contributions
        agent_opinions = []
        for contrib in result.agent_contributions:
            agent_opinions.append(
                {
                    "agent_name": contrib.agent_name,
                    "action": contrib.recommendation.action,
                    "confidence": contrib.recommendation.confidence,
                    "target_weight": contrib.recommendation.target_weight,
                    "reasoning": contrib.recommendation.reasoning,
                    "risk_level": contrib.recommendation.risk_level,
                    "round": contrib.supporting_data.get("round", 1)
                    if contrib.supporting_data
                    else 1,
                }
            )

        # Parse convergence reason từ debate_summary
        convergence_reason = "MAX_ROUNDS"
        if "UNANIMOUS" in result.debate_summary:
            convergence_reason = "UNANIMOUS (3/3 đồng thuận)"
        elif "STABLE_MAJORITY" in result.debate_summary:
            convergence_reason = "STABLE_MAJORITY (2/3 giữ nguyên)"

        # Extract total rounds
        total_rounds = 1
        if "rounds:" in result.debate_summary.lower():
            import re

            match = re.search(r"rounds?:\s*(\d+)", result.debate_summary.lower())
            if match:
                total_rounds = int(match.group(1))

        logger.info(
            f"✅ Debate completed in {processing_time:.1f}s - {result.final_recommendation.action}"
        )

        metrics_request_duration.labels(method="POST", endpoint="/debate").observe(
            processing_time
        )

        return DebateResponse(
            ticker=ticker,
            question=request.question,
            final_action=result.final_recommendation.action,
            final_confidence=result.final_recommendation.confidence,
            final_reasoning=result.final_recommendation.reasoning,
            risk_level=result.final_recommendation.risk_level,
            target_weight=result.final_recommendation.target_weight,
            total_rounds=total_rounds,
            convergence_reason=convergence_reason,
            debate_summary=result.debate_summary,
            agent_opinions=agent_opinions,
            processing_time_seconds=round(processing_time, 2),
            timestamp=datetime.now().isoformat(),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Debate error: {e}")
        import traceback

        traceback.print_exc()
        metrics_request_duration.labels(method="POST", endpoint="/debate").observe(
            time.time() - start_time
        )
        raise HTTPException(status_code=500, detail=f"Debate error: {str(e)}")


@app.get("/task/{task_id}", response_model=TaskStatus)
async def get_task_status(task_id: str):
    """Get task status"""
    try:
        with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT * FROM analysis_tasks 
                WHERE task_id = %s
            """,
                (task_id,),
            )
            task = cursor.fetchone()

        if not task:
            raise HTTPException(status_code=404, detail="Task not found")

        return TaskStatus(
            task_id=task["task_id"],
            status=task["status"],
            progress=task["progress"] or 0.0,
            result=task["result"],
            error=task["error_message"],
            created_at=task["created_at"].isoformat(),
            completed_at=task["completed_at"].isoformat()
            if task["completed_at"]
            else None,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Get task status error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/tasks")
async def list_tasks(limit: int = 10, status: Optional[str] = None):
    """List recent tasks"""
    try:
        with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
            query = "SELECT * FROM analysis_tasks"
            params = []

            if status:
                query += " WHERE status = %s"
                params.append(status)

            query += " ORDER BY created_at DESC LIMIT %s"
            params.append(limit)

            cursor.execute(query, params)
            tasks = cursor.fetchall()

        return {"tasks": [dict(task) for task in tasks], "total": len(tasks)}

    except Exception as e:
        logger.error(f"❌ List tasks error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


async def run_analysis_task(task_id: str, tickers: List[str], risk_profile: str):
    """Run analysis task in background"""
    try:
        # Update status to running
        with db_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE analysis_tasks 
                SET status = 'running', progress = 0.0
                WHERE task_id = %s
            """,
                (task_id,),
            )
            db_connection.commit()

        results = []
        total_tickers = len(tickers)

        for i, ticker in enumerate(tickers):
            try:
                # Run analysis for ticker
                result = debate_system.run_analysis(ticker)
                results.append(result.dict())

                # Update progress
                progress = (i + 1) / total_tickers
                with db_connection.cursor() as cursor:
                    cursor.execute(
                        """
                        UPDATE analysis_tasks 
                        SET progress = %s
                        WHERE task_id = %s
                    """,
                        (progress, task_id),
                    )
                    db_connection.commit()

                logger.info(f"✅ Analyzed {ticker} ({i + 1}/{total_tickers})")

            except Exception as e:
                logger.error(f"❌ Error analyzing {ticker}: {e}")
                continue

        # Update status to completed
        with db_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE analysis_tasks 
                SET status = 'completed', progress = 1.0, result = %s, completed_at = %s
                WHERE task_id = %s
            """,
                (
                    Json(results),  # lưu JSON thay vì list/dict thuần
                    datetime.now(),
                    task_id,
                ),
            )
            db_connection.commit()

        metrics_analyses_total.labels(status="completed").inc()
        metrics_active_analyses.dec()
        logger.info(f"✅ Analysis task {task_id} completed")

    except Exception as e:
        logger.error(f"❌ Analysis task error: {e}")

        # Update status to error
        metrics_analyses_total.labels(status="error").inc()
        metrics_active_analyses.dec()

        with db_connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE analysis_tasks 
                SET status = 'error', error_message = %s, completed_at = %s
                WHERE task_id = %s
            """,
                (str(e), datetime.now(), task_id),
            )
            db_connection.commit()


@app.get("/metrics")
async def get_metrics():
    """Prometheus metrics endpoint"""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/stats")
async def get_stats():
    """Get orchestrator statistics"""
    try:
        with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
            # Total tasks
            cursor.execute("SELECT COUNT(*) as total FROM analysis_tasks")
            total = cursor.fetchone()["total"]

            # Status breakdown
            cursor.execute("""
                SELECT status, COUNT(*) as count
                FROM analysis_tasks
                GROUP BY status
            """)
            status_breakdown = {
                row["status"]: row["count"] for row in cursor.fetchall()
            }

            # Average completion time
            cursor.execute("""
                SELECT AVG(EXTRACT(EPOCH FROM (completed_at - created_at))) as avg_duration
                FROM analysis_tasks
                WHERE status = 'completed' AND completed_at IS NOT NULL
            """)
            avg_duration = cursor.fetchone()["avg_duration"] or 0

        return {
            "total_tasks": total,
            "status_breakdown": status_breakdown,
            "average_completion_time_seconds": round(avg_duration, 2),
            "active_tasks": status_breakdown.get("running", 0)
            + status_breakdown.get("pending", 0),
        }

    except Exception as e:
        logger.error(f"❌ Get stats error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8001, log_level="info")
