"""
AutoGen Model Client Wrapper.

Cung cấp ChatCompletionClient tương thích với AutoGen 0.4+.
Hỗ trợ: Groq (miễn phí), OpenAI, Gemini.

Author: AlphaAgents R&D Team
"""

from __future__ import annotations

import os
import logging
from typing import Optional

from autogen_ext.models.openai import OpenAIChatCompletionClient
from autogen_core.models import ChatCompletionClient

from src.settings import OPENAI_API_KEY, GEMINI_API_KEY, LLM_PROVIDER

logger = logging.getLogger(__name__)

# Groq API key từ env
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")


def create_model_client(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    **kwargs
) -> ChatCompletionClient:
    """
    Tạo ChatCompletionClient cho AutoGen.

    Args:
        provider: "groq", "openai" hoặc "gemini". Mặc định từ LLM_PROVIDER env.
        model: Tên model. Mặc định tùy provider.
        api_key: API key. Mặc định từ env.
        **kwargs: Các tham số bổ sung cho OpenAIChatCompletionClient.

    Returns:
        ChatCompletionClient: Model client tương thích AutoGen.

    Example:
        >>> client = create_model_client()
        >>> # Dùng với AssistantAgent
        >>> agent = AssistantAgent(name="test", model_client=client)
    """
    provider = provider or LLM_PROVIDER or "groq"

    if provider == "groq":
        # Groq - MIỄN PHÍ và cực nhanh
        # Dùng OpenAI-compatible API
        model = model or os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
        api_key = api_key or GROQ_API_KEY

        if not api_key:
            raise ValueError("GROQ_API_KEY không được set")

        logger.info(f"🤖 Khởi tạo Groq model client: {model}")

        return OpenAIChatCompletionClient(
            model=model,
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
            **kwargs
        )

    elif provider == "gemini":
        # Gemini thông qua OpenAI-compatible API
        model = model or os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
        api_key = api_key or GEMINI_API_KEY

        if not api_key:
            raise ValueError("GEMINI_API_KEY không được set")

        logger.info(f"🤖 Khởi tạo Gemini model client: {model}")

        return OpenAIChatCompletionClient(
            model=model,
            api_key=api_key,
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            **kwargs
        )

    else:  # OpenAI
        model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        api_key = api_key or OPENAI_API_KEY

        if not api_key:
            raise ValueError("OPENAI_API_KEY không được set")

        logger.info(f"🤖 Khởi tạo OpenAI model client: {model}")

        return OpenAIChatCompletionClient(
            model=model,
            api_key=api_key,
            **kwargs
        )


# Global model client instance (lazy initialization)
_model_client: Optional[ChatCompletionClient] = None


def get_model_client() -> ChatCompletionClient:
    """
    Lấy model client singleton.
    
    Returns:
        ChatCompletionClient: Model client đã được khởi tạo.
    """
    global _model_client
    
    if _model_client is None:
        _model_client = create_model_client()
    
    return _model_client


def reset_model_client():
    """Reset model client (dùng cho testing)."""
    global _model_client
    _model_client = None


__all__ = [
    "create_model_client",
    "get_model_client", 
    "reset_model_client",
]

