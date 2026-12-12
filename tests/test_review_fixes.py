"""Regression tests for the fixes from the 12 Dec 2026 code review."""

import os
import stat
import sys

import pytest

from agent import compact, inference
from agent import harmony_codec as hc
from agent.sandbox import Sandbox
from agent.tools import default_registry


@pytest.fixture
def registry():
    return default_registry(allow_exec=False, allow_edit=True)


def test_edit_keeps_windows_line_endings(tmp_path, registry):
    f = tmp_path / "win.py"
    f.write_bytes(b"a = 1\r\nb = 2\r\n")
    sb = Sandbox(tmp_path)
    registry.get("read").run({"path": "win.py"}, sb)
    out = registry.get("edit").run({"path": "win.py", "old_string": "b = 2", "new_string": "b = 3"}, sb)
    assert out.startswith("edited")
    assert f.read_bytes() == b"a = 1\r\nb = 3\r\n"
    # A second edit works without re-reading: the file is still "fresh".
    out = registry.get("edit").run({"path": "win.py", "old_string": "a = 1", "new_string": "a = 0"}, sb)
    assert out.startswith("edited")
    assert f.read_bytes() == b"a = 0\r\nb = 3\r\n"


def test_edit_keeps_unix_line_endings(tmp_path, registry):
    f = tmp_path / "unix.py"
    f.write_bytes(b"a = 1\nb = 2\n")
    sb = Sandbox(tmp_path)
    registry.get("read").run({"path": "unix.py"}, sb)
    registry.get("edit").run({"path": "unix.py", "old_string": "b = 2", "new_string": "b = 3"}, sb)
    assert f.read_bytes() == b"a = 1\nb = 3\n"


def test_backup_holds_the_exact_prior_bytes(tmp_path, registry):
    f = tmp_path / "win.py"
    f.write_bytes(b"x = 1\r\n")
    sb = Sandbox(tmp_path)
    registry.get("read").run({"path": "win.py"}, sb)
    registry.get("edit").run({"path": "win.py", "old_string": "1", "new_string": "2"}, sb)
    backup = next((tmp_path / ".agent-backups").glob("win.py.*.bak"))
    assert backup.read_bytes() == b"x = 1\r\n"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_edit_keeps_the_file_mode(tmp_path, registry):
    f = tmp_path / "run.sh"
    f.write_text("echo hi\n")
    os.chmod(f, 0o755)
    sb = Sandbox(tmp_path)
    registry.get("read").run({"path": "run.sh"}, sb)
    registry.get("edit").run({"path": "run.sh", "old_string": "hi", "new_string": "bye"}, sb)
    assert stat.S_IMODE(f.stat().st_mode) == 0o755


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_new_file_gets_the_normal_mode_not_0600(tmp_path, registry):
    old = os.umask(0o022)
    try:
        registry.get("write").run({"path": "new.txt", "content": "x\n"}, Sandbox(tmp_path))
    finally:
        os.umask(old)
    assert stat.S_IMODE((tmp_path / "new.txt").stat().st_mode) == 0o644


def test_compaction_survives_an_unparseable_summary(monkeypatch):
    history = [hc.user_message(f"message {i}") for i in range(12)]
    monkeypatch.setattr(inference, "complete", lambda *a, **k: ([1, 2, 3], {}))

    def bad_parse(tokens, salvage=True):
        raise hc.ParseError("garbage")

    monkeypatch.setattr(hc, "parse", bad_parse)
    assert compact.compact_history(history, keep_recent=4) is history
