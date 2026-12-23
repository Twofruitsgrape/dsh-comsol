"""Regression tests for ownership, snapshots, temp names and live progress."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import comsol_mcp.session as session_module
from comsol_mcp.errors import ComsolMcpError, SessionError
from comsol_mcp.runtime import Runtime
from comsol_mcp.session import MainModel, Session
from comsol_mcp.tools.post_tools import _unique_tag


def test_unique_tag_never_reuses_an_existing_node():
    existing = {"img_ai_export", "img_ai_export_1", "other"}
    tag = _unique_tag(existing, "img_ai_export")
    assert tag == "img_ai_export_2"
    assert tag not in existing
    assert _unique_tag(existing, "fresh") == "fresh"


def test_autosnapshot_failure_stops_the_mutation(tmp_path: Path, monkeypatch):
    session = Session(tmp_path)
    monkeypatch.delenv("COMSOL_MCP_AUTOSNAPSHOT", raising=False)

    def broken_snapshot(label):
        raise OSError("disk full")

    monkeypatch.setattr(session, "snapshot", broken_snapshot)
    with pytest.raises(ComsolMcpError, match="snapshot failed"):
        session.autosnapshot("before-test")


def test_default_autosnapshot_is_per_mutation(tmp_path: Path, monkeypatch):
    session = Session(tmp_path)
    monkeypatch.delenv("COMSOL_MCP_AUTOSNAPSHOT", raising=False)
    monkeypatch.delenv("COMSOL_MCP_AUTOSNAPSHOT_MIN_INTERVAL", raising=False)
    calls = []
    monkeypatch.setattr(
        session, "snapshot", lambda label: calls.append(label) or tmp_path / "x.mph"
    )
    monkeypatch.setattr(session.snapshots, "prune", lambda keep: 0)

    session.autosnapshot("first")
    session.autosnapshot("second")
    assert calls == ["first", "second"]


def test_gui_helpers_ignore_foreign_desktop_processes(tmp_path: Path, monkeypatch):
    session = Session(tmp_path)
    own = SimpleNamespace(pid=111, poll=lambda: None)
    session.gui_proc = own
    session._owns_gui = True
    session._gui_baseline = {111, 222}
    monkeypatch.setattr(session, "_gui_client_processes", lambda: [111, 222])
    assert session.gui_pids() == [111]

    session._owns_gui = False
    assert session.gui_pids() == []
    called = []
    monkeypatch.setattr("comsol_mcp.session.desktop.close", lambda *a, **k: called.append(a))
    monkeypatch.setattr("comsol_mcp.session.desktop.focus", lambda *a, **k: called.append(a))
    assert session.focus_desktop()["focused"] is False
    report = session.close_desktop()
    assert report["closed"] == [] and "left untouched" in report["notes"][0]
    assert called == []


def test_gui_pids_discovers_relaunched_comsolui_for_own_port(tmp_path: Path, monkeypatch):
    session = Session(tmp_path)
    session.port = 2036
    session._owns_gui = True
    session._gui_baseline = {900}
    # 6.4 launcher exits after starting ComsolUI.exe.
    session.gui_proc = SimpleNamespace(pid=111, poll=lambda: 0)
    current = [900, 28440]
    monkeypatch.setattr(session, "_gui_client_processes", lambda: list(current))
    calls = []

    def command_line(pid):
        calls.append(pid)
        return (
            '"C:\\D\\COMSOL64\\Multiphysics\\bin\\win64\\ComsolUI.exe" '
            '-server localhost -port 2036 -open "model.mph"'
        )

    monkeypatch.setattr(session, "_process_command_line", command_line)
    assert session.gui_pids() == [28440]
    assert session.gui_pids() == [28440]
    assert calls == [28440]  # discovered once, then cached
    current[:] = [900, 28440, 55555]  # an unrelated new GUI on another port
    calls.clear()
    monkeypatch.setattr(
        session, "_process_command_line", lambda pid: calls.append(pid) or "-port 2037"
    )
    assert session.gui_pids() == [28440]
    assert 55555 not in session._owned_gui_pids


def test_gui_process_inventory_includes_comsolui(monkeypatch):
    import subprocess

    monkeypatch.setattr(session_module.env, "IS_WINDOWS", True)
    output = (
        '"ComsolUI.exe","28440","Console","2","1 K"\r\n'
        '"comsolmphclient.exe","111","Console","2","1 K"\r\n'
        '"python.exe","999","Console","1","1 K"\r\n'
    )
    monkeypatch.setattr(
        subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=output)
    )
    assert session_module.Session._gui_client_processes() == [28440, 111]


def test_start_does_not_adopt_a_different_model(tmp_path: Path, monkeypatch):
    session = Session(tmp_path)
    session.port = 2036

    class Java:
        def model(self, tag):
            return SimpleNamespace(label=lambda: "other.mph")

    session._client = SimpleNamespace(java=Java())
    monkeypatch.setattr(session, "_other_client_models", lambda: ["model1"])
    with pytest.raises(SessionError, match="already hosts a different model/session"):
        session._adopt_main_model(Path("wanted.mph"), require_match=True)
    assert session.main is None


def test_prepared_client_uses_selected_backend(monkeypatch):
    import mph

    monkeypatch.setattr(
        session_module.env, "pick_installation", lambda version=None: SimpleNamespace(version="6.2")
    )
    monkeypatch.setattr(session_module, "_PREPARED_CLIENT", None)
    captured = {}

    def fake_client(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(version="6.2")

    monkeypatch.setattr(mph, "Client", fake_client)
    assert session_module.prepare_client() is True
    assert captured == {"version": "6.2", "host": None}
    monkeypatch.setattr(session_module, "_PREPARED_CLIENT", None)


def test_start_rejects_client_server_version_mismatch(tmp_path: Path, monkeypatch):
    session = Session(tmp_path)
    session._client = SimpleNamespace(version="6.2", port=None)
    monkeypatch.setattr(
        session_module.env, "pick_installation", lambda version=None: SimpleNamespace(version="6.4")
    )
    with pytest.raises(SessionError, match="prepared for COMSOL 6.2"):
        session.start(version="6.4")


def test_end_removes_own_orphan_lock_after_server_stopped(tmp_path: Path, monkeypatch):
    model = tmp_path / "m.mph"
    model.write_bytes(b"model")
    lock = tmp_path / "m.mph.lock"
    lock.write_text("owner", encoding="utf-8")

    class ServerProcess:
        pid = 12345

        def __init__(self):
            self.alive = True

        def poll(self):
            return None if self.alive else 0

        def terminate(self):
            self.alive = False

        def wait(self, timeout=None):
            return 0

    session = Session(tmp_path)
    session.main = MainModel("model1", "m.mph", str(model), "gui")
    session.server_proc = ServerProcess()
    session.started_server = True
    monkeypatch.setattr(session, "_gui_client_processes", lambda: [])
    report = session.end(save=False, stop_server=True, close_gui=False)
    assert report["server_stopped"] is True
    assert report["lock_removed"] == str(lock)
    assert not lock.exists()


def test_run_streaming_reports_during_work():
    runtime = Runtime()

    class Progress:
        @staticmethod
        def describe(state):
            return "working"

    class FakeSession:
        progress = Progress()

        @staticmethod
        def poll_progress():
            return {"percent": 42}, ["42%"]

    class Context:
        def __init__(self):
            self.events = []

        async def report_progress(self, *args):
            self.events.append(time.perf_counter())

        async def info(self, line):
            self.events.append(time.perf_counter())

    runtime.session = FakeSession()
    ctx = Context()

    async def exercise():
        timing = {}

        def work():
            time.sleep(0.35)
            timing["finished"] = time.perf_counter()
            return "done"

        before = time.perf_counter()
        result = await runtime.run_streaming(ctx, work, poll=0.03)
        assert result == "done"
        assert ctx.events, "streaming produced no progress notifications"
        assert before + 0.02 < ctx.events[0] < timing["finished"] - 0.05

    try:
        asyncio.run(exercise())
    finally:
        runtime.executor.shutdown(wait=True)
