"""
Event Detection Module - Phát hiện tự động các sự kiện quan trọng trong tin tức
"""

import re
from typing import Dict, List, Any


# Patterns để phát hiện các loại sự kiện
EVENT_PATTERNS = {
    "earnings": {
        "keywords": [
            "lợi nhuận",
            "doanh thu",
            "kết quả kinh doanh",
            "báo cáo tài chính",
            "BCTC",
            "EPS",
            "ROE",
            "ROA",
        ],
        "patterns": [
            r"lợi nhuận.*(?:tăng|giảm|tăng trưởng).*(\d+(?:\.\d+)?)\s*%",
            r"doanh thu.*(?:tăng|giảm|tăng trưởng).*(\d+(?:\.\d+)?)\s*%",
            r"EPS\s*(?:đạt|là)?\s*(\d+(?:[\.,]\d+)?)",
            r"(?:lãi|lỗ)\s*(?:ròng|thuần).*(\d+(?:\.\d+)?)\s*(?:tỷ|triệu|nghìn tỷ)",
        ],
        "impact_weight": 1.5,
        "description": "Báo cáo kết quả kinh doanh",
    },
    "dividend": {
        "keywords": [
            "cổ tức",
            "chia cổ tức",
            "tỷ lệ cổ tức",
            "trả cổ tức",
            "chi trả cổ tức",
        ],
        "patterns": [
            r"cổ tức.*(\d+(?:\.\d+)?)\s*%",
            r"chia.*(\d+(?:[\.,]\d+)?)\s*đồng.*cổ phiếu",
            r"tỷ lệ\s*(?:cổ tức|chi trả).*(\d+)\s*:\s*(\d+)",
        ],
        "impact_weight": 1.3,
        "description": "Thông báo chi trả cổ tức",
    },
    "merger_acquisition": {
        "keywords": [
            "mua lại",
            "sáp nhập",
            "M&A",
            "thâu tóm",
            "mua cổ phần",
            "thoái vốn",
        ],
        "patterns": [
            r"mua.*(\d+(?:\.\d+)?)\s*%.*cổ phần",
            r"thâu tóm.*(\d+(?:\.\d+)?)\s*(?:tỷ|triệu|nghìn tỷ)",
            r"sáp nhập.*(\d+(?:\.\d+)?)\s*(?:tỷ|triệu)",
            r"thoái vốn.*(\d+(?:\.\d+)?)\s*%",
        ],
        "impact_weight": 2.0,
        "description": "Hoạt động M&A",
    },
    "leadership_change": {
        "keywords": [
            "bổ nhiệm",
            "miễn nhiệm",
            "từ nhiệm",
            "CEO mới",
            "Chủ tịch mới",
            "Tổng giám đốc",
            "thay đổi nhân sự",
        ],
        "patterns": [
            r"bổ nhiệm.*(?:CEO|Chủ tịch|Tổng giám đốc)",
            r"từ nhiệm.*(?:CEO|Chủ tịch|Tổng giám đốc)",
            r"miễn nhiệm.*(?:CEO|Chủ tịch|Tổng giám đốc)",
        ],
        "impact_weight": 1.2,
        "description": "Thay đổi lãnh đạo",
    },
    "regulation": {
        "keywords": [
            "cảnh báo",
            "phạt",
            "vi phạm",
            "thanh tra",
            "kiểm toán",
            "đình chỉ",
            "tạm ngừng",
            "xử phạt",
        ],
        "patterns": [
            r"phạt.*(\d+(?:\.\d+)?)\s*(?:tỷ|triệu|nghìn tỷ)",
            r"bị.*(?:cảnh báo|đình chỉ|tạm ngừng|xử phạt)",
            r"vi phạm.*(\d+(?:\.\d+)?)\s*(?:tỷ|triệu)",
        ],
        "impact_weight": 1.8,
        "description": "Vấn đề pháp lý/quy định",
    },
    "expansion": {
        "keywords": [
            "đầu tư",
            "mở rộng",
            "dự án mới",
            "nhà máy mới",
            "khai trương",
            "triển khai",
            "mở chi nhánh",
        ],
        "patterns": [
            r"đầu tư.*(\d+(?:\.\d+)?)\s*(?:tỷ|triệu|nghìn tỷ)",
            r"dự án.*(?:trị giá|quy mô).*(\d+(?:\.\d+)?)\s*(?:tỷ|triệu|nghìn tỷ)",
            r"mở rộng.*(\d+(?:\.\d+)?)\s*(?:tỷ|triệu)",
        ],
        "impact_weight": 1.4,
        "description": "Mở rộng đầu tư",
    },
    "stock_issuance": {
        "keywords": [
            "phát hành cổ phiếu",
            "chào bán",
            "tăng vốn",
            "phát hành riêng lẻ",
            "IPO",
        ],
        "patterns": [
            r"phát hành.*(\d+(?:\.\d+)?)\s*(?:triệu|tỷ)\s*cổ phiếu",
            r"tăng vốn.*(\d+(?:\.\d+)?)\s*(?:tỷ|triệu)",
            r"chào bán.*(\d+(?:\.\d+)?)\s*(?:triệu|tỷ)",
        ],
        "impact_weight": 1.3,
        "description": "Phát hành cổ phiếu",
    },
    "partnership": {
        "keywords": [
            "hợp tác",
            "ký kết",
            "thỏa thuận",
            "đối tác",
            "liên doanh",
            "liên kết",
        ],
        "patterns": [
            r"(?:hợp tác|ký kết).*(?:trị giá|quy mô).*(\d+(?:\.\d+)?)\s*(?:tỷ|triệu)",
            r"thỏa thuận.*(\d+(?:\.\d+)?)\s*(?:tỷ|triệu)",
        ],
        "impact_weight": 1.2,
        "description": "Hợp tác chiến lược",
    },
}


