"""
News Collector Service - Chạy như một microservice
"""

import asyncio
import json
import logging
import time
from datetime import datetime
from typing import Dict

import psycopg2
import redis
import uvicorn
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi import Response as FastAPIResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

# Prometheus metrics
metrics_news_collections_total = Counter(
    "news_collector_collections_total", "Total number of news collections", ["status"]
)

metrics_news_collection_duration = Histogram(
    "news_collector_collection_duration_seconds", "News collection duration in seconds"
)

metrics_news_items_total = Counter(
    "news_collector_items_total",
    "Total number of news items collected",
    ["source", "status"],
)

metrics_news_items_by_ticker = Gauge(
    "news_collector_items_by_ticker", "Number of news items per ticker", ["ticker"]
)
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel

from ..news.collector import run_once, make_id
from ..settings import NEWS_CONFIG

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# FastAPI app
app = FastAPI(title="News Collector Service", version="1.0.0")

# Database connections
redis_client = None
db_connection = None


class HealthResponse(BaseModel):
    status: str
    timestamp: str
    services: Dict[str, str]


class CollectRequest(BaseModel):
    force: bool = False
    max_items: int = 100


@app.on_event("startup")
async def startup_event():
    """Initialize connections"""
    global redis_client, db_connection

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

    except Exception as e:
        logger.error(f"❌ Connection error: {e}")
        raise

    # Auto-migration for news_collection_logs table
    try:
        with db_connection.cursor() as cursor:
            # Check existing columns
            cursor.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'news_collection_logs'
            """)
            existing_columns = {row[0] for row in cursor.fetchall()}
            
            # Add missing columns if needed
            if "timestamp" not in existing_columns:
                logger.info("🔄 Migrating news_collection_logs: Adding 'timestamp' column")
                cursor.execute("ALTER TABLE news_collection_logs ADD COLUMN IF NOT EXISTS timestamp TIMESTAMP WITH TIME ZONE DEFAULT NOW()")
            
            if "items_collected" not in existing_columns:
                logger.info("🔄 Migrating news_collection_logs: Adding 'items_collected' column")
                cursor.execute("ALTER TABLE news_collection_logs ADD COLUMN IF NOT EXISTS items_collected INT DEFAULT 0")
                
            if "duration_seconds" not in existing_columns:
                logger.info("🔄 Migrating news_collection_logs: Adding 'duration_seconds' column")
                cursor.execute("ALTER TABLE news_collection_logs ADD COLUMN IF NOT EXISTS duration_seconds FLOAT DEFAULT 0.0")
                
            if "status" not in existing_columns:
                logger.info("🔄 Migrating news_collection_logs: Adding 'status' column")
                cursor.execute("ALTER TABLE news_collection_logs ADD COLUMN IF NOT EXISTS status VARCHAR(50)")
                
            if "error_message" not in existing_columns:
                logger.info("🔄 Migrating news_collection_logs: Adding 'error_message' column")
                cursor.execute("ALTER TABLE news_collection_logs ADD COLUMN IF NOT EXISTS error_message TEXT")
                
            db_connection.commit()
            logger.info("✅ Database schema verified/migrated")
            
    except Exception as e:
        logger.error(f"❌ Migration error: {e}")
        # Don't raise, try to continue



@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup connections"""
    if db_connection:
        db_connection.close()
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

    # Overall status
    status = (
        "healthy" if all(s == "healthy" for s in services.values()) else "unhealthy"
    )

    return HealthResponse(
        status=status, timestamp=datetime.now().isoformat(), services=services
    )


