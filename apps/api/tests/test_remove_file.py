"""Deleting a file that a background job still has open (Windows) waits briefly, then leaves it for the sweep."""
from pathlib import Path

from app import storage as st


def test_a_briefly_locked_file_is_removed_once_released(tmp_path, monkeypatch):
    f = tmp_path / "a.wav"; f.write_bytes(b"x")
    real, calls = Path.unlink, []

    def flaky(self, missing_ok=False):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(32, "in use by another process")
        return real(self, missing_ok=missing_ok)
    monkeypatch.setattr(Path, "unlink", flaky)
    assert st.remove_file(f) is True and not f.exists() and len(calls) == 3


def test_a_file_that_stays_locked_is_left_for_the_sweep_without_raising(tmp_path, monkeypatch):
    f = tmp_path / "b.wav"; f.write_bytes(b"x")

    def locked(self, missing_ok=False):
        raise PermissionError(32, "in use by another process")
    monkeypatch.setattr(Path, "unlink", locked)
    assert st.remove_file(f, wait=0.3) is False and f.exists()


def test_missing_files_count_as_removed(tmp_path):
    assert st.remove_file(tmp_path / "never.wav") is True
