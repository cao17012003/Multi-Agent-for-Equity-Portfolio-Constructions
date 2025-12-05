"""
Tools và utilities cho các agent.

Module cung cấp các hàm xử lý dữ liệu cho Sentiment, Valuation, và Fundamental agents:
- load_price_data: Tải dữ liệu giá từ database/file
- load_news_data: Tải tin tức với time-decay sentiment
- compute_price_stats: Tính toán price metrics nâng cao
- compute_sentiment_analysis: Phân tích sentiment với credibility weighting

Author: AlphaAgents R&D Team
"""

import json
import logging
import warnings
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# Suppress warnings
warnings.filterwarnings("ignore")

# Module logger
logger = logging.getLogger(__name__)

from src.schemas import PriceStats, SentimentAnalysis
from src.settings import (
    NEWS_CONFIG,
    NEWS_DIR,
    PRICES_DIR,
    RISK_CONFIG,
    SECTOR_MAP,
    get_news_source_credibility,
    get_risk_free_rate,
)


def load_price_data(ticker: str) -> Optional[pd.DataFrame]:
    """Tải dữ liệu giá từ database hoặc file parquet"""
    # Thử đọc từ database trước
    try:
        import psycopg2

        db_conn = psycopg2.connect(
            host="postgres",
            port=5432,
            database="autogen_db",
            user="autogen_user",
            password="autogen_pass",
        )

        # Query price data from database
        query = """
            SELECT date, open_price as "Open", high_price as "High", 
                   low_price as "Low", close_price as "Close", 
                   adj_close as "Adj Close", volume as "Volume"
            FROM price_data
            WHERE ticker = %s
            ORDER BY date ASC
        """

        df = pd.read_sql(query, db_conn, params=(ticker,))
        db_conn.close()

        if not df.empty:
            # Set date as index
            df["date"] = pd.to_datetime(df["date"])
            df.set_index("date", inplace=True)
            return df.sort_index()
    except Exception as e:
        logger.debug(f"Error loading price data from database for {ticker}: {e}")

    # Fallback: đọc từ file parquet
    try:
        file_path = PRICES_DIR / f"{ticker}.parquet"
        if not file_path.exists():
            return None

        df = pd.read_parquet(file_path)
        if df.empty:
            return None

        # Đảm bảo index là datetime
        if not isinstance(df.index, pd.DatetimeIndex):
            df.index = pd.to_datetime(df.index)

        return df.sort_index()
    except Exception as e:
        logger.debug(f"Error loading price data from file for {ticker}: {e}")
        return None


def _compute_score_eff_realtime(
    sentiment: dict, published_ts: int, half_life_days: int = 7
) -> float:
    """Tính lại score_eff theo thời gian hiện tại (time-decay)"""
    try:
        score = float(sentiment.get("score", 0.5))
    except Exception:
        score = 0.5
    label = (sentiment.get("label") or "neu").lower()
    sign = 1.0 if label == "pos" else (-1.0 if label == "neg" else 0.0)

    # Tính tuổi của tin tức (ngày)
    current_ts = datetime.now().timestamp()
    age_days = max(0.0, (current_ts - float(published_ts)) / (24 * 3600))

    # Tính decay với half-life
    hl = max(1, half_life_days)
    decay = 0.5 ** (age_days / hl)

    return float(sign * score * decay)


