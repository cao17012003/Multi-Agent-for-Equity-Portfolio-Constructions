"""
Cấu hình môi trường cho hệ thống multi-agent
"""

import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

# Đường dẫn dự án
PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data"
PRICES_DIR = DATA_DIR / "prices"
NEWS_DIR = DATA_DIR / "news"
RAG_DIR = DATA_DIR / "rag"
RAW_REPORTS_DIR = DATA_DIR / "raw_reports"  # vnstock API cache

# Tạo thư mục nếu chưa có
for dir_path in [DATA_DIR, PRICES_DIR, NEWS_DIR, RAG_DIR, RAW_REPORTS_DIR]:
    dir_path.mkdir(parents=True, exist_ok=True)


def _default_years() -> list[int]:
    """Trả về danh sách năm mặc định (4 năm gần nhất) hoặc override từ env."""
    env_years = os.getenv("FUNDAMENTAL_YEARS")
    if env_years:
        parsed = [int(y) for y in env_years.split(",") if y.strip().isdigit()]
        if parsed:
            return parsed
    current_year = datetime.utcnow().year
    return list(range(current_year - 3, current_year + 1))

# Cấu hình LLM
LLM_CONFIG = {
    "provider": os.getenv(
        "LLM_PROVIDER", "openai"
    ),  # openai (primary) - stable, no quota issues
    "openai": {
        "api_key": os.getenv("OPENAI_API_KEY"),
        "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        "temperature": 0.2,
        "max_tokens": 1000,
    },
    "gemini": {
        "api_key": os.getenv("GEMINI_API_KEY"),
        "model": os.getenv(
            "GEMINI_MODEL", "gemini-1.5-flash"
        ),  # Flash: 60 req/min (was 2.5-pro: 2 req/min)
        "temperature": 0.2,
        "max_output_tokens": 2000,  # Increased for better analysis
    },
}

# Cấu hình thu thập tin tức
NEWS_CONFIG = {
    "skip_llm": os.getenv("COLLECTOR_SKIP_LLM", "0") == "1",
    "max_items": int(os.getenv("COLLECTOR_MAX_ITEMS", "100")),
    "retention_days": int(os.getenv("NEWS_RETENTION_DAYS", "60")),
    "half_life_days": int(os.getenv("NEWS_HALF_LIFE_DAYS", "7")),
}

# Đánh giá độ tin cậy nguồn tin (News Source Credibility)
NEWS_SOURCE_CREDIBILITY = {
    # Tier 1: Nguồn chính thống, độ tin cậy cao (Official sources)
    "VnExpress": 0.95,
    "VnExpress Kinh doanh": 0.95,
    "Tuổi Trẻ": 0.90,
    "Tuổi Trẻ Online": 0.90,
    "Thanh Niên": 0.90,
    "VietnamPlus": 0.85,
    "Báo Đầu Tư": 0.85,
    "Người Lao Động": 0.85,
    
    # Tier 2: Nguồn chính thức từ sàn chứng khoán (Stock exchanges)
    "HOSE": 1.00,
    "HNX": 1.00,
    "SSC": 0.95,
    "UPCOM": 0.90,
    
    # Tier 3: Nguồn tài chính chuyên ngành (Financial media)
    "CafeF": 0.80,
    "cafef.vn": 0.80,
    "VietStock": 0.80,
    "vietstock.vn": 0.80,
    "StockBiz": 0.75,
    "Nhip Cau Dau Tu": 0.75,
    "Đầu tư Chứng khoán": 0.80,
    
    # Tier 4: Social media, forums (Lower reliability)
    "Facebook": 0.50,
    "Telegram": 0.60,
    "Forums": 0.55,
    "Reddit": 0.55,
    
    # Default for unknown sources
    "Unknown": 0.40,
}

def get_news_source_credibility(source: str) -> float:
    """
    Lấy độ tin cậy của nguồn tin
    
    Args:
        source: Tên nguồn tin
        
    Returns:
        float: Độ tin cậy từ 0.0 đến 1.0
    """
    # Normalize source name (lowercase, strip)
    source_normalized = source.strip().lower()
    
    # Check exact match first
    for key, value in NEWS_SOURCE_CREDIBILITY.items():
        if key.lower() == source_normalized:
            return value
    
    # Check partial match (contains)
    for key, value in NEWS_SOURCE_CREDIBILITY.items():
        if key.lower() in source_normalized or source_normalized in key.lower():
            return value
    
    # Return default for unknown sources
    return NEWS_SOURCE_CREDIBILITY.get("Unknown", 0.40)

