"""Run the deterministic synthetic five-agent collaboration from a terminal."""

import asyncio
import json

from colony_zero.runtime import Runtime
from colony_zero.settings import get_settings
from colony_zero.storage import reserve_database


async def run() -> None:
    settings = get_settings().model_copy(update={
        "mode": "mock", "llm_local_only": True, "groq_cloud_consent": False,
        "gemini_cloud_consent": False, "cloud_private_memory_consent": False,
        "cloud_collective_memory_consent": False,
    })
    reserve_database(settings.database_path, allow_existing=settings.allow_existing_database)
    runtime = Runtime(settings)
    await runtime.start()
    try:
        task = await runtime.submit_task(title="Five-agent synthetic defensive review")
        for _ in range(150):
            current = runtime.get_task(task["id"])
            if current and current["status"] in {"COMPLETED", "FAILED", "CANCELLED"}:
                break
            await asyncio.sleep(0.1)
        else:
            raise TimeoutError("Demo did not complete within 15 seconds")
        history = runtime.events.history(limit=100)
        print(json.dumps({
            "task": {
                "id": current["id"], "status": current["status"],
                "dataset_id": current["input"]["dataset_id"], "result": current["result"],
            },
            "collaboration_history": [
                {"sequence": event["sequence"], "event": event["type"],
                 "agent": event.get("agent_id"),
                 "message_type": event["payload"].get("type") if event["type"] == "message.created" else None}
                for event in history if event.get("task_id") == task["id"]
            ],
        }, indent=2, ensure_ascii=False))
        if current["status"] != "COMPLETED":
            raise RuntimeError(f"Demo ended with status {current['status']}")
    finally:
        await runtime.stop()


if __name__ == "__main__":
    asyncio.run(run())
