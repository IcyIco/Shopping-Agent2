"""Application events contain bounded labels, never raw HTTP payloads or model text."""
from contextvars import ContextVar
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging

trace_id = ContextVar("shopping_trace", default=None)
logger = logging.getLogger("shopping.events")
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())
logger.setLevel(logging.INFO)


def event(event_type, **fields):
    row = {"event": event_type, "time": datetime.now(timezone.utc).isoformat(), "trace_id": trace_id.get(), **fields}
    logger.info(json.dumps(row, ensure_ascii=False, separators=(",", ":")))


def estimate(usage, prices):
    """USD estimate from configured input hit/miss and output rates per million."""
    prompt, output = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if prompt is None or output is None:
        return None
    hit = usage.get("prompt_cache_hit_tokens", 0)
    if not 0 <= hit <= prompt:
        return None
    hit_rate, miss_rate, output_rate = prices
    return format((hit * hit_rate + (prompt-hit) * miss_rate + output * output_rate)
                  / Decimal(1_000_000), "f")
