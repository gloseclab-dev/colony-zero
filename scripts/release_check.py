"""Validate the explicit release inventory without printing secret values."""
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tomllib
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "release-manifest.json"
PATTERNS = [
    re.compile(rb"gsk_[A-Za-z0-9]{30,}"),
    re.compile(rb"AIza[0-9A-Za-z_-]{35}"),
    re.compile(rb"sk-(?:proj-)?[A-Za-z0-9_-]{32,}"),
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(rb"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(rb"github_pat_[A-Za-z0-9_]{40,}"),
    re.compile(rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(rb"\bxox[baprs]-[A-Za-z0-9-]{20,}"),
    re.compile(rb"\bnpm_[A-Za-z0-9]{36}\b"),
    re.compile(rb"\bhf_[A-Za-z0-9]{30,}\b"),
    re.compile(rb"-----BEGIN (?:DSA |ENCRYPTED )?PRIVATE KEY-----"),
]
BLOCKED = re.compile(
    r"(^|/)(?:\.env(?:\..*)?|node_modules|\.venv|dist|data|\.acceptance-work|"
    r"\.release-work|__pycache__)(?:/|$)|"
    r"(^|/)(?:\.npmrc|credentials[^/]*\.json|secrets[^/]*\.json)$|"
    r"\.(?:db|sqlite|sqlite3)(?:-.*)?$|\.(?:pem|key|token|log|har|pyc|tsbuildinfo)$",
    re.IGNORECASE,
)
LINK = re.compile(r"\]\(([^)]+)\)|\bsrc=[\"']([^\"']+)[\"']")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL)


def scan(data):
    return any(pattern.search(data) for pattern in PATTERNS)


def safe_path(name):
    p = PurePosixPath(name)
    return (bool(name) and not p.is_absolute() and "\\" not in name and ":" not in name
            and p.as_posix() == name
            and ".." not in p.parts and (name == ".env.example" or not BLOCKED.search(name)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="Also scan reachable Git blobs")
    parser.add_argument("--links", action="store_true", help="Check relative Markdown links")
    args = parser.parse_args()
    errors = []
    manifest = json.loads(MANIFEST.read_text(encoding="utf8"))
    files = manifest["files"]
    if len(files) != len(set(files)) or files != sorted(files):
        errors.append("Manifest paths must be unique and sorted")
    tracked = set(git("ls-files", "-z").decode("utf8").split("\0")) - {""}
    for name in sorted(tracked - set(files)):
        errors.append(f"Tracked file outside release manifest: {name}")
    for name in files:
        path = ROOT / name
        if not safe_path(name) or path.is_symlink() or not path.is_file():
            errors.append(f"Unsafe or missing manifest file: {name}")
            continue
        if not path.resolve().is_relative_to(ROOT):
            errors.append(f"Path escapes repository: {name}")
            continue
        data = path.read_bytes()
        if scan(data):
            errors.append(f"Potential credential in release file: {name}")
        if args.links and name.endswith(".md"):
            for match in LINK.finditer(data.decode("utf8")):
                target = match.group(1) or match.group(2)
                parts = urlsplit(target)
                if parts.scheme or parts.netloc or not parts.path:
                    continue
                resolved = (path.parent / unquote(parts.path)).resolve()
                if not resolved.is_relative_to(ROOT) or resolved.relative_to(ROOT).as_posix() not in files:
                    errors.append(f"Link outside manifest in: {name}")
    package = json.loads((ROOT / "frontend/package.json").read_text(encoding="utf8"))
    lock = json.loads((ROOT / "frontend/package-lock.json").read_text(encoding="utf8"))
    root_package = lock["packages"][""]
    if (package["version"] != lock["version"] or package["version"] != root_package["version"]
            or package["dependencies"] != root_package["dependencies"]):
        errors.append("Frontend manifest and lockfile metadata disagree")
    if any(not value.get("integrity") for key, value in lock["packages"].items() if key):
        errors.append("Frontend lockfile has entries without integrity hashes")
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))
    if pyproject["project"]["version"].replace("a0", "-alpha") != manifest["version"]:
        errors.append("Python version differs from release manifest")
    if package["version"] != manifest["version"]:
        errors.append("Frontend version differs from release manifest")
    if args.history:
        seen = set()
        for commit in git("rev-list", "--all").decode().splitlines():
            for entry in git("ls-tree", "-r", "-z", commit).split(b"\0"):
                if not entry:
                    continue
                metadata, name = entry.split(b"\t", 1)
                _, kind, oid = metadata.split()
                if kind != b"blob" or oid in seen:
                    continue
                seen.add(oid)
                if scan(git("cat-file", "blob", oid.decode())):
                    errors.append(f"Potential credential in Git history: {name.decode('utf8')}")
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        return 1
    print(f"Release checks passed for {len(files)} manifest files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
