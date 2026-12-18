"""Run a loopback-only mock laboratory in the foreground. Ctrl+C stops owned children."""
import argparse
import json
import os
import re
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request

from dev_tools import ROOT, VENV_PYTHON, port_free, require_tools

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTP = build_opener(ProxyHandler({}), NoRedirect())


def fetch(url, timeout=2, headers=None):
    with HTTP.open(Request(url, headers=headers or {}), timeout=timeout) as response:
        return response.read(1_000_000)


def wait_ready(children, backend, frontend, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(child.poll() is not None for child in children):
            raise RuntimeError("A service exited during startup. Check its output above.")
        try:
            direct = json.loads(fetch(f"http://127.0.0.1:{backend}/health"))
            proxied = json.loads(fetch(f"http://127.0.0.1:{frontend}/health"))
            page = fetch(f"http://127.0.0.1:{frontend}/")
            session = json.loads(fetch(
                f"http://127.0.0.1:{frontend}/api/v1/session",
                headers={"X-Colony-Operator-Token": os.environ["COLONY_OPERATOR_TOKEN"]},
            ))
            if (direct.get("status") == "ok" and direct.get("mode") == "mock"
                    and direct.get("provider") == "mock" and proxied == direct
                    and b"COLONY ZERO" in page and session.get("status") == "authorized"):
                return
        except (OSError, URLError, ValueError):
            pass
        time.sleep(0.3)
    raise RuntimeError("Health or frontend proxy did not become ready. Check service output.")


def verify_websocket(frontend, token):
    """Check authenticated proxy reconnection without creating a mission."""
    from websockets.sync.client import connect

    for _ in range(2):
        with connect(
            f"ws://127.0.0.1:{frontend}/ws/v1/colony",
            origin=f"http://127.0.0.1:{frontend}",
            subprotocols=["colony.v1", "colony.auth." + token],
            proxy=None, open_timeout=5, close_timeout=3,
        ) as socket:
            if socket.subprotocol != "colony.v1" or json.loads(socket.recv(timeout=5)).get("type") != "resync":
                raise RuntimeError("Authenticated WebSocket resynchronization failed.")


def stop_children(children):
    for child in reversed(children):
        if child.poll() is None:
            try:
                if os.name == "nt":
                    # Each child has its own process group. Uvicorn handles SIGBREAK.
                    child.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    child.terminate()
            except (OSError, ProcessLookupError):
                if child.poll() is None:
                    child.terminate()
    for child in reversed(children):
        try:
            child.wait(timeout=8)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-port", type=int, default=8000)
    parser.add_argument("--frontend-port", type=int, default=5173)
    parser.add_argument("--database", type=Path,
                        help="Explicit SQLite path. Startup may migrate or write this database.")
    parser.add_argument("--allow-existing-database", action="store_true",
                        help="Explicitly authorize writes to the supplied existing database.")
    parser.add_argument("--smoke-test", action="store_true",
                        help="Stop after direct and proxied health checks succeed.")
    args = parser.parse_args()
    require_tools()
    if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", os.environ.get("COLONY_OPERATOR_TOKEN", "")):
        raise RuntimeError("Set COLONY_OPERATOR_TOKEN to a random URL-safe token of at least 43 characters. See docs/INSTALLATION.md.")
    if args.allow_existing_database and not args.database:
        raise RuntimeError("--allow-existing-database requires an explicit --database path.")
    if args.database and args.database.exists() and not args.allow_existing_database:
        raise RuntimeError("Existing database refused. Select a fresh path or explicitly authorize the target.")
    ports = (args.backend_port, args.frontend_port)
    if any(not 1 <= port <= 65535 for port in ports) or ports[0] == ports[1]:
        raise RuntimeError("Choose two distinct ports between 1 and 65535.")
    for port in ports:
        if not port_free(port):
            raise RuntimeError(f"127.0.0.1:{port} is occupied. Stop your service or select another port.")
    vite = ROOT / "frontend/node_modules/vite/bin/vite.js"
    if not VENV_PYTHON.exists() or not vite.exists():
        raise RuntimeError("Dependencies missing. Run scripts/setup.ps1 or sh scripts/setup.sh first.")
    database = args.database.resolve() if args.database else (
        Path(tempfile.mkdtemp(prefix="colony-dev-")) / "colony.sqlite3"
    )
    print(f"SQLite: {database} (retained after shutdown)", flush=True)
    env = os.environ.copy()
    for name in ("GROQ_API_KEY", "GEMINI_API_KEY"):
        env.pop(name, None)
    env.update({
        "COLONY_MODE": "mock", "COLONY_HOST": "127.0.0.1",
        "COLONY_PORT": str(ports[0]), "COLONY_FRONTEND_PORT": str(ports[1]),
        "COLONY_DATABASE_PATH": str(database), "COLONY_LLM_LOCAL_ONLY": "true",
        "COLONY_ALLOW_EXISTING_DATABASE": str(args.allow_existing_database).lower(),
        "COLONY_GROQ_CLOUD_CONSENT": "false", "COLONY_GEMINI_CLOUD_CONSENT": "false",
        "COLONY_CLOUD_PRIVATE_MEMORY_CONSENT": "false",
        "COLONY_CLOUD_COLLECTIVE_MEMORY_CONSENT": "false",
    })
    children = []
    def interrupt(_signum, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    try:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        children.append(subprocess.Popen([
            str(VENV_PYTHON), "-m", "uvicorn", "colony_zero.main:app",
            "--app-dir", "backend", "--host", "127.0.0.1", "--port", str(ports[0]),
        ], cwd=ROOT, env=env, creationflags=flags))
        children.append(subprocess.Popen([
            "node", str(vite), "--host", "127.0.0.1", "--port", str(ports[1]), "--strictPort",
        ], cwd=ROOT / "frontend", env=env, creationflags=flags))
        wait_ready(children, *ports)
        print(f"Ready: http://127.0.0.1:{ports[1]}/ | API http://127.0.0.1:{ports[0]}/health", flush=True)
        if args.smoke_test:
            if b"createRoot" not in fetch(f"http://127.0.0.1:{ports[1]}/src/main.tsx"):
                raise RuntimeError("Frontend entry module did not compile.")
            verify_websocket(ports[1], os.environ["COLONY_OPERATOR_TOKEN"])
            print("Smoke test passed. Stopping launcher-owned services.", flush=True)
            return
        print("Mock mode. Press Ctrl+C to stop both services.", flush=True)
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        raise RuntimeError("A service exited unexpectedly.")
    except KeyboardInterrupt:
        print("\nStopping launcher-owned services.", flush=True)
    finally:
        stop_children(children)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Launch failed: {exc}", file=sys.stderr)
        sys.exit(1)