@app.get("/metrics")
async def metrics():
    """Prometheus metrics endpoint."""
    return FastAPIResponse(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/collect")
async def collect_news(request: CollectRequest):
    """Collect news from RSS feeds"""
    try:
        # Check if already running
        if redis_client.get("news_collector_running"):
            if not request.force:
                # Log warning but don't crash with 500
                logger.warning("⚠️ News collection already running, skipping")
                raise HTTPException(
                    status_code=409, detail="News collection already running"
                )

        # Set running flag
        redis_client.setex("news_collector_running", 3600, "true")  # 1 hour timeout

        try:
            # Run collection (run_once() sẽ tự động ghi JSON files)
            start_time = time.time()
            # Use max_items from request to limit processing time
            results = run_once(limit=request.max_items if request.max_items > 0 else None)
            end_time = time.time()

            # Update metrics
            duration = end_time - start_time
            metrics_news_collection_duration.observe(duration)
            metrics_news_collections_total.labels(status="success").inc()

            # Count items by source
            source_counts = {}
            for item in results:
                source = item.get("source", "unknown")
                source_counts[source] = source_counts.get(source, 0) + 1
                metrics_news_items_total.labels(source=source, status="collected").inc()

            # Update items by ticker
            from ..settings import WATCHLIST

            for ticker in WATCHLIST:
                ticker_items = [
                    item for item in results if ticker in item.get("tickers", [])
                ]
                metrics_news_items_by_ticker.labels(ticker=ticker).set(len(ticker_items))

            # Verify JSON files were written
            from ..settings import NEWS_DIR, WATCHLIST

            json_files_written = 0
            for ticker in WATCHLIST:
                json_path = NEWS_DIR / f"{ticker}.json"
                if json_path.exists():
                    json_files_written += 1

            logger.info(
                f"✅ Verified {json_files_written}/{len(WATCHLIST)} JSON files written"
            )

            # 🚀 OPTIMIZED: Batch database operations (10-50x faster)
            items_stored = 0
            try:
                # Prepare batch data
                batch_data = []
                for item in results:
                    try:
                        # Parse published_at
                        published_at_str = item.get(
                            "published_at", datetime.now().isoformat()
                        )
                        try:
                            from dateutil import parser

                            published_at = parser.parse(published_at_str)
                        except Exception:
                            published_at = datetime.now()

                        published_ts = int(published_at.timestamp())

                        # Get tickers
                        tickers = item.get("tickers", [])
                        if not tickers or len(tickers) == 0:
                            continue  # Skip items without tickers

                        # Prepare data for each ticker
                        sentiment = item.get("sentiment", {})
                        for ticker in tickers:
                            news_id = f"{item.get('id', 'unknown')}_{ticker}"
                            batch_data.append(
                                (
                                    news_id,
                                    ticker,
                                    published_at,
                                    published_ts,
                                    item.get("source", "Unknown"),
                                    item.get("title", ""),
                                    item.get("url", ""),
                                    item.get("summary", ""),
                                    json.dumps(sentiment)
                                    if isinstance(sentiment, dict)
                                    else sentiment,
                                    item.get("category", "general"),
                                    sentiment.get("score", 0.5)
                                    if isinstance(sentiment, dict)
                                    else 0.5,
                                )
                            )
                    except Exception as e:
                        logger.error(
                            f"Error preparing news item {item.get('id', 'unknown')}: {e}"
                        )
                        continue

                # Batch insert with executemany (much faster than individual inserts)
                if batch_data:
                    with db_connection.cursor() as cursor:
                        BATCH_SIZE = 100
                        for i in range(0, len(batch_data), BATCH_SIZE):
                            batch = batch_data[i : i + BATCH_SIZE]
                            cursor.executemany(
                                """
                                INSERT INTO news_data
                                (news_id, ticker, published_at, published_ts, source, title, url, summary, sentiment, category, score_eff)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                                ON CONFLICT (news_id) DO UPDATE SET
                                    published_at = EXCLUDED.published_at,
                                    published_ts = EXCLUDED.published_ts,
                                    title = EXCLUDED.title,
                                    summary = EXCLUDED.summary,
                                    sentiment = EXCLUDED.sentiment,
                                    score_eff = EXCLUDED.score_eff,
                                    created_at = CURRENT_TIMESTAMP
                                """,
                                batch,
                            )
                            items_stored += len(batch)

                        db_connection.commit()
                        logger.info(
                            f"✅ Stored {items_stored} news items to database (batched)"
                        )
            except Exception as e:
                logger.error(f"❌ Error storing news to database: {e}")
                db_connection.rollback()

            # Store collection log in database
            with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    INSERT INTO news_collection_logs 
                    (timestamp, items_collected, duration_seconds, status)
                    VALUES (%s, %s, %s, %s)
                """,
                    (datetime.now(), len(results), end_time - start_time, "success"),
                )
                db_connection.commit()

            return {
                "status": "success",
                "items_collected": len(results),
                "duration_seconds": end_time - start_time,
                "timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            logger.error(f"❌ Collection error: {e}")

            # Log error
            try:
                with db_connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO news_collection_logs 
                        (timestamp, items_collected, duration_seconds, status, error_message)
                        VALUES (%s, %s, %s, %s, %s)
                    """,
                        (datetime.now(), 0, 0, "error", str(e)),
                    )
                    db_connection.commit()
            except Exception as db_err:
                logger.error(f"❌ Failed to log error to DB: {db_err}")

            raise HTTPException(status_code=500, detail=str(e))
        
        finally:
            # Clear running flag GUARANTEED
            redis_client.delete("news_collector_running")

    except HTTPException:
        raise
    except Exception as e:
        # Catch-all for outer exceptions
        logger.error(f"❌ Unexpected error in collect_news: {e}")
        # Ensure lock is cleared if we somehow get here
        if redis_client:
            redis_client.delete("news_collector_running")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/status")
