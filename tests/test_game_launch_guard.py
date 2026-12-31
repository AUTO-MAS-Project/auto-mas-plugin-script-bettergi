"""MAS 预启动/复用原神后，启动 BGI 前必须等窗口就绪并拦下跨 Session 冲突。"""

import importlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


def _worker(monkeypatch, tmp_path, *, wait_time=120, method="MAS"):
    mod = importlib.import_module("bettergi_adapter.AutoProxy")
    worker = object.__new__(mod.AutoProxyTask)
    worker.script_root_path = tmp_path
    worker.cur_user_item = SimpleNamespace(name="测试账号")
    worker.script_config = SimpleNamespace(
        run=SimpleNamespace(account_switch_method=method),
        game_options=SimpleNamespace(wait_time=wait_time),
    )
    worker.cur_user_config = SimpleNamespace(
        info=SimpleNamespace(id="", password=""),
        switch=SimpleNamespace(resource="官服", uid=""),
    )
    worker.device = None
    worker._push_dispatch_log = AsyncMock()
    return mod, worker


def _logs(worker):
    return "".join(
        str(call.args[0]) for call in worker._push_dispatch_log.await_args_list
    )


@pytest.mark.parametrize(
    ("wait_time", "expected_timeout"),
    [(120, 120), (45, 45), (0, 120)],
)
async def test_ensure_game_waits_window_after_launch(
    tmp_path, monkeypatch, wait_time, expected_timeout
):
    from bettergi_adapter.tools import game_info

    mod, worker = _worker(monkeypatch, tmp_path, wait_time=wait_time)
    game_exe = tmp_path / "YuanShen.exe"
    events = []

    class FakeClientProcess:
        def __init__(self, *, device=None):
            self.device = device

        async def open_process(self, exe, **kwargs):
            events.append(("open", Path(exe)))

    async def fake_wait(target, timeout):
        events.append(("wait", target.name, target.exe, timeout))
        return True

    monkeypatch.setattr(mod, "ClientProcess", FakeClientProcess)
    monkeypatch.setattr(mod, "wait_process_window_ready", fake_wait)
    monkeypatch.setattr(game_info, "resolve_game_exe", lambda root, path: game_exe)
    monkeypatch.setattr(game_info, "find_running_game_exe", lambda names: None)

    assert await worker._ensure_user_game_running(str(game_exe)) == game_exe
    # 先拉起进程，再等窗口就绪；顺序不可颠倒。
    assert [event[0] for event in events] == ["open", "wait"]
    _, name, exe, timeout = events[1]
    assert name == "YuanShen.exe"
    assert exe == str(game_exe)
    assert timeout == expected_timeout
    assert "原神主窗口已就绪" in _logs(worker)


async def test_already_running_still_waits_window(tmp_path, monkeypatch):
    """已在运行但主窗口尚未出现的分支也必须等待，不能直接放 BGI 启动。"""
    from bettergi_adapter.tools import game_info

    mod, worker = _worker(monkeypatch, tmp_path)
    game_exe = tmp_path / "GenshinImpact.exe"
    waits = []

    async def fake_wait(target, timeout):
        waits.append((target.name, target.exe, timeout))
        return True

    monkeypatch.setattr(mod, "wait_process_window_ready", fake_wait)
    monkeypatch.setattr(game_info, "resolve_game_exe", lambda root, path: game_exe)
    monkeypatch.setattr(game_info, "find_running_game_exe", lambda names: game_exe)

    assert await worker._ensure_user_game_running(str(game_exe)) == game_exe
    assert waits == [("GenshinImpact.exe", str(game_exe), 120)]
    assert "跳过游戏启动" in _logs(worker)


async def test_window_wait_timeout_aborts_before_bgi(tmp_path, monkeypatch):
    from bettergi_adapter.tools import game_info

    mod, worker = _worker(monkeypatch, tmp_path, wait_time=30)
    game_exe = tmp_path / "YuanShen.exe"

    class FakeClientProcess:
        def __init__(self, *, device=None):
            self.device = device
            self.opened = False

        async def open_process(self, exe, **kwargs):
            self.opened = True

    async def timeout_wait(target, timeout):
        raise RuntimeError("游戏窗口在 30 秒内未就绪（YuanShen.exe）")

    monkeypatch.setattr(mod, "ClientProcess", FakeClientProcess)
    monkeypatch.setattr(mod, "wait_process_window_ready", timeout_wait)
    monkeypatch.setattr(game_info, "resolve_game_exe", lambda root, path: game_exe)
    monkeypatch.setattr(game_info, "find_running_game_exe", lambda names: None)

    assert await worker._start_account_game(str(game_exe)) is False
    logs = _logs(worker)
    assert "游戏启动失败" in logs
    assert "主窗口未在 30 秒内就绪" in logs
    assert worker._account_switch_failure_reason.startswith("游戏启动失败")


@pytest.mark.parametrize("method", ["MAS", "BGI"])
async def test_switch_account_rejects_foreign_session_game(
    tmp_path, monkeypatch, method
):
    from bettergi_adapter.tools import game_info

    mod, worker = _worker(monkeypatch, tmp_path, method=method)
    monkeypatch.setattr(mod, "client_executable_path", lambda user: "bound-game.exe")
    monkeypatch.setattr(
        game_info,
        "find_foreign_session_game_pids",
        lambda names: {4321: "YuanShen.exe"},
    )
    worker._ensure_user_game_running = AsyncMock()
    worker._start_account_game = AsyncMock()

    assert await worker._switch_account() is False
    worker._ensure_user_game_running.assert_not_awaited()
    worker._start_account_game.assert_not_awaited()
    reason = worker._account_switch_failure_reason
    assert "其他桌面会话" in reason
    assert "PID 4321" in reason
    assert "PID 4321" in _logs(worker)


def test_find_foreign_session_game_pids_subtracts_current_session(monkeypatch):
    from bettergi_adapter.tools import game_info

    class FakeProcess:
        def __init__(self, pid):
            self.pid = pid

    monkeypatch.setattr(
        game_info,
        "find_pids_by_name",
        lambda name: [100] if name == "YuanShen.exe" else [],
    )
    infos = [
        (FakeProcess(100), {"name": "YuanShen.exe"}),  # 当前 Session
        (FakeProcess(200), {"name": "YuanShen.exe"}),  # 其他 Session
        (FakeProcess(300), {"name": "BetterGI.exe"}),  # 无关进程
        (FakeProcess(400), {"name": "GenshinImpact.exe"}),
    ]
    monkeypatch.setattr(game_info, "iter_process_info", lambda attrs: iter(infos))
    assert game_info.find_foreign_session_game_pids(
        ("YuanShen.exe", "GenshinImpact.exe")
    ) == {200: "YuanShen.exe", 400: "GenshinImpact.exe"}


def test_game_options_wait_time_default_and_zero_fallback(monkeypatch):
    from bettergi_adapter.config import BetterGIConfig

    assert BetterGIConfig.GameFields().wait_time == 120
    assert BetterGIConfig.GameFields(wait_time=45).wait_time == 45
    assert BetterGIConfig.GameFields(wait_time=None).wait_time == 0
