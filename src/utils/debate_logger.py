"""
Debate Logger - Ghi log chi tiết cho Multi-Round Debate System.

Ghi lại:
- Agent Tổng (Orchestrator) decisions
- 3 Agents (Fundamental, Sentiment, Valuation) responses
- Tools được gọi và kết quả
- Debate flow và convergence

Logs được lưu vào: logs/debate_YYYYMMDD_HHMMSS_TICKER.log

Author: AlphaAgents R&D Team
"""

import os
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# Thư mục logs
LOGS_DIR = Path(__file__).parent.parent.parent / "logs"
LOGS_DIR.mkdir(exist_ok=True)


class DebateLogger:
    """Logger chuyên dụng cho Multi-Round Debate."""
    
    def __init__(self, ticker: str, session_id: Optional[str] = None):
        """
        Khởi tạo logger cho một phiên debate.
        
        Args:
            ticker: Mã cổ phiếu đang phân tích
            session_id: ID phiên (optional, tự sinh nếu không có)
        """
        self.ticker = ticker
        self.session_id = session_id or datetime.now().strftime("%Y%m%d_%H%M%S")
        self.start_time = datetime.now()
        
        # Tạo file log
        log_filename = f"debate_{self.session_id}_{ticker}.log"
        self.log_path = LOGS_DIR / log_filename
        
        # Setup file logger
        self.logger = logging.getLogger(f"debate.{self.session_id}")
        self.logger.setLevel(logging.DEBUG)
        self.logger.handlers = []  # Clear existing handlers
        
        # File handler - ghi tất cả
        file_handler = logging.FileHandler(self.log_path, encoding='utf-8')
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(file_formatter)
        self.logger.addHandler(file_handler)
        
        # Console handler - chỉ INFO trở lên
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter('%(asctime)s | %(message)s', datefmt='%H:%M:%S')
        console_handler.setFormatter(console_formatter)
        self.logger.addHandler(console_handler)
        
        # Log header
        self._log_header()
    
    def _log_header(self):
        """Ghi header của file log."""
        self.logger.info("=" * 80)
        self.logger.info(f"🎯 MULTI-ROUND DEBATE SESSION")
        self.logger.info(f"   Ticker: {self.ticker}")
        self.logger.info(f"   Session ID: {self.session_id}")
        self.logger.info(f"   Started: {self.start_time.isoformat()}")
        self.logger.info(f"   Log file: {self.log_path}")
        self.logger.info("=" * 80)
    
    def log_round_start(self, round_num: int, max_rounds: int):
        """Ghi bắt đầu một round."""
        self.logger.info("")
        self.logger.info("=" * 80)
        self.logger.info(f"📍 ROUND {round_num}/{max_rounds}")
        self.logger.info("=" * 80)
        
        # Force flush
        for handler in self.logger.handlers:
            handler.flush()

    
    def log_agent_message(self, agent_name: str, message: str, message_type: str = "response"):
        """
        Ghi message từ một agent.
        
        Args:
            agent_name: Tên agent (fundamental, sentiment, valuation, orchestrator)
            message: Nội dung message
            message_type: Loại message (response, tool_call, opinion, etc.)
        """
        agent_emoji = {
            "fundamental": "📊",
            "sentiment": "📰", 
            "valuation": "📈",
            "orchestrator": "🎯",
            "system": "⚙️"
        }.get(agent_name.lower(), "💬")
        
        self.logger.info(f"\n{agent_emoji} [{agent_name.upper()}] - {message_type}")
        # Log full content for complete audit trail
        if len(message) > 2000:
            self.logger.debug(f"   Content: {message[:2000]}... (truncated, total length: {len(message)})")
        else:
            self.logger.debug(f"   Content: {message}")
        
        # Force flush to ensure logs are written immediately
        for handler in self.logger.handlers:
            handler.flush()
    
    def log_tool_call(self, agent_name: str, tool_name: str, args: Dict, result: Any):
        """Ghi tool được gọi và kết quả."""
        self.logger.info(f"   🔧 Tool: {tool_name}")
        self.logger.debug(f"      Args: {json.dumps(args, ensure_ascii=False, default=str)}")
        
        result_str = json.dumps(result, ensure_ascii=False, default=str) if isinstance(result, dict) else str(result)
        self.logger.debug(f"      Result: {result_str[:300]}..." if len(result_str) > 300 else f"      Result: {result_str}")
    
    def log_agent_opinion(self, agent_name: str, action: str, confidence: float, reasoning: str):
        """Ghi opinion của agent."""
        self.logger.info(f"\n   📝 Opinion từ {agent_name}:")
        self.logger.info(f"      Action: {action} | Confidence: {confidence:.2f}")
        self.logger.info(f"      Reasoning: {reasoning[:200]}...")
        
        # Force flush
        for handler in self.logger.handlers:
            handler.flush()

    
    def log_convergence_check(self, opinions: Dict, is_converged: bool, reason: str):
        """Ghi kiểm tra convergence."""
        self.logger.info(f"\n   🔍 Convergence Check:")
        for agent, opinion in opinions.items():
            self.logger.info(f"      {agent}: {opinion.get('action', 'N/A')} ({opinion.get('confidence', 0):.2f})")
        self.logger.info(f"      Result: {'✅ CONVERGED' if is_converged else '❌ NOT CONVERGED'} - {reason}")
        
        # Force flush
        for handler in self.logger.handlers:
            handler.flush()

    
    def log_final_result(self, action: str, confidence: float, reasoning: str, total_rounds: int):
        """Ghi kết quả cuối cùng."""
        duration = (datetime.now() - self.start_time).total_seconds()
        
        self.logger.info("")
        self.logger.info("=" * 80)
        self.logger.info(f"🏁 FINAL RESULT")
        self.logger.info("=" * 80)
        self.logger.info(f"   Action: {action}")
        self.logger.info(f"   Confidence: {confidence:.2f}")
        self.logger.info(f"   Total Rounds: {total_rounds}")
        self.logger.info(f"   Duration: {duration:.2f}s")
        self.logger.info(f"   Reasoning: {reasoning}")
        self.logger.info("=" * 80)
    
    def log_error(self, error_msg: str, exception: Optional[Exception] = None):
        """Ghi lỗi."""
        self.logger.error(f"❌ ERROR: {error_msg}")
        if exception:
            self.logger.exception(exception)
    
    def get_log_path(self) -> str:
        """Trả về đường dẫn file log."""
        return str(self.log_path)


# Singleton instance cho phiên hiện tại
_current_logger: Optional[DebateLogger] = None


def get_debate_logger(ticker: str = None) -> DebateLogger:
    """Lấy hoặc tạo logger cho ticker."""
    global _current_logger
    if ticker and (not _current_logger or _current_logger.ticker != ticker):
        _current_logger = DebateLogger(ticker)
    return _current_logger