async def get_status():
    """Get collection status"""
    is_running = bool(redis_client.get("news_collector_running"))

    # Get last collection info
    with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute("""
            SELECT * FROM news_collection_logs 
            ORDER BY timestamp DESC 
            LIMIT 1
        """)
        last_collection = cursor.fetchone()

    return {
        "is_running": is_running,
        "last_collection": dict(last_collection) if last_collection else None,
        "config": NEWS_CONFIG,
    }


@app.get("/stats")
async def get_stats():
    """Get collection statistics"""
    with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
        # Total collections
        cursor.execute("SELECT COUNT(*) as total FROM news_collection_logs")
        total = cursor.fetchone()["total"]

        # Success rate
        cursor.execute("""
            SELECT 
                COUNT(*) FILTER (WHERE status = 'success') as successful,
                COUNT(*) FILTER (WHERE status = 'error') as failed
            FROM news_collection_logs
        """)
        stats = cursor.fetchone()

        # Average items per collection
        cursor.execute("""
            SELECT AVG(items_collected) as avg_items 
            FROM news_collection_logs 
            WHERE status = 'success'
        """)
        avg_items = cursor.fetchone()["avg_items"] or 0

    return {
        "total_collections": total,
        "successful_collections": stats["successful"],
        "failed_collections": stats["failed"],
        "success_rate": stats["successful"] / total if total > 0 else 0,
        "average_items_per_collection": round(avg_items, 2),
    }


async def scheduled_collection():
    """Scheduled news collection"""
    while True:
        try:
            # Check if it's time to collect (every 30 minutes during market hours)
            now = datetime.now()
            if 9 <= now.hour <= 15 and now.weekday() < 5:  # Market hours
                if not redis_client.get("news_collector_running"):
                    logger.info("🔄 Starting scheduled news collection")
                    await collect_news(CollectRequest())

            # Wait 30 minutes
            await asyncio.sleep(1800)

        except Exception as e:
            logger.error(f"❌ Scheduled collection error: {e}")
            await asyncio.sleep(300)  # Wait 5 minutes on error



