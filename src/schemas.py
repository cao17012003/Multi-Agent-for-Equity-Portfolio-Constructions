"""
Data schemas cho hệ thống multi-agent
"""

from datetime import datetime
from typing import List, Dict, Any, Optional, Literal
from pydantic import BaseModel, Field
from enum import Enum

class SentimentLabel(str, Enum):
    POSITIVE = "pos"
    NEUTRAL = "neu"
    NEGATIVE = "neg"

class Category(str, Enum):
    COMPANY = "company"
    MACRO = "macro"
    SECTOR = "sector"
    POLICY = "policy"
    EARNINGS = "earnings"
    M_A = "m&a"

class NewsItem(BaseModel):
    """Schema cho tin tức"""
    id: str = Field(..., description="Hash ID của tin tức")
    published_at: str = Field(..., description="Thời gian đăng ISO-8601 UTC")
    published_ts: int = Field(..., description="Timestamp epoch giây")
    source: str = Field(..., description="Nguồn tin tức")
    title: str = Field(..., description="Tiêu đề tin tức")
    url: str = Field(..., description="URL tin tức")
    summary: str = Field(..., description="Tóm tắt tin tức")
    sentiment: Dict[str, Any] = Field(..., description="Sentiment analysis")
    tickers: List[str] = Field(default=[], description="Danh sách mã chứng khoán liên quan")
    category: Category = Field(..., description="Phân loại tin tức")
    entities: List[str] = Field(default=[], description="Named entities")
    tags: List[str] = Field(default=[], description="Tags")
    score_eff: float = Field(..., description="Time-decayed score")

class PriceData(BaseModel):
    """Schema cho dữ liệu giá"""
    ticker: str = Field(..., description="Mã chứng khoán")
    date: str = Field(..., description="Ngày giao dịch")
    open: float = Field(..., description="Giá mở cửa")
    high: float = Field(..., description="Giá cao nhất")
    low: float = Field(..., description="Giá thấp nhất")
    close: float = Field(..., description="Giá đóng cửa")
    adj_close: float = Field(..., description="Giá đóng cửa điều chỉnh")
    volume: int = Field(..., description="Khối lượng giao dịch")

class PriceStats(BaseModel):
    """Schema cho thống kê giá"""
    ticker: str = Field(..., description="Mã chứng khoán")
    ann_return: float = Field(..., description="Lợi suất năm hóa")
    ann_vol: float = Field(..., description="Độ biến động năm hóa")
    sharpe: float = Field(..., description="Sharpe ratio")
    max_drawdown: float = Field(..., description="Maximum drawdown")
    current_price: float = Field(..., description="Giá hiện tại")
    avg_volume: float = Field(..., description="Khối lượng trung bình")
    last_updated: str = Field(..., description="Thời gian cập nhật cuối")

class SentimentAnalysis(BaseModel):
    """Schema cho phân tích sentiment"""
    ticker: str = Field(..., description="Mã chứng khoán")
    news_count: int = Field(..., description="Số lượng tin tức")
    avg_sentiment: float = Field(..., description="Sentiment trung bình")
    weighted_sentiment: float = Field(..., description="Sentiment có trọng số thời gian")
    confidence: float = Field(..., description="Độ tin cậy")
    recent_trend: Literal["improving", "deteriorating", "stable"] = Field(..., description="Xu hướng gần đây")
    key_events: List[str] = Field(default=[], description="Sự kiện quan trọng")

class Recommendation(BaseModel):
    """Schema cho khuyến nghị"""
    action: Literal["BUY", "HOLD", "SELL"] = Field(..., description="Hành động")
    confidence: float = Field(..., description="Độ tin cậy (0-1)")
    target_weight: float = Field(..., description="Trọng số mục tiêu (0-1)")
    reasoning: str = Field(..., description="Lý do")
    risk_level: Literal["LOW", "MEDIUM", "HIGH"] = Field(..., description="Mức độ rủi ro")

class AgentResponse(BaseModel):
    """Schema cho phản hồi của agent"""
    agent_name: str = Field(..., description="Tên agent")
    ticker: str = Field(..., description="Mã chứng khoán")
    recommendation: Recommendation = Field(..., description="Khuyến nghị")
    supporting_data: Dict[str, Any] = Field(default={}, description="Dữ liệu hỗ trợ")
    timestamp: str = Field(..., description="Thời gian phân tích")

class DebateRound(BaseModel):
    """Schema cho một vòng tranh luận"""
    round_number: int
    opinions: Dict[str, Dict[str, Any]] = Field(..., description="Ý kiến của các agent trong vòng này")
    consensus_reached: bool = Field(..., description="Đã đạt đồng thuận chưa")
    consensus_action: Optional[str] = Field(None, description="Hành động đồng thuận nếu có")

