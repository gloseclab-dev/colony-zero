import pytest

from colony_zero.storage import reserve_database


def test_existing_database_requires_explicit_opt_in(tmp_path):
    path = tmp_path / "existing.sqlite3"
    original = b"synthetic fixture, not a database"
    path.write_bytes(original)
    with pytest.raises(RuntimeError, match="Existing SQLite database refused"):
        reserve_database(path)
    assert path.read_bytes() == original
    reserve_database(path, allow_existing=True)
    assert path.read_bytes() == original


def test_new_database_is_reserved_once(tmp_path):
    path = tmp_path / "new" / "isolated.sqlite3"
    reserve_database(path)
    assert path.exists()
    with pytest.raises(RuntimeError):
        reserve_database(path)
