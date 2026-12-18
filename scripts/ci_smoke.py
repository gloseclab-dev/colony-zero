"""Smoke-test the launcher on fresh loopback ports and a temporary database."""
from pathlib import Path
import os
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def main():
    # Keep both sockets reserved until distinct ports have been selected.
    with socket.socket() as first, socket.socket() as second:
        first.bind(("127.0.0.1", 0))
        second.bind(("127.0.0.1", 0))
        backend, frontend = first.getsockname()[1], second.getsockname()[1]
    with TemporaryDirectory(prefix="colony-ci-smoke-") as directory, TemporaryDirectory(
        prefix=".colony-ci-", dir=ROOT / "frontend" / "node_modules"
    ) as vite_cache:
        # Vite's command lock lives in its cache directory. Keep this run
        # independent of an already-running developer server.
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("COLONY_") and key not in ("GROQ_API_KEY", "GEMINI_API_KEY")}
        env["COLONY_VITE_CACHE_DIR"] = vite_cache
        env["COLONY_OPERATOR_TOKEN"] = secrets.token_urlsafe(32)
        env["COLONY_AGENTS_CONFIG_PATH"] = str(ROOT / "config/agents.json")
        env["COLONY_POLICY_CONFIG_PATH"] = str(ROOT / "config/policy.json")
        env["COLONY_SYNTHETIC_DATASET_PATH"] = str(ROOT / "config/datasets/synthetic_events.json")
        return subprocess.call([
            sys.executable, str(ROOT / "scripts/launch.py"), "--smoke-test",
            "--backend-port", str(backend), "--frontend-port", str(frontend),
            "--database", str(Path(directory) / "smoke.sqlite3"),
        ], cwd=ROOT, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