async def save_news_batch(results: list):
    """Refactored logic to save a batch of news items to database"""
    if not results:
        return 0
        
    start_time = time.time()
    items_stored = 0
    
    try:
        # Prepare batch data
        batch_data = []
        for item in results:
            try:
                # Parse published_at
                published_at_str = item.get(
                    "published_at", datetime.now().isoformat()
                )
                try:
                    from dateutil import parser
                    published_at = parser.parse(published_at_str)
                except Exception:
                    published_at = datetime.now()

                published_ts = int(published_at.timestamp())

                # Get tickers (if not present, try to infer or skip)
                tickers = item.get("tickers", [])
                
                # If no tickers but we have a specific ticker in item context (e.g. from historical fetch)
                if not tickers and item.get("related_ticker"):
                    tickers = [item.get("related_ticker")]
                
                if not tickers or len(tickers) == 0:
                    continue  # Skip items without tickers

                # Prepare data for each ticker
                sentiment = item.get("sentiment", {})
                for ticker in tickers:
                    news_id = f"{item.get('id', make_id(item))}_{ticker}"
                    batch_data.append(
                        (
                            news_id,
                            ticker,
                            published_at,
                            published_ts,
                            item.get("source", "Unknown"),
                            item.get("title", ""),
                            item.get("url", ""),
                            item.get("summary", ""),
                            json.dumps(sentiment)
                            if isinstance(sentiment, dict)
                            else sentiment,
                            item.get("category", "general"),
                            sentiment.get("score", 0.5)
                            if isinstance(sentiment, dict)
                            else 0.5,
                        )
                    )
            except Exception as e:
                logger.error(
                    f"Error preparing news item {item.get('id', 'unknown')}: {e}"
                )
                continue

        # Batch insert with executemany
        if batch_data:
            with db_connection.cursor() as cursor:
                BATCH_SIZE = 100
                for i in range(0, len(batch_data), BATCH_SIZE):
                    batch = batch_data[i : i + BATCH_SIZE]
                    cursor.executemany(
                        """
                        INSERT INTO news_data
                        (news_id, ticker, published_at, published_ts, source, title, url, summary, sentiment, category, score_eff)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (news_id) DO UPDATE SET
                            published_at = EXCLUDED.published_at,
                            published_ts = EXCLUDED.published_ts,
                            title = EXCLUDED.title,
                            summary = EXCLUDED.summary,
                            sentiment = EXCLUDED.sentiment,
                            score_eff = EXCLUDED.score_eff,
                            created_at = CURRENT_TIMESTAMP
                        """,
                        batch,
                    )
                    items_stored += len(batch)

                db_connection.commit()
                logger.info(
                    f"✅ Stored {items_stored} news items to database (batched)"
                )
                
    except Exception as e:
        logger.error(f"❌ Error storing news to database: {e}")
        db_connection.rollback()
        
    return items_stored


class HistoricalCollectRequest(BaseModel):
    ticker: str
    days: int = 30
    max_items: int = 50


@app.post("/collect-historical")
async def collect_historical_news(request: HistoricalCollectRequest, background_tasks: BackgroundTasks):
    """Collect historical news for a specific ticker using NewsAPI"""
    try:
        from ..news.newsapi import fetch_news_for_ticker
        from ..news.collector import llm_summarize_and_label, make_id
        
        logger.info(f"📜 Starting historical news collection for {request.ticker} ({request.days} days)")
        
        # 1. Fetch from NewsAPI
        articles = fetch_news_for_ticker(request.ticker, max_articles=request.max_items, days=request.days)
        
        if not articles:
            return {"message": f"No historical news found for {request.ticker}", "count": 0}
            
        # 2. Process articles (Add sentiment & structure)
        processed_items = []
        for article in articles:
            # Analyze sentiment using LLM (or fallback)
            analysis = llm_summarize_and_label(
                article.get("content", "") or article.get("summary", ""),
                article.get("title", ""),
                article.get("url", "")
            )
            
            item = {
                "id": make_id(article),
                "source": article.get("source", "NewsAPI"),
                "title": article.get("title"),
                "url": article.get("url"),
                "published_at": article.get("published_at"),
                "summary": analysis.get("summary", article.get("summary", "")),
                "sentiment": analysis.get("sentiment", {"label": "neu", "score": 0.5}),
                "tickers": [request.ticker],
                "related_ticker": request.ticker, # Hint for save function
                "category": "company"
            }
            processed_items.append(item)
            
        # 3. Save to DB (using background task to avoid timeout)
        # We use a wrapper to run the async save function
        async def save_wrapper(items):
            await save_news_batch(items)
            
        background_tasks.add_task(save_wrapper, processed_items)
        
        return {
            "message": f"Queued processing for {len(processed_items)} articles",
            "count": len(processed_items),
            "ticker": request.ticker
        }
        
    except Exception as e:
        logger.error(f"❌ Historical collection error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    # Start FastAPI server
    uvicorn.run(app, host="0.0.0.0", port=8002, log_level="info")
