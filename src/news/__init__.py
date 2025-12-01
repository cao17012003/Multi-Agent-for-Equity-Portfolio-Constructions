"""News module - News collection and sentiment analysis."""

from .collector import run_once
from .event_detector import detect_events
from .decay import time_decay_score

__all__ = ["run_once", "detect_events", "time_decay_score"]

