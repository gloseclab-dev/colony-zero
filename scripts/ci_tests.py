"""Run backend tests with an isolated database and cloud credentials removed."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory(prefix="colony-ci-tests-") as directory:
        env = {key: value for key, value in os.environ.items() if not key.startswith("COLONY_")}
        for name in ("GROQ_API_KEY", "GEMINI_API_KEY", "COLONY_MEMORY_REVIEW_TOKEN"):
            env.pop(name, None)
        env.update({
            "COLONY_MODE": "mock", "COLONY_HOST": "127.0.0.1",
            "COLONY_DATABASE_PATH": str(Path(directory) / "tests.sqlite3"),
            "COLONY_AGENTS_CONFIG_PATH": str(ROOT / "config/agents.json"),
            "COLONY_POLICY_CONFIG_PATH": str(ROOT / "config/policy.json"),
            "COLONY_SYNTHETIC_DATASET_PATH": str(ROOT / "config/datasets/synthetic_events.json"),
            "COLONY_LLM_LOCAL_ONLY": "true", "COLONY_GROQ_CLOUD_CONSENT": "false",
            "COLONY_GEMINI_CLOUD_CONSENT": "false",
            "COLONY_CLOUD_PRIVATE_MEMORY_CONSENT": "false",
            "COLONY_CLOUD_COLLECTIVE_MEMORY_CONSENT": "false",
        })
        return subprocess.call([sys.executable, "-m", "pytest", *sys.argv[1:]], cwd=ROOT, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