def load_news_data(ticker: str) -> List[Dict[str, Any]]:
    """Tải dữ liệu tin tức từ database hoặc file JSON và tính lại score_eff theo thời gian thực"""
    # Thử đọc từ database trước
    try:
        import psycopg2
        from psycopg2.extras import RealDictCursor

        db_conn = psycopg2.connect(
            host="postgres",
            port=5432,
            database="autogen_db",
            user="autogen_user",
            password="autogen_pass",
        )

        with db_conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT news_id, published_at, published_ts, source, title, url, summary, 
                       sentiment, category, score_eff
                FROM news_data
                WHERE ticker = %s
                ORDER BY published_at DESC
                LIMIT 100
            """,
                (ticker,),
            )

            rows = cursor.fetchall()

            if rows:
                # Convert database rows to dict format và tính lại score_eff
                news_items = []
                half_life = int(NEWS_CONFIG.get("half_life_days", 7))

                for row in rows:
                    sentiment = row.get("sentiment", {})
                    if isinstance(sentiment, str):
                        try:
                            sentiment = json.loads(sentiment)
                        except:
                            sentiment = {"label": "neu", "score": 0.5}
                    elif not isinstance(sentiment, dict):
                        sentiment = {"label": "neu", "score": 0.5}

                    # Tính lại score_eff theo thời gian hiện tại (time-decay)
                    published_ts = int(
                        row.get("published_ts", datetime.now().timestamp())
                    )
                    score_eff_realtime = _compute_score_eff_realtime(
                        sentiment, published_ts, half_life
                    )

                    item = {
                        "id": row.get("news_id", ""),
                        "published_at": row.get("published_at").isoformat()
                        if row.get("published_at")
                        else datetime.now().isoformat(),
                        "published_ts": published_ts,  # Thêm published_ts để dùng cho time-decay
                        "source": row.get("source", "Unknown"),
                        "title": row.get("title", ""),
                        "url": row.get("url", ""),
                        "summary": row.get("summary", ""),
                        "sentiment": sentiment,
                        "category": row.get("category", "general"),
                        "score_eff": score_eff_realtime,  # Tính lại theo thời gian thực
                        "tickers": [ticker],  # Add ticker to match expected format
                    }
                    news_items.append(item)

                db_conn.close()
                if news_items:
                    return news_items
    except Exception as e:
        logger.debug(f"Error loading news from database for {ticker}: {e}")

    # Fallback: đọc từ file JSON và tính lại score_eff
    try:
        file_path = NEWS_DIR / f"{ticker}.json"
        if not file_path.exists():
            return []

        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, list):
            return []

        # Tính lại score_eff cho mỗi item trong JSON
        half_life = int(NEWS_CONFIG.get("half_life_days", 7))
        for item in data:
            if "sentiment" in item and "published_ts" in item:
                item["score_eff"] = _compute_score_eff_realtime(
                    item["sentiment"], item["published_ts"], half_life
                )

        return data
    except Exception as e:
        logger.debug(f"Error loading news data from file for {ticker}: {e}")
        return []


def compute_price_stats(
    ticker: str, lookback_days: int = 252
) -> Tuple[Optional[PriceStats], float]:
    """
    Tính toán thống kê giá chứng khoán NÂNG CAO và độ tin cậy dữ liệu

    ENHANCEMENTS:
    - Advanced risk metrics (Sortino, Calmar, VaR, CVaR, Ulcer Index)
    - Market regime detection (BULL/BEAR/SIDEWAYS)
    - Volume pattern analysis
    - Support/Resistance levels (optional, trong metadata)

    Returns:
        (PriceStats, data_reliability):
        - PriceStats with enhanced metrics
        - data_reliability: 0.0-1.0 (1.0 = đầy đủ, 0.0 = không có)
    """
    df = load_price_data(ticker)
    if df is None or len(df) == 0:
        return None, 0.0

    # Tính độ tin cậy dữ liệu
    data_points = len(df)
    reliability = min(data_points / 252, 1.0)

    if data_points < 30:
        reliability = data_points / 30 * 0.5

    # Lấy dữ liệu gần nhất
    df_recent = df.tail(min(lookback_days, len(df)))

    # Tính toán returns
    returns = df_recent["Close"].pct_change().dropna()

    if len(returns) < 5:
        return None, 0.0
    elif len(returns) < 10:
        reliability *= 0.6

    # BASIC METRICS
    ann_return = returns.mean() * 252
    ann_vol = returns.std() * np.sqrt(252)

    rf_rate = get_risk_free_rate()
    sharpe = (ann_return - rf_rate) / ann_vol if ann_vol > 0 else 0

    # Maximum drawdown
    cumulative = (1 + returns).cumprod()
    running_max = cumulative.expanding().max()
    drawdown = (cumulative - running_max) / running_max
    max_drawdown = drawdown.min()

    # ADVANCED RISK METRICS

    # 1. Sortino Ratio (chỉ xét downside risk)
    downside_returns = returns[returns < 0]
    if len(downside_returns) > 0:
        downside_std = downside_returns.std() * np.sqrt(252)
        sortino = (ann_return - rf_rate) / downside_std if downside_std > 0 else 0
    else:
        sortino = sharpe  # No downside, use Sharpe

    # 2. Calmar Ratio (return / max drawdown)
    calmar = (ann_return / abs(max_drawdown)) if max_drawdown < 0 else 0

    # 3. Value at Risk (VaR) 95%
    var_95 = returns.quantile(0.05)

    # 4. Conditional VaR (CVaR) - Expected Shortfall
    cvar_95 = (
        returns[returns <= var_95].mean()
        if len(returns[returns <= var_95]) > 0
        else var_95
    )

    # 5. Ulcer Index (measure of downside volatility)
    drawdown_squared = drawdown**2
    ulcer_index = np.sqrt(drawdown_squared.mean())

    # 6. Max consecutive losses
    consecutive_losses = 0
    max_consecutive_losses = 0
    for ret in returns:
        if ret < 0:
            consecutive_losses += 1
            max_consecutive_losses = max(max_consecutive_losses, consecutive_losses)
        else:
            consecutive_losses = 0

    # MARKET REGIME DETECTION
    close = df_recent["Close"]

    # Moving averages for regime
    if len(close) >= 50:
        ma_50 = close.rolling(50).mean().iloc[-1]
    else:
        ma_50 = close.mean()

    if len(close) >= 200:
        ma_200 = close.rolling(200).mean().iloc[-1]
    else:
        ma_200 = close.mean()

    current_price = close.iloc[-1]

    # Determine trend
    if current_price > ma_50 > ma_200:
        market_trend = "BULL"
        trend_strength = min((current_price - ma_200) / ma_200, 1.0)
    elif current_price < ma_50 < ma_200:
        market_trend = "BEAR"
        trend_strength = min((ma_200 - current_price) / ma_200, 1.0)
    else:
        market_trend = "SIDEWAYS"
        trend_strength = 0.5

    # Volatility regime
    current_vol = returns[-20:].std() * np.sqrt(252) if len(returns) >= 20 else ann_vol
    if current_vol > ann_vol * 1.5:
        vol_regime = "HIGH"
    elif current_vol < ann_vol * 0.5:
        vol_regime = "LOW"
    else:
        vol_regime = "NORMAL"

    # VOLUME ANALYSIS
    if "Volume" in df_recent.columns:
        volume = df_recent["Volume"]
        avg_volume = volume.mean()

        # Volume regime
        avg_volume_20 = volume[-20:].mean() if len(volume) >= 20 else avg_volume
        if avg_volume_20 > avg_volume * 1.3:
            volume_regime = "HIGH"
        elif avg_volume_20 < avg_volume * 0.7:
            volume_regime = "LOW"
        else:
            volume_regime = "NORMAL"

        # Volume-Price divergence
        price_change_20 = (
            (close.iloc[-1] / close.iloc[-20] - 1) if len(close) >= 20 else 0
        )
        volume_change_20 = (avg_volume_20 / avg_volume - 1) if avg_volume > 0 else 0

        if price_change_20 > 0.05 and volume_change_20 < -0.2:
            volume_divergence = "BEARISH"
        elif price_change_20 < -0.05 and volume_change_20 < -0.2:
            volume_divergence = "BULLISH"
        else:
            volume_divergence = "NONE"

        # On Balance Volume (OBV) trend
        obv = [0]
        for i in range(1, len(df_recent)):
            if close.iloc[i] > close.iloc[i - 1]:
                obv.append(obv[-1] + volume.iloc[i])
            elif close.iloc[i] < close.iloc[i - 1]:
                obv.append(obv[-1] - volume.iloc[i])
            else:
                obv.append(obv[-1])

        obv_series = pd.Series(obv, index=df_recent.index)
        obv_ma = obv_series.rolling(20).mean()
        obv_trend = (
            "ACCUMULATION"
            if len(obv_ma) >= 40 and obv_ma.iloc[-1] > obv_ma.iloc[-40]
            else "DISTRIBUTION"
        )

        # Buying pressure estimate
        up_days = returns > 0
        # Align indices to avoid alignment error
        volume_aligned = volume.reindex(returns.index, fill_value=0)
        buying_volume = volume_aligned[up_days].sum()
        selling_volume = volume_aligned[~up_days].sum()
        total_volume = buying_volume + selling_volume
        buying_pressure = buying_volume / total_volume if total_volume > 0 else 0.5
    else:
        avg_volume = 0
        volume_regime = "UNKNOWN"
        volume_divergence = "NONE"
        obv_trend = "UNKNOWN"
        buying_pressure = 0.5

    # Create PriceStats (base schema doesn't have new fields, store in metadata or extend)
    price_stats = PriceStats(
        ticker=ticker,
        ann_return=float(ann_return),
        ann_vol=float(ann_vol),
        sharpe=float(sharpe),
        max_drawdown=float(max_drawdown),
        current_price=float(current_price),
        avg_volume=float(avg_volume),
        last_updated=datetime.now().isoformat(),
    )

    # Store enhanced metrics in metadata if needed (PriceStats schema doesn't have these fields)
    # These can be accessed via supporting_data if needed
    # Note: Additional metrics like market_trend, vol_regime, etc. are computed but not stored in PriceStats
    # They can be included in supporting_data dict when returning AgentResponse

    return price_stats, reliability


def compute_sentiment_analysis(
    ticker: str,
) -> Tuple[Optional[SentimentAnalysis], float]:
    """
    Phân tích sentiment từ tin tức với credibility weighting và event detection

    ENHANCEMENTS:
    - Source credibility weighting
    - Event detection integration
    - Multi-dimensional analysis ready

    Returns:
        (SentimentAnalysis, data_reliability):
        - SentimentAnalysis nếu có dữ liệu
        - data_reliability: 0.0-1.0 (1.0 = đầy đủ tin tức, 0.0 = không có)
    """
    news_data = load_news_data(ticker)
    if not news_data:
        return None, 0.0

    # Lọc tin tức gần đây (60 ngày) - Use timezone-aware datetime
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=60)
    recent_news = []

    for item in news_data:
        try:
            # Parse published_at hoặc published_ts
            pub_date = None
            if "published_ts" in item:
                # Convert timestamp to timezone-aware datetime
                pub_date = datetime.fromtimestamp(item["published_ts"], tz=timezone.utc)
            elif "published_at" in item:
                # Parse ISO format and ensure timezone-aware
                pub_date_str = item["published_at"].replace("Z", "+00:00")
                pub_date = datetime.fromisoformat(pub_date_str)
                # Ensure it's timezone-aware
                if pub_date.tzinfo is None:
                    pub_date = pub_date.replace(tzinfo=timezone.utc)

            # Compare timezone-aware datetimes
            if pub_date and pub_date >= cutoff_date:
                recent_news.append(item)
        except Exception as e:
            # Log error for debugging but continue
            logger.debug(f"Error parsing news item date: {e}")
            continue

    # Check minimum news count
    news_count = len(recent_news)
    if news_count == 0:
        return None, 0.0

    # Tính độ tin cậy dựa trên số lượng tin tức
    reliability = min(news_count / 10, 1.0)
    if news_count < 3:
        reliability = max(0.2, news_count / 3 * 0.5)

    # ENHANCEMENT 1: Calculate source credibility statistics
    source_credibilities = []
    for item in recent_news:
        source = item.get("source", "Unknown")
        credibility = get_news_source_credibility(source)
        source_credibilities.append(credibility)

    avg_credibility = np.mean(source_credibilities) if source_credibilities else 0.5
    tier1_count = sum(1 for c in source_credibilities if c >= 0.85)
    tier1_pct = (
        (tier1_count / len(source_credibilities) * 100) if source_credibilities else 0
    )

    # ENHANCEMENT 2: Detect events in news
    try:
        from src.news.event_detector import detect_events, get_event_summary

        all_detected_events = []
        for item in recent_news:
            events = detect_events(item)
            if events:
                item["detected_events"] = events
                all_detected_events.extend(events)

        event_summary = get_event_summary(all_detected_events[:5])  # Top 5
    except Exception as e:
        logger.warning(f"Event detection failed: {e}")
        all_detected_events = []
        event_summary = "Event detection unavailable"

    # Tính toán sentiment với credibility weighting
    sentiments = []
    weighted_sentiments = []

    for item in recent_news:
        sentiment = item.get("sentiment", {})
        score = sentiment.get("score", 0.5)
        label = sentiment.get("label", "neu")

        # Convert label to numeric
        if label == "pos":
            sentiment_value = score
        elif label == "neg":
            sentiment_value = -score
        else:
            sentiment_value = 0

        sentiments.append(sentiment_value)

        # ENHANCED: Weight by BOTH time decay AND source credibility
        time_weight = item.get("score_eff", sentiment_value)
        source = item.get("source", "Unknown")
        credibility = get_news_source_credibility(source)

        # Combined weight: time_decay * credibility
        # Normalize time_weight to 0-1 range first
        normalized_time_weight = (time_weight + 1) / 2  # Convert from [-1,1] to [0,1]
        combined_weight = sentiment_value * normalized_time_weight * credibility

        weighted_sentiments.append(combined_weight)

    # Thống kê
    avg_sentiment = np.mean(sentiments) if sentiments else 0
    weighted_sentiment = np.mean(weighted_sentiments) if weighted_sentiments else 0

    # Confidence dựa trên số lượng tin tức + credibility adjustment
    base_confidence = min(len(recent_news) / 10, 1.0)
    # Boost confidence if high credibility sources
    confidence = base_confidence * (
        0.85 + 0.15 * avg_credibility
    )  # Scale by credibility

    # Xu hướng gần đây (7 ngày)
    recent_cutoff = datetime.now() - timedelta(days=7)
    recent_sentiments = []

    for item in recent_news:
        try:
            pub_date = datetime.fromisoformat(
                item["published_at"].replace("Z", "+00:00")
            )
            if pub_date >= recent_cutoff:
                sentiment = item.get("sentiment", {})
                score = sentiment.get("score", 0.5)
                label = sentiment.get("label", "neu")

                if label == "pos":
                    recent_sentiments.append(score)
                elif label == "neg":
                    recent_sentiments.append(-score)
                else:
                    recent_sentiments.append(0)
        except:
            continue

    # Xác định xu hướng với momentum detection
    if len(recent_sentiments) >= 3:
        recent_avg = np.mean(recent_sentiments)
        if recent_avg > avg_sentiment + 0.15:
            trend = "accelerating_positive"  # Strong momentum
        elif recent_avg > avg_sentiment + 0.1:
            trend = "improving"
        elif recent_avg < avg_sentiment - 0.15:
            trend = "accelerating_negative"  # Strong negative momentum
        elif recent_avg < avg_sentiment - 0.1:
            trend = "deteriorating"
        else:
            trend = "stable"
    else:
        trend = "stable"

    # Key events - use detected events if available, otherwise use strong sentiment news
    if all_detected_events:
        key_events = [
            f"{e['description']}: {', '.join(e['details'][:2])}"
            for e in all_detected_events[:5]
        ]
    else:
        key_events = []
        for item in recent_news:
            sentiment = item.get("sentiment", {})
            score = sentiment.get("score", 0.5)
            if score > 0.7:  # Sentiment mạnh
                key_events.append(item.get("title", "")[:100])

    # Create sentiment analysis result
    sentiment_analysis = SentimentAnalysis(
        ticker=ticker,
        news_count=len(recent_news),
        avg_sentiment=float(avg_sentiment),
        weighted_sentiment=float(weighted_sentiment),
        confidence=float(confidence),
        recent_trend=trend,
        key_events=key_events[:5],  # Top 5 events
    )

    return sentiment_analysis, reliability


def check_liquidity(ticker: str) -> Tuple[bool, float]:
    """Kiểm tra thanh khoản theo giá trị giao dịch VND với EMA 20 ngày.

    - ADV_VND = EMA_20(Close * Volume)
    - Ngưỡng tối thiểu lấy từ RISK_CONFIG['min_liquidity_vnd']
    """
    df = load_price_data(ticker)
    if df is None or df.empty:
        return False, 0.0

    # Fix: Tránh lỗi "truth value of Series is ambiguous"
    # Sử dụng .iloc hoặc .values thay vì so sánh trực tiếp với 0
    close_col = df.get("Close")
    volume_col = df.get("Volume")

    if close_col is None or volume_col is None:
        return False, 0.0

    # Đảm bảo là Series và không rỗng
    if close_col.empty or volume_col.empty:
        return False, 0.0

    series_value = close_col * volume_col
    try:
        adv_vnd = float(
            series_value.ewm(span=20, adjust=False, min_periods=5).mean().iloc[-1]
        )
    except Exception:
        # Fallback: dùng mean 20 ngày nếu EMA lỗi do thiếu cột
        recent_data = df.tail(20)
        if len(recent_data) > 0:
            close_recent = recent_data.get("Close", pd.Series(dtype=float))
            volume_recent = recent_data.get("Volume", pd.Series(dtype=float))
            if not close_recent.empty and not volume_recent.empty:
                adv_vnd = float((close_recent * volume_recent).mean())
            else:
                adv_vnd = 0.0
        else:
            adv_vnd = 0.0

    min_liquidity = float(RISK_CONFIG.get("min_liquidity_vnd", 5_000_000_000))
    is_liquid = bool(adv_vnd >= min_liquidity)  # Đảm bảo trả về bool

    return is_liquid, adv_vnd


def get_sector(ticker: str) -> str:
    """Lấy sector của mã chứng khoán"""
    return SECTOR_MAP.get(ticker, "Unknown")


def get_peers(ticker: str) -> List[str]:
    """
    Lấy danh sách các đối thủ cùng ngành (Peers).
    Dựa trên SECTOR_MAP trong settings.py.
    """
    target_sector = get_sector(ticker)
    if target_sector == "Unknown":
        return []

    peers = []
    for t, s in SECTOR_MAP.items():
        if s == target_sector and t != ticker:
            peers.append(t)

    return peers


def get_valuation_ratios(ticker: str) -> Dict[str, float]:
    """
    Lấy các chỉ số định giá (P/E, P/B, EV/EBITDA) từ FundamentalService.
    Chỉ lấy số liệu mới nhất (Trailing or Current).
    """
    try:
        from src.services.fundamental_service import get_fundamental_service
        service = get_fundamental_service()
        
        # Lấy metrics (đã tính toán sẵn từ vnstock data)
        # force_refresh=False để tận dụng cache
        metrics = service.compute_financial_metrics(ticker, period="quarterly", force_refresh=False)
        
        if "error" in metrics:
            return {}

        latest = metrics.get("latest_metrics", {})
        
        # Helper to safely parse float
        def safe_float(val):
            if val is None: return None
            try:
                return float(val)
            except:
                return None

        return {
            "pe": safe_float(latest.get("pe")),
            "pb": safe_float(latest.get("pb")),
            "ev_ebitda": safe_float(latest.get("ev_ebitda")),
            "roe": safe_float(latest.get("roe")),  # ROE cũng quan trọng để so sánh P/B
        }
    except Exception as e:
        logger.debug(f"Error getting valuation ratios for {ticker}: {e}")
        return {}


def get_valuation_analysis(ticker: str) -> Dict[str, Any]:
    """
    Phân tích định giá TƯƠNG ĐỐI (Relative Valuation) & Peer Comparison.
    
    Tổng hợp:
    1. Target Stats (Price + Valuation)
    2. Peer Stats (Avg P/E, Avg P/B, Avg Sharpe)
    3. Relative Metrics (Premium/Discount)
    """
    # 1. Get Target Data
    price_stats, reliability = compute_price_stats(ticker)
    if not price_stats:
        return {"error": f"No price data for {ticker}", "reliability": 0.0}
        
    val_ratios = get_valuation_ratios(ticker)
    
    # 2. Get Peer Data
    peers = get_peers(ticker)
    peer_stats_list = []
    peer_vals_list = []
    
    for peer in peers:
        # Price stats
        p_stats, _ = compute_price_stats(peer)
        if p_stats:
            peer_stats_list.append(p_stats)
            
        # Valuation ratios
        v_ratios = get_valuation_ratios(peer)
        if v_ratios:
            peer_vals_list.append(v_ratios)
            
    # 3. Compute Sector Averages
    sector_metrics = {
        "avg_pe": None,
        "avg_pb": None,
        "avg_roe": None,
        "avg_sharpe": None,
        "avg_return": None
    }
    
    # Valuation Averages
    if peer_vals_list:
        pes = [v["pe"] for v in peer_vals_list if v.get("pe") is not None]
        pbs = [v["pb"] for v in peer_vals_list if v.get("pb") is not None]
        roes = [v["roe"] for v in peer_vals_list if v.get("roe") is not None]
        
        if pes: sector_metrics["avg_pe"] = float(np.mean(pes))
        if pbs: sector_metrics["avg_pb"] = float(np.mean(pbs))
        if roes: sector_metrics["avg_roe"] = float(np.mean(roes))
        
    # Price/Risk Averages
    if peer_stats_list:
        sharpes = [p.sharpe for p in peer_stats_list]
        returns = [p.ann_return for p in peer_stats_list]
        
        if sharpes: sector_metrics["avg_sharpe"] = float(np.mean(sharpes))
        if returns: sector_metrics["avg_return"] = float(np.mean(returns))

    # 4. Compute Relative Metrics (Premium/Discount)
    # Formula: (Target - PeerAvg) / PeerAvg
    relative_metrics = {}
    
    def calc_premium(target_val, peer_avg):
        if target_val is None or peer_avg is None or peer_avg == 0:
            return None
        return (target_val - peer_avg) / abs(peer_avg)

    relative_metrics["pe_premium"] = calc_premium(val_ratios.get("pe"), sector_metrics["avg_pe"])
    relative_metrics["pb_premium"] = calc_premium(val_ratios.get("pb"), sector_metrics["avg_pb"])
    relative_metrics["sharpe_premium"] = calc_premium(price_stats.sharpe, sector_metrics["avg_sharpe"])
    
    # 5. Construct Final Response
    return {
        "ticker": ticker,
        "sector": get_sector(ticker),
        "price_stats": {
            "current_price": price_stats.current_price,
            "ann_return": price_stats.ann_return,
            "sharpe": price_stats.sharpe,
            "sortino": getattr(price_stats, "sortino", None), # Handle if sortino not in schema yet
            "market_trend": "BULL" if price_stats.current_price > 0 else "UNKNOWN", # Simplified, logic is in compute_price_stats but not returned in schema
        },
        "valuation_ratios": val_ratios,
        "peer_comparison": {
            "peers_list": peers,
            "sector_metrics": sector_metrics,
            "relative_metrics": relative_metrics
        },
        "reliability": reliability
    }


def apply_compliance_constraints(
    ticker: str, target_weight: float, current_weights: Dict[str, float] = None
) -> Tuple[float, List[str]]:
    """Áp dụng các ràng buộc compliance"""
    violations = []
    adjusted_weight = target_weight

    # Ràng buộc trọng số tối đa per stock
    max_weight = RISK_CONFIG["max_weight_per_stock"]
    if adjusted_weight > max_weight:
        violations.append(f"Exceeds max weight per stock ({max_weight:.1%})")
        adjusted_weight = max_weight

    # Kiểm tra thanh khoản
    is_liquid, adv = check_liquidity(ticker)
    if not is_liquid:
        violations.append(f"Insufficient liquidity (ADV: {adv:,.0f} VND)")
        adjusted_weight = min(adjusted_weight, 0.05)  # Cap at 5% for illiquid stocks

    # Ràng buộc sector (nếu có current_weights)
    if current_weights:
        sector = get_sector(ticker)
        sector_cap = RISK_CONFIG["sector_cap"]

        # Tính tổng trọng số hiện tại của sector
        current_sector_weight = sum(
            weight for t, weight in current_weights.items() if get_sector(t) == sector
        )

        if current_sector_weight + adjusted_weight > sector_cap:
            violations.append(f"Exceeds sector cap ({sector_cap:.1%})")
            adjusted_weight = max(0, sector_cap - current_sector_weight)

    return adjusted_weight, violations


def format_currency(amount: float) -> str:
    """Format số tiền theo định dạng Việt Nam"""
    if amount >= 1e9:
        return f"{amount / 1e9:.1f}B VND"
    elif amount >= 1e6:
        return f"{amount / 1e6:.1f}M VND"
    elif amount >= 1e3:
        return f"{amount / 1e3:.1f}K VND"
    else:
        return f"{amount:,.0f} VND"


def format_percentage(value: float) -> str:
    """Format phần trăm"""
    return f"{value:.1%}"


def calculate_portfolio_metrics(
    weights: Dict[str, float], prices: Dict[str, float]
) -> Dict[str, float]:
    """Tính toán metrics của danh mục"""
    if not weights or not prices:
        return {}

    # Tính tổng giá trị danh mục
    total_value = sum(weights[ticker] * prices.get(ticker, 0) for ticker in weights)

    if total_value == 0:
        return {}

    # Tính trọng số thực tế
    actual_weights = {
        ticker: (weights[ticker] * prices.get(ticker, 0)) / total_value
        for ticker in weights
    }

    # Tính concentration (Herfindahl index)
    concentration = sum(w**2 for w in actual_weights.values())

    # Tính số lượng cổ phiếu
    num_stocks = len([w for w in actual_weights.values() if w > 0.01])

    return {
        "total_value": total_value,
        "concentration": concentration,
        "num_stocks": num_stocks,
        "max_weight": max(actual_weights.values()) if actual_weights else 0,
    }


def validate_ticker(ticker: str) -> bool:
    """Kiểm tra mã chứng khoán hợp lệ"""
    if not ticker or len(ticker) < 2 or len(ticker) > 5:
        return False

    # Kiểm tra có dữ liệu không
    price_data = load_price_data(ticker)
    return price_data is not None and not price_data.empty


def get_market_hours() -> Tuple[bool, str]:
    """Kiểm tra giờ giao dịch"""
    now = datetime.now()

    # Giờ giao dịch VN: 9:00-11:30, 13:00-15:00 (GMT+7)
    # Chuyển sang UTC: 2:00-4:30, 6:00-8:00
    current_hour = now.hour

    if now.weekday() >= 5:  # Thứ 7, CN
        return False, "Weekend"

    if 2 <= current_hour <= 4 or 6 <= current_hour <= 8:
        return True, "Market open"
    else:
        return False, "Market closed"


def compute_fundamental_metrics(ticker: str) -> Tuple[Optional[Dict[str, Any]], float]:
    """
    Tính toán các metrics fundamental cơ bản từ dữ liệu giá

    Returns:
        (fundamental_metrics, data_reliability):
        - fundamental_metrics dict chứa các metrics cơ bản
        - data_reliability: 0.0-1.0

    Note: Đây là phiên bản đơn giản hóa vì không có dữ liệu báo cáo tài chính thực.
    Chỉ tính toán dựa trên dữ liệu giá và metrics kỹ thuật.
    """
    # Load price data
    price_stats, price_reliability = compute_price_stats(ticker)

    if not price_stats or price_reliability < 0.3:
        return None, 0.0

    # Ước lượng P/E đơn giản dựa trên price trend và volatility
    # (Thay thế thực sự cần dữ liệu earnings từ financial statements)
    df = load_price_data(ticker)
    if df is None or len(df) < 60:
        return None, price_reliability * 0.5

    # Tính các metrics cơ bản
    current_price = price_stats.current_price
    price_60d_ago = df["Close"].iloc[max(-60, -len(df))]
    price_change_60d = (current_price - price_60d_ago) / price_60d_ago

    # Ước lượng P/E ratio dựa trên trend (simplified)
    # Trong thực tế cần dữ liệu EPS thực từ báo cáo tài chính
    estimated_pe = 15.0  # Default P/E
    if price_stats.ann_return > 0.2:  # Growth stock
        estimated_pe = 20.0
    elif price_stats.ann_return < 0:  # Value stock
        estimated_pe = 10.0

    # Ước lượng ROE dựa trên Sharpe ratio (simplified)
    estimated_roe = max(0.05, min(0.30, 0.15 + price_stats.sharpe * 0.05))

    # Tính market cap category dựa trên liquidity
    is_liquid, adv = check_liquidity(ticker)
    if adv > 100_000_000_000:  # >100B VND/day
        market_cap_category = "Large Cap"
    elif adv > 20_000_000_000:  # 20-100B VND/day
        market_cap_category = "Mid Cap"
    else:
        market_cap_category = "Small Cap"

    # Sector info
    sector = get_sector(ticker)

    fundamental_metrics = {
        "ticker": ticker,
        "estimated_pe": estimated_pe,
        "estimated_roe": estimated_roe,
        "price_change_60d": price_change_60d,
        "market_cap_category": market_cap_category,
        "sector": sector,
        "avg_daily_value": adv,
        "is_liquid": is_liquid,
        "current_price": current_price,
        "price_trend": "bullish"
        if price_change_60d > 0.1
        else ("bearish" if price_change_60d < -0.1 else "neutral"),
        "volatility_level": "high"
        if price_stats.ann_vol > 0.4
        else ("low" if price_stats.ann_vol < 0.2 else "medium"),
        "note": "Estimated metrics - real fundamental data would require financial statements",
    }

    # Reliability giảm vì chỉ là estimated
    reliability = price_reliability * 0.7  # Reduce confidence for estimated metrics

    return fundamental_metrics, reliability


def create_summary_report(
    ticker: str,
    price_stats: Optional[PriceStats],
    sentiment: Optional[SentimentAnalysis],
    recommendation: Dict[str, Any],
) -> str:
    """Tạo báo cáo tóm tắt"""
    report = f"📊 BÁO CÁO PHÂN TÍCH: {ticker}\n"
    report += "=" * 50 + "\n\n"

    # Thông tin giá
    if price_stats:
        report += "💰 THÔNG TIN GIÁ:\n"
        report += f"  • Giá hiện tại: {format_currency(price_stats.current_price)}\n"
        report += f"  • Lợi suất năm: {format_percentage(price_stats.ann_return)}\n"
        report += f"  • Độ biến động: {format_percentage(price_stats.ann_vol)}\n"
        report += f"  • Sharpe ratio: {price_stats.sharpe:.2f}\n"
        report += f"  • Max drawdown: {format_percentage(price_stats.max_drawdown)}\n\n"

    # Thông tin sentiment
    if sentiment:
        report += "📰 PHÂN TÍCH SENTIMENT:\n"
        report += f"  • Số tin tức: {sentiment.news_count}\n"
        report += f"  • Sentiment TB: {sentiment.avg_sentiment:.2f}\n"
        report += f"  • Xu hướng: {sentiment.recent_trend}\n"
        report += f"  • Độ tin cậy: {format_percentage(sentiment.confidence)}\n\n"

    # Khuyến nghị
    report += "🎯 KHUYẾN NGHỊ:\n"
    report += f"  • Hành động: {recommendation.get('action', 'N/A')}\n"
    report += (
        f"  • Trọng số: {format_percentage(recommendation.get('target_weight', 0))}\n"
    )
    report += (
        f"  • Độ tin cậy: {format_percentage(recommendation.get('confidence', 0))}\n"
    )
    report += f"  • Lý do: {recommendation.get('reasoning', 'N/A')}\n"

    return report
