"""Shared, dependency-free checks for local development tools."""
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
NPM = "npm.cmd" if os.name == "nt" else "npm"


def supported_python():
    return sys.version_info[:2] == (3, 13)


def supported_node(version):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    if not match:
        return False
    major, minor, patch = map(int, match.groups())
    return (major == 20 and (minor, patch) >= (19, 0)) or (major, minor, patch) >= (22, 12, 0)


def command_output(args):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=10).strip()


def node_version():
    return command_output(["node", "--version"])


def port_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def run(args, cwd=ROOT):
    print(">>", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), cwd=cwd, check=True)


def require_tools():
    if not supported_python():
        raise RuntimeError("Use Python 3.13 to run setup.")
    if not shutil.which("node") or not shutil.which(NPM):
        raise RuntimeError("Install a supported Node.js with npm, then retry.")
    version = node_version()
    if not supported_node(version):
        raise RuntimeError(f"Unsupported Node.js {version}. Use 20.19+ within 20.x or 22.12+.")
    print(f"Python {sys.version.split()[0]} | Node {version}", flush=True)
