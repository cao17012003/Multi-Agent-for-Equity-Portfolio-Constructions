from __future__ import annotations
import datetime as dt
LABEL_SIGN = {"pos": 1.0, "neu": 0.0, "neg": -1.0}

def time_decay_score(published_at: str, label: str, magnitude: float, now: dt.datetime | None=None, half_life_days: float=7.0) -> float:
    now = now or dt.datetime.utcnow()
    try:
        t = dt.datetime.fromisoformat(published_at.replace("Z","+00:00"))
    except Exception:
        return 0.0
    dt_days = max(0.0, (now - t).total_seconds() / 86400.0)
    decay = 0.5 ** (dt_days / half_life_days)
    return LABEL_SIGN.get(label, 0.0) * float(magnitude) * decay
