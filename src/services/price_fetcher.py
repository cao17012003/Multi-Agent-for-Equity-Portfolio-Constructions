"""
Price Fetcher Service - FastAPI service for fetching stock price data
"""

import logging
import time
from datetime import datetime, timedelta
from typing import Optional

import pandas as pd
import psycopg2
import redis
from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    REGISTRY,
    generate_latest,
)
from pydantic import BaseModel

from src.datafeed.vn_prices import fetch_vn_prices, get_adapter_health
from src.settings import WATCHLIST



# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Price Fetcher Service", version="1.0.0")

# Global connections
redis_client = None
db_connection = None


class PriceRequest(BaseModel):
    ticker: str
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class PriceResponse(BaseModel):
    ticker: str
    success: bool
    message: str
    data_points: Optional[int] = None
    last_price: Optional[float] = None


@app.on_event("startup")
async def startup_event():
    """Initialize connections on startup"""
    global redis_client, db_connection

    try:
        # Connect to Redis
        redis_client = redis.Redis(host="redis", port=6379, db=0, decode_responses=True)
        redis_client.ping()
        logger.info("✅ Redis connected")

        # Connect to PostgreSQL
        db_connection = psycopg2.connect(
            host="postgres",
            port=5432,
            database="autogen_db",
            user="autogen_user",
            password="autogen_pass",
        )
        logger.info("✅ PostgreSQL connected")

    except Exception as e:
        logger.error(f"❌ Failed to connect to services: {e}")
        raise


@app.on_event("shutdown")
async def shutdown_event():
    """Close connections on shutdown"""
    global redis_client, db_connection

    if redis_client:
        redis_client.close()
    if db_connection:
        db_connection.close()
    logger.info("🔌 Connections closed")


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "price-fetcher"}


@app.get("/health/adapters")
async def adapter_health_check():
    """
    Health check for data adapters.

    Returns detailed health metrics for all adapters including:
    - Status (available, unavailable, circuit_open)
    - Success rate (%)
    - Average latency (ms)
    - Total requests
    - Consecutive failures
    - Last error (if any)

    Example response:
    {
        "price_chain": {
            "vnstock_quote_VCI": {
                "status": "available",
                "success_rate": 95.5,
                "avg_latency_ms": 234.5,
                "total_requests": 100,
                "consecutive_failures": 0,
                "last_error": null
            },
            "vnstock_quote_TCBS": {
                "status": "available",
                "success_rate": 90.0,
                ...
            }
        }
    }
    """
    try:
        health = get_adapter_health()

        # Calculate overall status
        all_adapters_down = all(
            metrics.get("status") == "circuit_open"
            for metrics in health.values()
        )

        low_success_rate = any(
            metrics.get("success_rate", 100) < 80
            for metrics in health.values()
        )

        if all_adapters_down:
            overall_status = "critical"
        elif low_success_rate:
            overall_status = "degraded"
        else:
            overall_status = "healthy"

        return {
            "status": overall_status,
            "adapters": health,
            "timestamp": datetime.now().isoformat()
        }

    except Exception as e:
        logger.error(f"Error getting adapter health: {e}")
        return {
            "status": "error",
            "error": str(e),
            "timestamp": datetime.now().isoformat()
        }


# Prometheus Metrics - Handle duplication on reload
def get_or_create_metric(name, documentation, metric_class, labelnames):
    try:
        if name in REGISTRY._names_to_collectors:
            return REGISTRY._names_to_collectors[name]
    except Exception:
        pass
    return metric_class(name, documentation, labelnames)

metrics_price_fetches_total = get_or_create_metric(
    "price_fetcher_fetches_total",
    "Total number of price fetches",
    Counter,
    ["ticker", "status"]
)

metrics_price_fetch_duration = get_or_create_metric(
    "price_fetcher_fetch_duration_seconds",
    "Price fetch duration in seconds",
    Histogram,
    ["ticker"],
)

metrics_price_data_points = get_or_create_metric(
    "price_fetcher_data_points_total",
    "Total number of price data points stored",
    Gauge,
    ["ticker"],
)


