"""
Intelligent Fallback Logic for Agents when LLM fails
Dựa trên dữ liệu thực tế thay vì chỉ trả về HOLD
"""

from typing import Dict, Any
from src.schemas import Recommendation


def intelligent_sentiment_fallback(
    sentiment_data: Dict[str, Any],
    data_reliability: float
) -> Recommendation:
    """
    Fallback logic cho Sentiment Agent khi LLM fail
    Dựa vào sentiment metrics thực tế để quyết định
    """
    avg_sentiment = sentiment_data.get("avg_sentiment", 0)
    weighted_sentiment = sentiment_data.get("weighted_sentiment", 0)
    news_count = sentiment_data.get("news_count", 0)
    trend = sentiment_data.get("recent_trend", "stable")
    
    # Decision logic dựa trên dữ liệu
    if weighted_sentiment > 0.3:
        action = "BUY"
        base_confidence = 0.65
        base_weight = 0.12
    elif weighted_sentiment < -0.3:
        action = "SELL"
        base_confidence = 0.60
        base_weight = 0.0
    else:
        action = "HOLD"
        base_confidence = 0.55
        base_weight = 0.08
    
    # Adjust by trend
    if trend in ["improving", "accelerating_positive"]:
        base_confidence += 0.10
        base_weight += 0.03
    elif trend in ["deteriorating", "accelerating_negative"]:
        base_confidence -= 0.10
        base_weight = max(0, base_weight - 0.03)
    
    # Adjust by data reliability
    confidence = base_confidence * (0.6 + 0.4 * data_reliability)
    target_weight = base_weight * (0.7 + 0.3 * data_reliability)
    
    # Risk level
    if abs(weighted_sentiment) > 0.5:
        risk_level = "LOW" if weighted_sentiment > 0 else "HIGH"
    else:
        risk_level = "MEDIUM"
    
    # Create explanation
    explanation = {
        "summary": f"[Fallback] {action} dựa trên sentiment {weighted_sentiment:.2f}",
        "sentiment_analysis": f"Weighted sentiment {weighted_sentiment:.2f} từ {news_count} tin tức. Avg sentiment {avg_sentiment:.2f}",
        "event_impact": "LLM không khả dụng - chưa phân tích events",
        "source_quality": f"Dữ liệu từ {news_count} nguồn tin, reliability {data_reliability:.0%}",
        "momentum": f"Xu hướng: {trend}",
        "data_reliability": f"Độ tin cậy {data_reliability:.0%}",
        "decision_logic": f"Do LLM fail, quyết định dựa vào logic: weighted_sentiment {weighted_sentiment:.2f} {'>' if weighted_sentiment > 0.3 else '<'} 0.3 threshold → {action}. Confidence điều chỉnh theo reliability."
    }
    
    return Recommendation(
        action=action,
        confidence=min(confidence, 0.7),  # Cap at 0.7 for fallback
        target_weight=min(target_weight, 0.15),  # Cap weight
        reasoning=f"[LLM Fallback] {action} based on weighted_sentiment {weighted_sentiment:.2f}",
        risk_level=risk_level,
        key_factors=[f"sentiment_{weighted_sentiment:.2f}", f"trend_{trend}", "llm_fallback"],
        explanation=explanation
    )


def intelligent_valuation_fallback(
    price_stats: Dict[str, Any],
    data_reliability: float
) -> Recommendation:
    """
    Fallback logic cho Valuation Agent khi LLM fail.
    Dựa vào price metrics để quyết định.

    Args:
        price_stats: Dict chứa các metrics từ compute_price_stats()
        data_reliability: Độ tin cậy dữ liệu (0.0-1.0)

    Returns:
        Recommendation với action, confidence, target_weight
    """
    sharpe = price_stats.get("sharpe", 0)
    ann_return = price_stats.get("ann_return", 0)
    max_drawdown = price_stats.get("max_drawdown", 0)
    ann_vol = price_stats.get("ann_vol", 0.3)

    # Get enhanced metrics if available (FIX: Dict dùng .get(), không phải getattr)
    sortino = price_stats.get("sortino", sharpe)
    market_trend = price_stats.get("market_trend", "SIDEWAYS")
    vol_regime = price_stats.get("vol_regime", "NORMAL")
    
    # Decision logic
    # Strong BUY: Sortino > 1.0 AND market BULL
    # BUY: Sharpe > 0.5 OR return > 10%
    # SELL: Sharpe < 0 OR return < -10%
    # HOLD: otherwise
    
    if sortino > 1.0 and market_trend == "BULL":
        action = "BUY"
        base_confidence = 0.70
        base_weight = 0.15
        risk_level = "LOW"
    elif sharpe > 0.5 or ann_return > 0.10:
        action = "BUY"
        base_confidence = 0.60
        base_weight = 0.12
        risk_level = "MEDIUM"
    elif sharpe < 0 or ann_return < -0.10 or max_drawdown < -0.30:
        action = "SELL"
        base_confidence = 0.65
        base_weight = 0.0
        risk_level = "HIGH"
    else:
        action = "HOLD"
        base_confidence = 0.55
        base_weight = 0.08
        risk_level = "MEDIUM"
    
    # Adjust by market regime
    if market_trend == "BEAR" and action == "BUY":
        # Be more cautious in BEAR
        base_confidence -= 0.15
        base_weight -= 0.05
    elif market_trend == "BULL" and action == "BUY":
        # More aggressive in BULL
        base_confidence += 0.05
        base_weight += 0.03
    
    # Adjust by volatility
    if vol_regime == "HIGH":
        base_confidence -= 0.10
        base_weight = max(0, base_weight - 0.03)
    
    # Final adjustments
    confidence = base_confidence * (0.6 + 0.4 * data_reliability)
    target_weight = max(0, base_weight * (0.7 + 0.3 * data_reliability))
    
    # Create explanation
    explanation = {
        "summary": f"[Fallback] {action} dựa trên Sharpe {sharpe:.2f}, market {market_trend}",
        "risk_metrics": f"Sharpe {sharpe:.2f}, Sortino {sortino:.2f}. Không có VaR/CVaR do LLM fail",
        "market_regime": f"Market {market_trend}, volatility {vol_regime}",
        "volume_analysis": "Chưa phân tích volume do LLM không khả dụng",
        "technical_signals": f"Return {ann_return:.1%}, Volatility {ann_vol:.1%}, Drawdown {max_drawdown:.1%}",
        "data_reliability": f"{data_reliability:.0%}",
        "decision_logic": f"Do LLM fail, dùng rule-based: Sharpe {sharpe:.2f} {'>' if sharpe > 0.5 else '<'} 0.5, market {market_trend} → {action}. Weight {target_weight:.2f}"
    }
    
    return Recommendation(
        action=action,
        confidence=min(confidence, 0.7),  # Cap for fallback
        target_weight=min(target_weight, 0.15),
        reasoning=f"[LLM Fallback] {action} based on Sharpe {sharpe:.2f}, market {market_trend}",
        risk_level=risk_level,
        key_factors=[f"sharpe_{sharpe:.2f}", f"market_{market_trend}", "llm_fallback"],
        explanation=explanation
    )
