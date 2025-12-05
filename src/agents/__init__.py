"""
Agents module - AutoGen 0.4+ Implementation.

Cung cấp các AutoGen AssistantAgent cho hệ thống AlphaAgents:
- Sentiment Agent: Phân tích sentiment từ tin tức
- Valuation Agent: Phân tích định giá và risk metrics
- Fundamental Agent: Phân tích cơ bản từ BCTC/BCTN
- Debate Orchestrator: Điều phối tranh luận và tổng hợp kết quả

Author: AlphaAgents R&D Team
"""

from .roles import (
    create_sentiment_agent,
    create_valuation_agent,
    create_fundamental_agent,
    create_debate_orchestrator,
    SENTIMENT_SYSTEM_MESSAGE,
    VALUATION_SYSTEM_MESSAGE,
    FUNDAMENTAL_SYSTEM_MESSAGE,
    ORCHESTRATOR_SYSTEM_MESSAGE,
)

from .debate import (
    AgentDebate,
    create_debate_system,
    run_team_debate,
)

from .agent_tools import (
    get_sentiment_data,
    get_valuation_analysis,
    get_financial_reports,
    query_rag_reports,
    analyze_fundamental,
    SENTIMENT_AGENT_TOOLS,
    VALUATION_AGENT_TOOLS,
    FUNDAMENTAL_AGENT_TOOLS,
    ALL_TOOLS,
)

__all__ = [
    # Agent factories
    "create_sentiment_agent",
    "create_valuation_agent",
    "create_fundamental_agent",
    "create_debate_orchestrator",
    # Debate system
    "AgentDebate",
    "create_debate_system",
    "run_team_debate",
    # System messages
    "SENTIMENT_SYSTEM_MESSAGE",
    "VALUATION_SYSTEM_MESSAGE",
    "FUNDAMENTAL_SYSTEM_MESSAGE",
    "ORCHESTRATOR_SYSTEM_MESSAGE",
    # Tool functions
    "get_sentiment_data",
    "get_valuation_analysis",
    "get_financial_reports",
    "query_rag_reports",
    "analyze_fundamental",
    # Tool collections
    "SENTIMENT_AGENT_TOOLS",
    "VALUATION_AGENT_TOOLS",
    "FUNDAMENTAL_AGENT_TOOLS",
    "ALL_TOOLS",
]