def detect_events(news_item: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Phát hiện các sự kiện đặc biệt trong tin tức
    
    Args:
        news_item: Dict chứa thông tin tin tức (title, summary)
        
    Returns:
        List[Dict]: Danh sách các sự kiện phát hiện được
    """
    # Combine title and summary for analysis
    text = f"{news_item.get('title', '')} {news_item.get('summary', '')}".lower()
    
    detected_events = []
    
    for event_type, config in EVENT_PATTERNS.items():
        # Check keywords
        keyword_match = any(keyword in text for keyword in config["keywords"])
        
        if keyword_match:
            # Extract details using patterns
            details = []
            for pattern in config["patterns"]:
                matches = re.findall(pattern, text, re.IGNORECASE)
                if matches:
                    # Handle both single and tuple matches
                    for match in matches:
                        if isinstance(match, tuple):
                            details.append(" ".join(str(m) for m in match))
                        else:
                            details.append(str(match))
            
            # Calculate confidence based on whether we extracted numerical details
            confidence = 0.8 if details else 0.6  # Higher confidence with numbers
            
            detected_events.append(
                {
                    "type": event_type,
                    "description": config["description"],
                    "details": details[:3],  # Top 3 details only
                    "impact_weight": config["impact_weight"],
                    "confidence": confidence,
                }
            )
    
    # Sort by impact_weight (highest first)
    detected_events.sort(key=lambda x: x["impact_weight"], reverse=True)
    
    return detected_events


def calculate_event_impact_multiplier(events: List[Dict[str, Any]]) -> float:
    """
    Tính hệ số impact tổng hợp từ các events
    
    Args:
        events: Danh sách events đã detect
        
    Returns:
        float: Multiplier từ 0.5 đến 2.0
    """
    if not events:
        return 1.0
    
    # Lấy event có impact cao nhất
    max_impact = max(
        event["impact_weight"] * event["confidence"] for event in events
    )
    
    # Normalize về range 0.7 - 1.5
    # earnings với confidence cao: ~1.5 * 0.8 = 1.2
    # regulation với confidence cao: ~1.8 * 0.8 = 1.44
    return min(1.5, max(0.7, max_impact))


def get_event_summary(events: List[Dict[str, Any]]) -> str:
    """
    Tạo summary ngắn gọn về các events
    
    Args:
        events: Danh sách events
        
    Returns:
        str: Summary text
    """
    if not events:
        return "Không phát hiện sự kiện đặc biệt"
    
    summaries = []
    for event in events[:3]:  # Top 3 events
        if event["details"]:
            summaries.append(
                f"{event['description']} ({', '.join(event['details'][:2])})"
            )
        else:
            summaries.append(event["description"])
    
    return "; ".join(summaries)


def categorize_event_sentiment(event_type: str) -> str:
    """
    Phán đoán sentiment bias dựa trên loại event
    
    Args:
        event_type: Loại event
        
    Returns:
        str: "POSITIVE", "NEGATIVE", hoặc "NEUTRAL"
    """
    positive_events = {"earnings", "dividend", "expansion", "partnership"}
    negative_events = {"regulation"}
    
    if event_type in positive_events:
        return "POSITIVE"
    elif event_type in negative_events:
        return "NEGATIVE"
    else:
        return "NEUTRAL"
