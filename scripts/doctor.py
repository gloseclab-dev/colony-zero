"""Read-only local environment diagnostics. No system settings are changed."""
import importlib.util
import json
import shutil
import sqlite3
import subprocess
import sys
from urllib.error import URLError
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler

from dev_tools import ROOT, node_version, port_free, supported_node, supported_python


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    problems = 0
    def check(ok, label, detail):
        nonlocal problems
        print(f"{'OK' if ok else 'WARN'} {label}: {detail}")
        if not ok:
            problems += 1

    check(supported_python(), "Python", sys.version.split()[0] + " (requires 3.13)")
    try:
        version = node_version()
        check(supported_node(version), "Node", version)
    except (OSError, subprocess.SubprocessError):
        check(False, "Node", "not available")
    check(bool(shutil.which("npm.cmd" if sys.platform == "win32" else "npm")), "npm", "required for setup")
    for module in ("fastapi", "uvicorn", "pydantic_settings", "httpx", "google.genai", "pytest"):
        try:
            available = importlib.util.find_spec(module) is not None
        except (ImportError, ModuleNotFoundError):
            available = False
        check(available, module, "installed" if available else "run setup and use the .venv Python")
    check((ROOT / "frontend/node_modules/vite/bin/vite.js").exists(),
          "Frontend dependencies", "run setup if missing")
    try:
        db = sqlite3.connect(":memory:")
        try:
            db.execute("CREATE VIRTUAL TABLE probe USING fts5(content)")
            fts = True
        finally:
            db.close()
        check(fts, "SQLite FTS5", sqlite3.sqlite_version)
    except sqlite3.Error:
        check(False, "SQLite FTS5", "use an FTS5-enabled Python SQLite build")
    try:
        sys.path.insert(0, str(ROOT / "backend"))
        from colony_zero.settings import Settings
        settings = Settings()
        check(True, "Configuration", f"valid; mode={settings.mode}")
        ports = (settings.port, settings.frontend_port)
    except Exception:
        check(False, "Configuration", "invalid or dependencies missing; inspect .env and environment")
        ports = (8000, 5173)
    for port in ports:
        print(f"INFO 127.0.0.1:{port}: {'free' if port_free(port) else 'occupied'}")
    try:
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(f"http://127.0.0.1:{ports[0]}/health", timeout=2) as response:
            health = json.loads(response.read(4096))
        print("INFO Backend health:", "ok" if health.get("status") == "ok" else "unexpected status")
    except (OSError, URLError, ValueError):
        print("INFO Backend health: not reachable or not JSON (normal before startup)")
    print("INFO WebGL: use a WebGL2-capable browser; check browser GPU diagnostics if LAB fails.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