@app.get("/metrics")
async def metrics():
    """Prometheus metrics endpoint"""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/price-chart/{ticker}")
async def get_price_chart(ticker: str, days: int = 365):
    """
    Lấy dữ liệu giá cho biểu đồ
    Trả về dữ liệu 1 năm (hoặc số ngày chỉ định) tính từ hiện tại về trước

    Args:
        ticker: Mã chứng khoán
        days: Số ngày cần lấy (mặc định 365 = 1 năm)

    Returns:
        JSON với format: {
            "ticker": "FPT",
            "data": [
                {"date": "2024-01-01", "open": 100, "high": 105, "low": 99, "close": 103, "volume": 1000000},
                ...
            ]
        }
    """
    try:
        ticker = ticker.upper()

        # Tính ngày bắt đầu (days ngày trước)
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)

        logger.info(
            f"📊 Fetching price chart data for {ticker} from {start_date.date()} to {end_date.date()}"
        )

        # Lấy dữ liệu từ database
        from psycopg2.extras import RealDictCursor

        with db_connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT date, open_price, high_price, low_price, close_price, volume, adj_close
                FROM price_data
                WHERE ticker = %s 
                AND date >= %s 
                AND date <= %s
                ORDER BY date ASC
            """,
                (ticker, start_date.date(), end_date.date()),
            )

            rows = cursor.fetchall()

        if not rows:
            # Nếu không có dữ liệu trong database, thử fetch từ API
            logger.warning(
                f"⚠️ No price data in database for {ticker}, fetching from API..."
            )
            df = fetch_price_with_retry(
                ticker,
                start_date.strftime("%Y-%m-%d"),
                end_date.strftime("%Y-%m-%d"),
                max_retries=2,
            )

            if df is not None and not df.empty:
                # Store trong background (async task)
                import asyncio

                asyncio.create_task(asyncio.to_thread(store_price_data, ticker, df))

                # Convert DataFrame to response format
                data = []
                for date, row in df.iterrows():
                    data.append(
                        {
                            "date": date.strftime("%Y-%m-%d"),
                            "open": float(row.get("Open", 0)),
                            "high": float(row.get("High", 0)),
                            "low": float(row.get("Low", 0)),
                            "close": float(row.get("Close", 0)),
                            "volume": int(row.get("Volume", 0)),
                            "adj_close": float(
                                row.get("Adj Close", row.get("Close", 0))
                            ),
                        }
                    )

                return {"ticker": ticker, "data": data, "source": "api"}
            else:
                return {
                    "ticker": ticker,
                    "data": [],
                    "message": "No price data available",
                    "source": "none",
                }

        # Convert database rows to response format
        data = []
        for row in rows:
            data.append(
                {
                    "date": row["date"].strftime("%Y-%m-%d"),
                    "open": float(row["open_price"] or 0),
                    "high": float(row["high_price"] or 0),
                    "low": float(row["low_price"] or 0),
                    "close": float(row["close_price"] or 0),
                    "volume": int(row["volume"] or 0),
                    "adj_close": float(row["adj_close"] or row["close_price"] or 0),
                }
            )

        logger.info(f"✅ Retrieved {len(data)} data points for {ticker}")

        return {"ticker": ticker, "data": data, "source": "database"}

    except Exception as e:
        logger.error(f"❌ Error getting price chart for {ticker}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/fetch-price", response_model=PriceResponse)
async def fetch_price(request: PriceRequest, background_tasks: BackgroundTasks):
    """Fetch price data for a specific ticker with retry logic"""
    start_time = time.time()
    try:
        # Set default dates if not provided
        end_date = request.end_date or datetime.now().strftime("%Y-%m-%d")
        start_date = request.start_date or (
            datetime.now() - timedelta(days=90)
        ).strftime("%Y-%m-%d")

        logger.info(
            f"📊 Fetching price data for {request.ticker} from {start_date} to {end_date}"
        )

        # Fetch price data với retry logic
        df = fetch_price_with_retry(request.ticker, start_date, end_date, max_retries=3)

        if df is None or df.empty:
            return PriceResponse(
                ticker=request.ticker,
                success=False,
                message="No price data available for the specified period after retries",
            )

        # Store in database (background task)
        background_tasks.add_task(store_price_data, request.ticker, df)

        # Cache in Redis
        cache_key = f"price:{request.ticker}:{start_date}:{end_date}"
        redis_client.setex(cache_key, 3600, df.to_json())  # Cache for 1 hour

        last_price = df["Close"].iloc[-1] if not df.empty else None

        # Update metrics
        duration = time.time() - start_time
        metrics_price_fetches_total.labels(
            ticker=request.ticker, status="success"
        ).inc()
        metrics_price_fetch_duration.labels(ticker=request.ticker).observe(duration)
        metrics_price_data_points.labels(ticker=request.ticker).set(len(df))

        return PriceResponse(
            ticker=request.ticker,
            success=True,
            message=f"Successfully fetched {len(df)} data points",
            data_points=len(df),
            last_price=last_price,
        )

    except Exception as e:
        logger.error(f"❌ Error fetching price for {request.ticker}: {e}")
        duration = time.time() - start_time
        metrics_price_fetches_total.labels(ticker=request.ticker, status="error").inc()
        metrics_price_fetch_duration.labels(ticker=request.ticker).observe(duration)
        return PriceResponse(
            ticker=request.ticker, success=False, message=f"Error: {str(e)}"
        )


@app.post("/fetch-watchlist")
async def fetch_watchlist_prices(background_tasks: BackgroundTasks):
    """Fetch price data for all tickers in watchlist"""
    results = []

    for ticker in WATCHLIST:
        try:
            request = PriceRequest(ticker=ticker)
            result = await fetch_price(request, background_tasks)
            results.append(result.dict())
        except Exception as e:
            logger.error(f"❌ Error fetching {ticker}: {e}")
            results.append(
                {"ticker": ticker, "success": False, "message": f"Error: {str(e)}"}
            )

    return {"message": f"Processed {len(WATCHLIST)} tickers", "results": results}


def check_price_exists(ticker: str, date: str) -> bool:
    """Kiểm tra xem giá của ngày đã có trong database chưa"""
    try:
        cursor = db_connection.cursor()
        cursor.execute(
            "SELECT 1 FROM price_data WHERE ticker = %s AND date = %s LIMIT 1",
            (ticker, date),
        )
        exists = cursor.fetchone() is not None
        cursor.close()
        return exists
    except Exception as e:
        logger.debug(f"Error checking price existence for {ticker} on {date}: {e}")
        return False


def fetch_price_with_retry(
    ticker: str, start_date: str, end_date: str, max_retries: int = 3
):
    """Fetch price với retry logic và exponential backoff"""
    import time

    for attempt in range(max_retries):
        try:
            df = fetch_vn_prices(ticker, start_date, end_date)
            if df is not None and not df.empty:
                return df
            else:
                if attempt < max_retries - 1:
                    wait_time = 2**attempt  # Exponential backoff: 1s, 2s, 4s
                    logger.warning(
                        f"⚠️ Empty data for {ticker}, retrying in {wait_time}s (attempt {attempt + 1}/{max_retries})"
                    )
                    time.sleep(wait_time)
        except Exception as e:
            if attempt < max_retries - 1:
                wait_time = 2**attempt
                logger.warning(
                    f"⚠️ Error fetching {ticker}: {e}, retrying in {wait_time}s (attempt {attempt + 1}/{max_retries})"
                )
                time.sleep(wait_time)
            else:
                logger.error(
                    f"❌ Failed to fetch {ticker} after {max_retries} attempts: {e}"
                )
                raise

    return None


@app.post("/fetch-today")
async def fetch_today_prices(background_tasks: BackgroundTasks):
    """
    Fetch today's price data for all tickers in watchlist and append to database.
    This endpoint is designed to be called daily to keep price data up-to-date.

    Improvements:
    - Lấy 7 ngày gần nhất để tránh miss khi thị trường đóng cửa nhiều ngày
    - Kiểm tra duplicate trước khi fetch
    - Retry logic với exponential backoff
    """
    today = datetime.now()
    today_str = today.strftime("%Y-%m-%d")
    # Lấy 7 ngày gần nhất để đảm bảo có dữ liệu mới nhất (kể cả khi thị trường đóng cửa)
    start_date = (today - timedelta(days=7)).strftime("%Y-%m-%d")

    logger.info(
        f"📊 Fetching latest prices (last 7 days ending {today_str}) for {len(WATCHLIST)} tickers in watchlist"
    )

    results = []
    success_count = 0
    failed_count = 0
    skipped_count = 0  # Đã có dữ liệu, không cần fetch

    for ticker in WATCHLIST:
        try:
            # Kiểm tra xem giá ngày hôm nay đã có chưa
            if check_price_exists(ticker, today_str):
                logger.debug(
                    f"⏭️ Price for {ticker} on {today_str} already exists, skipping"
                )
                skipped_count += 1
                results.append(
                    {
                        "ticker": ticker,
                        "success": True,
                        "message": "Already exists in database",
                        "skipped": True,
                    }
                )
                continue

            # Fetch với retry logic
            df = fetch_price_with_retry(ticker, start_date, today_str, max_retries=3)

            if df is None or df.empty:
                failed_count += 1
                logger.warning(
                    f"⚠️ Failed to fetch price for {ticker}: No data returned"
                )
                results.append(
                    {
                        "ticker": ticker,
                        "success": False,
                        "message": "No data returned after retries",
                    }
                )
                continue

            # Lọc chỉ lấy dữ liệu mới (chưa có trong database)
            new_data = []
            for index, row in df.iterrows():
                date_str = index.strftime("%Y-%m-%d")
                if not check_price_exists(ticker, date_str):
                    new_data.append((index, row))

            if not new_data:
                logger.debug(f"⏭️ No new data for {ticker}, all dates already exist")
                skipped_count += 1
                results.append(
                    {
                        "ticker": ticker,
                        "success": True,
                        "message": "No new data to add",
                        "skipped": True,
                    }
                )
                continue

            # Tạo DataFrame chỉ với dữ liệu mới
            new_df = pd.DataFrame(
                {col: [row[col] for _, row in new_data] for col in df.columns},
                index=[idx for idx, _ in new_data],
            )

            # Store in database (background task)
            background_tasks.add_task(store_price_data, ticker, new_df)

            last_price = new_df["Close"].iloc[-1] if not new_df.empty else None
            success_count += 1
            logger.info(
                f"✅ Successfully fetched {len(new_df)} new price records for {ticker}: latest price = {last_price}"
            )

            results.append(
                {
                    "ticker": ticker,
                    "success": True,
                    "message": f"Added {len(new_df)} new records",
                    "data_points": len(new_df),
                    "last_price": last_price,
                }
            )

        except Exception as e:
            failed_count += 1
            logger.error(f"❌ Error fetching today's price for {ticker}: {e}")
            results.append(
                {"ticker": ticker, "success": False, "message": f"Error: {str(e)}"}
            )

    summary = {
        "date": today_str,
        "message": f"Fetched latest prices for {len(WATCHLIST)} tickers",
        "success_count": success_count,
        "failed_count": failed_count,
        "skipped_count": skipped_count,
        "total_tickers": len(WATCHLIST),
        "results": results,
    }

    logger.info(
        f"📊 Today's price fetch completed: {success_count} success, {skipped_count} skipped, {failed_count} failed"
    )

    return summary


@app.get("/price/{ticker}")
async def get_cached_price(ticker: str, start_date: str = None, end_date: str = None):
    """Get cached price data"""
    try:
        # Set default dates
        end_date = end_date or datetime.now().strftime("%Y-%m-%d")
        start_date = start_date or (datetime.now() - timedelta(days=90)).strftime(
            "%Y-%m-%d"
        )

        cache_key = f"price:{ticker}:{start_date}:{end_date}"
        cached_data = redis_client.get(cache_key)

        if cached_data:
            df = pd.read_json(cached_data)
            return {
                "ticker": ticker,
                "cached": True,
                "data_points": len(df),
                "last_price": df["Close"].iloc[-1] if not df.empty else None,
                "data": df.to_dict("records"),
            }
        else:
            return {
                "ticker": ticker,
                "cached": False,
                "message": "No cached data found",
            }

    except Exception as e:
        logger.error(f"❌ Error getting cached price for {ticker}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def store_price_data(ticker: str, df: pd.DataFrame):
    """Store price data in PostgreSQL"""
    try:
        cursor = db_connection.cursor()

        # Ensure table and schema (compat with legacy schema)
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS price_data (
                id SERIAL PRIMARY KEY,
                ticker VARCHAR(10) NOT NULL,
                date DATE NOT NULL,
                open_price DECIMAL(12,4),
                high_price DECIMAL(12,4),
                low_price DECIMAL(12,4),
                close_price DECIMAL(12,4),
                volume BIGINT,
                adj_close DECIMAL(12,4),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(ticker, date)
            );
            """
        )

        # Check and migrate schema if needed (check column existence first)
        cursor.execute("""
            SELECT column_name 
            FROM information_schema.columns 
            WHERE table_name = 'price_data'
        """)
        existing_columns = {row[0] for row in cursor.fetchall()}

        # Migrate legacy columns if they exist (wrap in DO block to handle errors)
        if "open" in existing_columns and "open_price" not in existing_columns:
            cursor.execute("ALTER TABLE price_data RENAME COLUMN open TO open_price;")
            db_connection.commit()
        if "high" in existing_columns and "high_price" not in existing_columns:
            cursor.execute("ALTER TABLE price_data RENAME COLUMN high TO high_price;")
            db_connection.commit()
        if "low" in existing_columns and "low_price" not in existing_columns:
            cursor.execute("ALTER TABLE price_data RENAME COLUMN low TO low_price;")
            db_connection.commit()
        if "close" in existing_columns and "close_price" not in existing_columns:
            cursor.execute("ALTER TABLE price_data RENAME COLUMN close TO close_price;")
            db_connection.commit()

        # Add adj_close if not exists
        if "adj_close" not in existing_columns:
            cursor.execute(
                "ALTER TABLE price_data ADD COLUMN IF NOT EXISTS adj_close DECIMAL(12,4);"
            )
            db_connection.commit()

        # Ensure UNIQUE constraint exists (might be missing from old schema)
        try:
            cursor.execute("""
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1 FROM pg_constraint 
                        WHERE conname = 'price_data_ticker_date_key'
                    ) THEN
                        ALTER TABLE price_data ADD CONSTRAINT price_data_ticker_date_key 
                        UNIQUE (ticker, date);
                    END IF;
                END $$;
            """)
            db_connection.commit()
        except Exception as e:
            logger.debug(f"Constraint already exists or error: {e}")
            db_connection.rollback()

        # Insert data
        for index, row in df.iterrows():
            insert_sql = """
            INSERT INTO price_data (ticker, date, open_price, high_price, low_price, close_price, volume, adj_close)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (ticker, date) DO UPDATE SET
                open_price = EXCLUDED.open_price,
                high_price = EXCLUDED.high_price,
                low_price = EXCLUDED.low_price,
                close_price = EXCLUDED.close_price,
                volume = EXCLUDED.volume,
                adj_close = EXCLUDED.adj_close,
                created_at = CURRENT_TIMESTAMP
            """

            # Cast numpy types to native Python types
            def _f(v):
                return float(v) if v is not None and v == v else None

            def _i(v):
                try:
                    return int(v)
                except Exception:
                    return None

            open_v = _f(row.get("Open"))
            high_v = _f(row.get("High"))
            low_v = _f(row.get("Low"))
            close_v = _f(row.get("Close"))
            vol_v = _i(row.get("Volume"))
            adj_v = _f(row.get("Adj Close"))

            cursor.execute(
                insert_sql,
                (
                    ticker,
                    index.strftime("%Y-%m-%d"),
                    open_v,
                    high_v,
                    low_v,
                    close_v,
                    vol_v,
                    adj_v,
                ),
            )

        db_connection.commit()
        cursor.close()
        logger.info(f"✅ Stored {len(df)} price records for {ticker}")

    except Exception as e:
        logger.error(f"❌ Error storing price data for {ticker}: {e}")
        if db_connection:
            db_connection.rollback()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8003)