# Cấu hình rủi ro
RISK_CONFIG = {
    "risk_free_rate": float(os.getenv("RISK_FREE_RATE", "0.02")),  # 2%/năm
    "target_volatility": float(os.getenv("TARGET_VOLATILITY", "0.15")),  # 15%
    "max_weight_per_stock": float(os.getenv("MAX_WEIGHT_PER_STOCK", "0.20")),  # 20%
    "min_liquidity_vnd": float(
        os.getenv("MIN_LIQUIDITY_VND", "5000000000")
    ),  # 5 tỷ VND
    "sector_cap": float(os.getenv("SECTOR_CAP", "0.30")),  # 30% per sector
    "lot_size": int(os.getenv("LOT_SIZE", "100")),  # Lot tối thiểu theo quy định VN
}

# Cấu hình backtest
BACKTEST_CONFIG = {
    "rebalance_frequency": os.getenv(
        "REBALANCE_FREQUENCY", "W"
    ),  # W (weekly) hoặc M (monthly)
    "transaction_cost": float(os.getenv("TRANSACTION_COST", "0.001")),  # 0.1%
    "cash_buffer": float(os.getenv("CASH_BUFFER", "0.05")),  # 5% cash buffer
    "turnover_threshold": float(
        os.getenv("TURNOVER_THRESHOLD", "0.02")
    ),  # chỉ tái cân nếu lệch trọng số > 2%
}

# Cấu hình AutoGen
AUTOGEN_CONFIG = {
    "max_rounds": int(os.getenv("AUTOGEN_MAX_ROUNDS", "3")),
    "human_input_mode": os.getenv("AUTOGEN_HUMAN_INPUT", "NEVER"),
    "code_execution_config": {
        "work_dir": str(PROJECT_ROOT / "work_dir"),
        "use_docker": False,
    },
}

# Cấu hình Database
DATABASE_CONFIG = {
    "host": os.getenv("DB_HOST", "postgres"),
    "port": int(os.getenv("DB_PORT", "5432")),
    "database": os.getenv("DB_NAME", "autogen_db"),
    "user": os.getenv("DB_USER", "autogen_user"),
    "password": os.getenv("DB_PASSWORD", "autogen_pass"),
}

# ------------------------------------------------------------------ #
# Cấu hình Qdrant Vector Database (cho Fundamental Agent RAG)
# ------------------------------------------------------------------ #
QDRANT_CONFIG = {
    "url": os.getenv("QDRANT_URL", "http://localhost:6333"),
    "collection": os.getenv("QDRANT_COLLECTION", "rag_chunks"),
    "embedding_model": os.getenv("QDRANT_EMBEDDING_MODEL", "text-embedding-3-small"),
    "embedding_dims": int(os.getenv("QDRANT_EMBEDDING_DIMS", "1536")),
}

# ------------------------------------------------------------------ #
# Cấu hình Fundamental Agent
# ------------------------------------------------------------------ #
FUNDAMENTAL_CONFIG = {
    "chunking": {
        "max_tokens": int(os.getenv("FUNDAMENTAL_CHUNK_SIZE", "1800")),
        "overlap": int(os.getenv("FUNDAMENTAL_CHUNK_OVERLAP", "200")),
    },
    "retriever": {
        "top_k": int(os.getenv("FUNDAMENTAL_TOP_K", "6")),
        "min_score": float(os.getenv("FUNDAMENTAL_MIN_SCORE", "0.35")),
    },
    "report_pull": {
        "preferred_sources": ["vnstock"],
        "vnstock_sources": ["VCI", "TCBS"],
        "lang": "vi",
        "retry": 3,
        "refresh_days": int(os.getenv("FUNDAMENTAL_REFRESH_DAYS", "7")),
    },
    # Danh sách năm mặc định cho phân tích 4 năm (cửa sổ trượt); override qua env FUNDAMENTAL_YEARS
    "years": _default_years(),
    "watchlist": None,  # Will use WATCHLIST
}

