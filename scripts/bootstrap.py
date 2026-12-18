"""Install project dependencies into the local environment."""
import argparse
import hashlib
import os
import sqlite3
import subprocess
import sys

from dev_tools import ROOT, VENV_PYTHON, NPM, require_tools, run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-frontend", action="store_true",
                        help="Replace frontend/node_modules using npm ci")
    args = parser.parse_args()
    require_tools()
    print(f"SQLite {sqlite3.sqlite_version}")
    try:
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE VIRTUAL TABLE probe USING fts5(content)")
        print("FTS5 available")
    except sqlite3.OperationalError:
        print("WARNING: FTS5 unavailable. Memory search requires an FTS5-enabled Python build.")
    if not VENV_PYTHON.exists():
        run([sys.executable, "-m", "venv", ROOT / ".venv"])
    else:
        version = subprocess.check_output(
            [str(VENV_PYTHON), "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
            text=True,
        ).strip()
        if version != "3.13":
            raise RuntimeError("Existing .venv is not Python 3.13. Move it aside and rerun setup.")
    # The checked-in lock was generated on Windows. Install exactly its entries
    # without resolving platform-only optional uvicorn extras such as uvloop.
    run([VENV_PYTHON, "-m", "pip", "install", "--require-hashes", "--no-deps", "-r", "requirements.lock"])
    run([VENV_PYTHON, "-m", "pip", "install", "--no-deps", "--no-build-isolation", "-e", "."])
    run([VENV_PYTHON, "-m", "pip", "check"])
    frontend = ROOT / "frontend"
    lock_hash = hashlib.sha256((frontend / "package-lock.json").read_bytes()).hexdigest()
    stamp = frontend / "node_modules" / ".colony-lock-sha256"
    if stamp.exists() and stamp.read_text().strip() == lock_hash and not args.refresh_frontend:
        run([NPM, "ls", "--depth=0"], cwd=frontend)
        print("Frontend dependencies match the recorded lockfile.")
    elif (frontend / "node_modules").exists() and not args.refresh_frontend:
        raise RuntimeError("Existing frontend/node_modules has no matching setup stamp. "
                           "Preserve it or rerun with --refresh-frontend to replace it via npm ci.")
    else:
        print("Installing frontend dependencies with npm ci (replaces frontend/node_modules).")
        run([NPM, "ci"], cwd=frontend)
        stamp.write_text(lock_hash + "\n")
    env = ROOT / ".env"
    try:
        with env.open("xb") as dest:
            dest.write((ROOT / ".env.example").read_bytes())
        print("Created .env from the safe template.")
    except FileExistsError:
        print("Existing .env preserved.")
    print("Setup complete. Run the local launcher from the repository root.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Setup failed: {exc}", file=sys.stderr)
        sys.exit(1)
