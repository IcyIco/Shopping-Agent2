"""Summarize structured application events from a log file or stdin."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import json
import sys


def summarize(lines):
    counts, tokens, cache = Counter(), Counter(), Counter()
    timings = defaultdict(list)
    cost = Decimal(0)
    for line in lines:
        try:
            row = json.loads(line[line.index("{"):])
            name = row["event"]
        except (ValueError, TypeError, KeyError):
            continue
        counts[name] += 1
        if name == "http":
            timings["http " + row["route"]].append(row["duration_ms"])
            counts["status_" + str(row["status"])] += 1
        elif name == "cache":
            cache[row["family"] + "." + row["status"]] += 1
        elif name == "agent":
            if row.get("model"):
                counts["model_attempts"] += 1
                timings["model " + row["model"]].append(row["ms"])
                tokens.update(row["usage"])
                if row.get("estimated_usd") is None:
                    counts["unpriced_attempts"] += 1
                else:
                    cost += Decimal(row["estimated_usd"])
            elif row["stage"] == "tool":
                timings["tool " + row["name"]].append(row["ms"])
            elif row["stage"] == "complete" and row.get("degraded"):
                counts["degraded_answers"] += 1
    return {"counts": dict(counts), "tokens": dict(tokens), "known_estimated_usd": str(cost), "cache": dict(cache),
            "latency_ms": {k: {"n": len(v), "mean": round(sum(v)/len(v), 2), "max": max(v)} for k,v in timings.items()}}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", nargs="?", type=argparse.FileType("r", encoding="utf-8"), default=sys.stdin)
    print(json.dumps(summarize(p.parse_args().file), ensure_ascii=False, indent=2))
