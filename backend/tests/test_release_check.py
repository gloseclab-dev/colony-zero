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


def test_secret_scanner_covers_additional_credential_formats():
    # Construct fictional values so the source itself contains no credential-shaped literals.
    for prefix, suffix in (("github" + "_pat_", "a" * 45),
                           ("AK" + "IA", "A" * 16),
                           ("xo" + "xb-", "1" * 24),
                           ("np" + "m_", "a" * 36),
                           ("h" + "f_", "a" * 32),
                           ("-----BEGIN " + "ENCRYPTED PRIVATE KEY", "-----")):
        assert scan((prefix + suffix).encode())
