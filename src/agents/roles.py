"""
Định nghĩa roles cho các agent - AutoGen 0.4+ Implementation.

Sử dụng AutoGen AssistantAgent với FunctionTool để thực hiện
multi-agent debate theo kiến trúc AlphaAgents paper.

Module này IMPORT prompts từ prompts.py (Single Source of Truth)
và chỉ định nghĩa các factory functions để tạo agents.

Author: AlphaAgents R&D Team
"""

from __future__ import annotations

from autogen_agentchat.agents import AssistantAgent
from autogen_core.models import ChatCompletionClient

from .agent_tools import (
    SENTIMENT_AGENT_TOOLS,
    VALUATION_AGENT_TOOLS,
    FUNDAMENTAL_AGENT_TOOLS,
)
from .prompts import (
    SENTIMENT_SYSTEM_MESSAGE,
    VALUATION_SYSTEM_MESSAGE,
    FUNDAMENTAL_SYSTEM_MESSAGE,
    ORCHESTRATOR_SYSTEM_MESSAGE,
)


# ============================================================================ #
# SENTIMENT AGENT FACTORY
# ============================================================================ #

def create_sentiment_agent(model_client: ChatCompletionClient) -> AssistantAgent:
    """
    Tạo Sentiment Agent với AutoGen AssistantAgent.

    Args:
        model_client: ChatCompletionClient đã được khởi tạo

    Returns:
        AssistantAgent với tools cho sentiment analysis
    """
    return AssistantAgent(
        name="sentiment_agent",
        description="Agent phân tích sentiment từ tin tức",
        model_client=model_client,
        tools=SENTIMENT_AGENT_TOOLS,
        system_message=SENTIMENT_SYSTEM_MESSAGE,
        reflect_on_tool_use=True,
    )


# ============================================================================ #
# VALUATION AGENT FACTORY
# ============================================================================ #

def create_valuation_agent(model_client: ChatCompletionClient) -> AssistantAgent:
    """
    Tạo Valuation Agent với AutoGen AssistantAgent.

    Args:
        model_client: ChatCompletionClient đã được khởi tạo

    Returns:
        AssistantAgent với tools cho valuation analysis
    """
    return AssistantAgent(
        name="valuation_agent",
        description="Agent phân tích xu hướng giá và khối lượng để đánh giá kỳ vọng thị trường",
        model_client=model_client,
        tools=VALUATION_AGENT_TOOLS,
        system_message=VALUATION_SYSTEM_MESSAGE,
        reflect_on_tool_use=True,
    )


# ============================================================================ #
# FUNDAMENTAL AGENT FACTORY
# ============================================================================ #

def create_fundamental_agent(model_client: ChatCompletionClient) -> AssistantAgent:
    """
    Tạo Fundamental Agent với AutoGen AssistantAgent.

    Args:
        model_client: ChatCompletionClient đã được khởi tạo

    Returns:
        AssistantAgent với tools cho fundamental analysis
    """
    return AssistantAgent(
        name="fundamental_agent",
        description="Agent phân tích cơ bản và báo cáo tài chính",
        model_client=model_client,
        tools=FUNDAMENTAL_AGENT_TOOLS,
        system_message=FUNDAMENTAL_SYSTEM_MESSAGE,
        reflect_on_tool_use=True,
    )


# ============================================================================ #
# DEBATE ORCHESTRATOR FACTORY
# ============================================================================ #

def create_debate_orchestrator(model_client: ChatCompletionClient) -> AssistantAgent:
    """
    Tạo Debate Orchestrator với AutoGen AssistantAgent.

    Args:
        model_client: ChatCompletionClient đã được khởi tạo

    Returns:
        AssistantAgent cho orchestration
    """
    return AssistantAgent(
        name="debate_orchestrator",
        description="Agent điều phối tranh luận và tổng hợp kết quả",
        model_client=model_client,
        tools=[],  # Orchestrator không cần tools
        system_message=ORCHESTRATOR_SYSTEM_MESSAGE,
    )


# ============================================================================ #
# EXPORTS
# ============================================================================ #

__all__ = [
    # Factory functions to create agents
    "create_sentiment_agent",
    "create_valuation_agent",
    "create_fundamental_agent",
    "create_debate_orchestrator",
    # Re-export prompts for convenience (from prompts.py)
    "SENTIMENT_SYSTEM_MESSAGE",
    "VALUATION_SYSTEM_MESSAGE",
    "FUNDAMENTAL_SYSTEM_MESSAGE",
    "ORCHESTRATOR_SYSTEM_MESSAGE",
]
