"""
LLM package initialization.

Cung cấp model client cho AutoGen agents.
"""

from .model_client import (
    create_model_client,
    get_model_client,
    reset_model_client,
)

# Backward compatibility - import client cũ nếu cần
try:
    from .client import llm_client
except ImportError:
    llm_client = None

__all__ = [
    "create_model_client",
    "get_model_client",
    "reset_model_client",
    "llm_client",
]
