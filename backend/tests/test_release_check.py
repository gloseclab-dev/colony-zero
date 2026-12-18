from scripts.release_check import safe_path, scan


def test_release_paths_exclude_local_state_and_credentials():
    assert safe_path(".env.example")
    assert safe_path("backend/colony_zero/runtime.py")
    for path in (".env", "frontend/.env.local", "data/local.sqlite3",
                 "a.sqlite3-wal", "frontend/node_modules/a", "secrets.json",
                 ".npmrc", "../outside", "C:/outside", "a//b"):
        assert not safe_path(path)


def test_secret_scanner_detects_synthetic_patterns_without_echoing_them():
    assert scan(("gsk_" + "a" * 35).encode())
    assert scan(("-----BEGIN " + "PRIVATE KEY-----").encode())
    assert not scan(b"COLONY_MODE=mock")