# Danh sách mã chứng khoán theo dõi (Pure Technology Sector)
WATCHLIST = [
    "FPT",  # FPT Corporation - IT Services/Software (Top tier)
    "CMG",  # CMC Corporation - IT Services (Mid tier)
    "ELC",  # Elcom Corporation - Telecom/Electronics
    "DGW",  # Digiworld - IT Distribution
    "SAM",  # SACOM - IT Services (replaced PET)
    "CTR",  # Viettel Construction - ICT Infrastructure
    "VGI",  # Viettel Global Investment - Telecom International
    "SGT",  # Saigon Telecom & Tech - Telecom/IT (replaced VMS)
    "FOX",  # FPT Telecom - Communication Services
    "ITD",  # IT&T Development - IT Services (replaced VTP)
]

# Mapping sector (Unified Technology Sector for consistent thresholds)
SECTOR_MAP = {
    "FPT": "Technology",
    "CMG": "Technology",  # IT Services
    "ELC": "Technology",  # Telecom/Electronics
    "DGW": "Technology",  # IT Distribution
    "SAM": "Technology",  # IT Services (NEW)
    "CTR": "Technology",  # ICT Infrastructure
    "VGI": "Technology",  # Telecom International
    "SGT": "Technology",  # Telecom/IT (NEW)
    "FOX": "Communication Services",  # Telecom (keep separate for telecom-specific metrics)
    "ITD": "Technology",  # IT Services (NEW)
}


def get_llm_config() -> Dict[str, Any]:
    """Lấy cấu hình LLM theo provider"""
    provider = LLM_CONFIG["provider"]
    if provider not in LLM_CONFIG:
        raise ValueError(f"Unsupported LLM provider: {provider}")
    return LLM_CONFIG[provider]


def validate_config() -> bool:
    """Kiểm tra cấu hình hợp lệ"""
    # Kiểm tra API key
    provider = LLM_CONFIG["provider"]
    if provider == "openai" and not LLM_CONFIG["openai"]["api_key"]:
        print("❌ Missing OPENAI_API_KEY")
        return False
    elif provider == "gemini" and not LLM_CONFIG["gemini"]["api_key"]:
        print("❌ Missing GEMINI_API_KEY")
        return False

    # Kiểm tra thư mục
    for dir_path in [PRICES_DIR, NEWS_DIR]:
        if not dir_path.exists():
            print(f"❌ Directory not found: {dir_path}")
            return False

    print("✅ Configuration validated")
    return True


# Export API keys for direct import
OPENAI_API_KEY = LLM_CONFIG["openai"]["api_key"]
GEMINI_API_KEY = LLM_CONFIG["gemini"]["api_key"]
LLM_PROVIDER = LLM_CONFIG["provider"]


# ------------------------------------------------------------------ #
# Helper functions cho Qdrant và Fundamental Agent
# ------------------------------------------------------------------ #

def get_qdrant_config() -> Dict[str, Any]:
    """Lấy cấu hình Qdrant Vector Database."""
    return QDRANT_CONFIG.copy()


def get_fundamental_config() -> Dict[str, Any]:
    """Lấy cấu hình Fundamental Agent."""
    cfg = FUNDAMENTAL_CONFIG.copy()
    cfg["watchlist"] = cfg.get("watchlist") or WATCHLIST
    return cfg


# Risk-free rate dynamic helper
def get_risk_free_rate() -> float:
    """Trả về lãi suất phi rủi ro hiện tại.

    Ưu tiên theo thứ tự:
    1) ENV RISK_FREE_RATE (float)
    2) File data/risk_free_rate.txt (ví dụ: 0.025 cho 2.5%/năm)
    3) RISK_CONFIG['risk_free_rate'] mặc định
    """
    try:
        if os.getenv("RISK_FREE_RATE") is not None:
            return float(os.getenv("RISK_FREE_RATE"))
    except Exception:
        pass

    try:
        rf_file = DATA_DIR / "risk_free_rate.txt"
        if rf_file.exists():
            content = rf_file.read_text(encoding="utf-8").strip()
            return float(content)
    except Exception:
        pass

    return float(RISK_CONFIG.get("risk_free_rate", 0.02))