class ConsensusResult(BaseModel):
    """Schema cho kết quả đồng thuận"""
    ticker: str = Field(..., description="Mã chứng khoán")
    final_recommendation: Recommendation = Field(..., description="Khuyến nghị cuối cùng")
    agent_contributions: List[AgentResponse] = Field(..., description="Đóng góp của các agent")
    debate_summary: str = Field(..., description="Tóm tắt tranh luận")
    debate_history: List[DebateRound] = Field(default=[], description="Lịch sử chi tiết các vòng tranh luận")
    confidence_score: float = Field(..., description="Điểm tin cậy tổng thể")
    timestamp: str = Field(..., description="Thời gian tạo kết quả")

class PortfolioAllocation(BaseModel):
    """Schema cho phân bổ danh mục"""
    ticker: str = Field(..., description="Mã chứng khoán")
    target_weight: float = Field(..., description="Trọng số mục tiêu")
    current_weight: float = Field(..., description="Trọng số hiện tại")
    action: Literal["BUY", "HOLD", "SELL"] = Field(..., description="Hành động")
    quantity: int = Field(..., description="Số lượng cần giao dịch")
    estimated_cost: float = Field(..., description="Chi phí ước tính")
    risk_metrics: Dict[str, float] = Field(default={}, description="Chỉ số rủi ro")

class BacktestResult(BaseModel):
    """Schema cho kết quả backtest"""
    start_date: str = Field(..., description="Ngày bắt đầu")
    end_date: str = Field(..., description="Ngày kết thúc")
    total_return: float = Field(..., description="Tổng lợi suất")
    annualized_return: float = Field(..., description="Lợi suất năm hóa")
    volatility: float = Field(..., description="Độ biến động")
    sharpe_ratio: float = Field(..., description="Sharpe ratio")
    max_drawdown: float = Field(..., description="Maximum drawdown")
    win_rate: float = Field(..., description="Tỷ lệ thắng")
    total_trades: int = Field(..., description="Tổng số giao dịch")
    transaction_costs: float = Field(..., description="Chi phí giao dịch")
    portfolio_values: List[float] = Field(..., description="Giá trị danh mục theo thời gian")
    dates: List[str] = Field(..., description="Danh sách ngày")

class SystemStatus(BaseModel):
    """Schema cho trạng thái hệ thống"""
    status: Literal["healthy", "warning", "error"] = Field(..., description="Trạng thái")
    last_news_update: Optional[str] = Field(None, description="Cập nhật tin tức cuối")
    last_price_update: Optional[str] = Field(None, description="Cập nhật giá cuối")
    active_agents: int = Field(..., description="Số agent đang hoạt động")
    pending_tasks: int = Field(..., description="Số task đang chờ")
    error_count: int = Field(..., description="Số lỗi")
    performance_metrics: Dict[str, float] = Field(default={}, description="Chỉ số hiệu suất")

# Utility functions
def create_news_item(
    id: str,
    published_at: str,
    source: str,
    title: str,
    url: str,
    summary: str,
    sentiment: Dict[str, Any],
    tickers: List[str] = None,
    category: Category = Category.MACRO
) -> NewsItem:
    """Tạo NewsItem với các giá trị mặc định"""
    from datetime import datetime
    import time
    
    # Parse published_at để tạo timestamp
    try:
        dt = datetime.fromisoformat(published_at.replace('Z', '+00:00'))
        published_ts = int(dt.timestamp())
    except:
        published_ts = int(time.time())
    
    # Tính score_eff (time-decayed)
    age_days = (time.time() - published_ts) / (24 * 3600)
    half_life = 7  # 7 ngày
    sentiment_score = sentiment.get('score', 0.5)
    sentiment_label = sentiment.get('label', 'neu')
    
    # Tính score có dấu
    sign = 1 if sentiment_label == 'pos' else (-1 if sentiment_label == 'neg' else 0)
    score_eff = sign * sentiment_score * (0.5 ** (age_days / half_life))
    
    return NewsItem(
        id=id,
        published_at=published_at,
        published_ts=published_ts,
        source=source,
        title=title,
        url=url,
        summary=summary,
        sentiment=sentiment,
        tickers=tickers or [],
        category=category,
        entities=[],
        tags=[],
        score_eff=score_eff
    )

def validate_json_schema(data: Dict[str, Any], schema_class: type) -> bool:
    """Kiểm tra dữ liệu có đúng schema không"""
    try:
        schema_class(**data)
        return True
    except Exception as e:
        print(f"Schema validation error: {e}")
        return False
