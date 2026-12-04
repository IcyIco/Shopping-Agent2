"""Live smoke for tool use, expert collaboration, RAG and ordinal/context follow-up."""
import asyncio
import json
from scripts.evaluate import evaluate


async def run():
    result = await evaluate("live", ["mixed", "follow-up"], max_calls=30)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["evaluated"] and (result["passed"] != result["count"]):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(run())
