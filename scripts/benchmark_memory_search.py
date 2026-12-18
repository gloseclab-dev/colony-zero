"""Bounded synthetic-only FTS5 benchmark on an isolated temporary database."""

import json
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

from colony_zero.agents import load_agent_definitions
from colony_zero.memory import AgentMemoryRepository, MemorySearchRequest
from colony_zero.permissions import Policy
from colony_zero.settings import ROOT_DIR
from colony_zero.storage import connect, migrate, seed_agents


def run(record_count: int = 500, iterations: int = 40) -> dict:
    if not 1 <= record_count <= 5000 or not 5 <= iterations <= 200:
        raise ValueError("benchmark limits are 1..5000 records and 5..200 iterations")
    with tempfile.TemporaryDirectory(prefix="colony-zero-memory-bench-") as directory:
        database = Path(directory) / "synthetic-memory.sqlite3"
        migrate(database)
        seed_agents(database, load_agent_definitions(ROOT_DIR / "config" / "agents.json"))
        now = "2026-01-01T00:00:00+00:00"
        rows = []
        for index in range(record_count):
            text = (f"fictional synthetic fixture {index} authentication anomaly "
                    f"gateway event category {index % 17}")
            content = json.dumps({"summary": text, "dataset": "synthetic.benchmark.v1"}, separators=(",", ":"))
            rows.append((f"bench-{index:05d}", "mnemos", "episodic", content, None,
                         "synthetic.benchmark.v1", None, None, "synthetic categorical confidence",
                         "[]", "validated", f"bench-dedupe-{index:05d}", now, now, None))
        with connect(database) as connection:
            connection.executemany(
                """INSERT INTO agent_memories
                   (id,owner_agent_id,kind,content_json,source_mission_id,source_ref,
                    confidence_label,confidence_value,confidence_basis,uncertainty_json,
                    review_status,dedupe_key,created_at,updated_at,expires_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows,
            )
        policy = Policy(ROOT_DIR / "config" / "policy.json")
        repository = AgentMemoryRepository(database, policy)
        request = MemorySearchRequest(query="authentication anomaly gateway", max_results=20)
        repository.search_for_agent("mnemos", request)  # warm query path after a cold indexed lookup
        samples = []
        result_count = 0
        for _ in range(iterations):
            started = perf_counter()
            result_count = len(repository.search_for_agent("mnemos", request))
            samples.append((perf_counter() - started) * 1000)
        ordered = sorted(samples)
        return {
            "status": "PASS",
            "dataset": "fictional synthetic fixtures only",
            "indexed_records": record_count,
            "iterations": iterations,
            "query_terms": 3,
            "result_limit": request.max_results,
            "result_count": result_count,
            "p50_ms": round(statistics.median(ordered), 3),
            "p95_ms": round(ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))], 3),
            "database_is_temporary": True,
        }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
