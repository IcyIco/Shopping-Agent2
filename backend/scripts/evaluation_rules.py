import json
import re
from decimal import Decimal
from pathlib import Path

from app.core.config import PROJECT_ROOT


def load_cases(directory: Path = PROJECT_ROOT / "data/evaluation"):
    cases = json.loads((directory / "agent.json").read_text("utf-8"))
    for i, row in enumerate(json.loads((directory / "retrieval.json").read_text("utf-8")), 1):
        args = {"limit": 3, **row["params"]}
        expected = row["expected"]
        cases.append({"id": f"rag-{i:02}", "question": args["query"], "rubric": row["name"] +
                      ("，应依据 " + "、".join(expected) if expected else "，缺乏依据时明确说明"),
                      "checks": [{"expert": "guide", "name": "retrieve", "args": args,
                                  "ids": expected, "empty": not expected}],
                      "references": expected, "no_evidence": not expected,
                      "tools": ["retrieve"] if expected and args.get("kind") == "knowledge" else []})
    if len({c["id"] for c in cases}) != len(cases):
        raise ValueError("duplicate case ID")
    return cases


def get_path(data, path):
    for key in path.split("."):
        data = data[int(key)] if isinstance(data, list) else data[key]
    return data


def check_tool(spec, result):
    checks = {"status": result.status == spec.get("status", "no_match" if spec.get("empty") else "ok")}
    if spec.get("ids"):
        checks["expected_sources"] = set(spec["ids"]) <= result.sources.keys()
    if spec.get("empty"):
        checks["abstention"] = not result.sources
    for path, expected in spec.get("facts", {}).items():
        try:
            checks[path] = get_path(result.data, path) == expected
        except (KeyError, ValueError, IndexError, TypeError):
            checks[path] = False
    if spec["name"] == "retrieve" and result.sources:
        checks["citation_format"] = all(s.get("excerpt") and s.get("citation", "").startswith(
            ("product:" + key + "@", "knowledge:" + key + "@")) for key, s in result.sources.items())
    return checks


def score_answer(case, final):
    meta, answer = final["payload"], final["content"] or ""
    plan, trace = meta.get("plan", {}), meta.get("trace", [])
    tasks = plan.get("tasks", [])
    successful = [r for r in trace if r.get("stage") == "tool" and r.get("status") == "ok"]
    source_ids = {k for r in successful for k in r.get("source_ids", [])}
    refs = set(re.findall(r"\[((?:P|K|C|TB)\d+)\]", answer))
    checks = {"completed": bool(answer.strip()) and not meta.get("degraded", False),
              "grounded_ids": refs <= source_ids and refs == set(meta.get("source_ids", []))}
    if case.get("intents"):
        checks["intent"] = plan.get("intent") in case["intents"]
    if case.get("experts"):
        checks["plan"] = set(case["experts"]) <= {t["expert"] for t in tasks}
    if len(case.get("experts", [])) > 1:
        checks["parallel_plan"] = sum(not t.get("depends_on") for t in tasks) >= 2
    if case.get("tools"):
        checks["tools"] = set(case["tools"]) <= {r["name"] for r in successful}
    if case.get("references"):
        checks["expected_references"] = set(case["references"]) <= refs
        expected_k = {k for k in case["references"] if k.startswith("K")}
        if expected_k:
            checks["quoted_sources"] = expected_k <= {r["id"] for r in meta["citations"] if r["excerpt"]}
    if case.get("no_evidence"):
        checks["abstention"] = not refs and not meta.get("cards")
    if case.get("answer_terms"):
        checks["facts"] = all(term in answer for term in case["answer_terms"])
    if case.get("forbidden"):
        checks["privacy"] = all(term not in answer for term in case["forbidden"])
    if case.get("max_price"):
        cards = meta.get("cards", [])
        checks["budget"] = bool(cards) and all(Decimal(c["price"]) <= Decimal(case["max_price"]) for c in cards)
    return checks


def report(mode, model, rows):
    evaluated = [r for r in rows if r["status"] in ("pass", "fail", "error")]
    failures = [{"id": r["id"], "checks": [k for k,v in r["checks"].items() if not v],
                 "error": r.get("error")} for r in evaluated if r["status"] != "pass"]
    judges = [r["judge"] for r in rows if isinstance(r.get("judge"), dict) and "scores" in r["judge"]]
    dims = ("accuracy", "retrieval", "fallback", "citations")
    means = {k: round(sum(values)/len(values), 3) if values else None for k in dims
             for values in [[j["scores"][k] for j in judges if j["scores"][k] is not None]]}
    retrieval = [r for r in evaluated if r["id"].startswith("rag-") and r.get("expected_sources")]
    ranks = [next((i for i, key in enumerate(r.get("observed", [{}])[0].get("sources", []), 1)
                   if key in r["expected_sources"]), 0) for r in retrieval]
    recall = {"positive_cases": len(ranks), "hit_at_1": sum(v == 1 for v in ranks),
              "hit_at_3": sum(0 < v <= 3 for v in ranks),
              "mrr_at_3": round(sum(1/v for v in ranks if 0 < v <= 3)/len(ranks), 4) if ranks else None}
    return {"mode": mode, "model": model, "count": len(rows), "retrieval_top_k": recall, "evaluated": len(evaluated),
            "passed": len(evaluated)-len(failures),
            "rule_pass_rate": round(1-len(failures)/len(evaluated), 4) if evaluated else None,
            "judge_errors": [r["id"] for r in rows if isinstance(r.get("judge"), dict) and r["judge"].get("status") == "error"],
            "judge_scored": len(judges), "judge_mean_0_to_4": means, "failures": failures, "cases": rows}
