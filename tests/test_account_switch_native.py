"""原生切号 OCR 回放。采样序号独立于 40px 步长的画面签名。"""

import asyncio
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from bettergi_adapter.tools import account_switch_native as switch

TITLE = ("点 击进入", (900, 930, 120, 32))
PANEL = ("登录记录", (900, 320, 120, 30))
DIALOG = ("登录其他账号", (860, 680, 200, 30))
SPLASH = ("健康 游戏忠告", (700, 300, 400, 30))
SIDE = (1540, 520, 100, 30)
CENTER = (940, 520, 100, 30)


@pytest.fixture
def replay(monkeypatch):
    def setup(frames, *, static=False):
        run = SimpleNamespace(now=0, captures=[], reads=[], clicks=[])

        def wait(seconds):
            run.now += seconds

        def capture(hwnd, *, activate):
            assert not activate
            index = len(run.captures)
            run.captures.append(hwnd)
            if index < len(frames) and frames[index] is None:
                raise RuntimeError("lost window")
            return np.array([[0 if static else index, index]])

        def ocr(frame, roi=None):
            run.reads.append(run.now)
            return frames[min(frame[0, 1], len(frames) - 1)]

        def click(hwnd, box, *, after_sleep):
            run.clicks.append((hwnd, box, len(run.captures)))
            wait(after_sleep)

        monkeypatch.setattr(switch, "time", SimpleNamespace(monotonic=lambda: run.now))
        monkeypatch.setattr(switch, "_wait", wait)
        monkeypatch.setattr(switch, "_capture_window", capture)
        monkeypatch.setattr(switch, "_tool_ocr", SimpleNamespace(ocr_image=ocr))
        monkeypatch.setattr(switch, "_click_box", click)
        monkeypatch.setattr(
            switch,
            "win32gui",
            SimpleNamespace(error=OSError, IsWindow=lambda h: False),
            raising=False,
        )
        return run

    return setup


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        ([TITLE, ("适龄提示", SIDE)], "title"),
        ([("点击进入活动", TITLE[1])], None),
        ([("点击进入", SIDE)], None),
        ([TITLE, SPLASH, PANEL], None),
        ([TITLE, ("请在游戏前详阅", SIDE)], None),
        ([TITLE, ("登录记录", SIDE)], "title"),
        ([TITLE, ("退出并保留登录记录", CENTER)], "blocked"),
        ([TITLE, ("上次登录 12:30", CENTER)], "blocked"),
        ([TITLE, ("138******78", CENTER)], "blocked"),
        ([TITLE, ("登录 记录", (880, 250, 120, 32))], "panel"),
        ([TITLE, ("登录记录", (880, 390, 120, 32))], "panel"),
        ([TITLE, ("请输入 密码", CENTER)], "password"),
        ([("已阅读并同意《用户协议》和《隐私政策》", CENTER)], "password"),
        ([DIALOG, ("用户协议", CENTER)], "dialog"),
        ([("bilibili游戏隐私政策提示", CENTER)], "privacy"),
        ([("不同意隐私政策提示", CENTER)], None),
        (
            [PANEL, ("已退出登录", CENTER), ("上次登录", CENTER), ("登录", CENTER)],
            "panel",
        ),
        (
            [PANEL, ("切换账号啦", CENTER), ("上次登录", CENTER), ("登录", CENTER)],
            "panel",
        ),
        ([PANEL, ("确认切换账号？", CENTER), ("确定", CENTER)], "blocked"),
        ([TITLE, ("退出登录", CENTER)], "blocked"),
    ],
)
def test_foreground_state(items, expected):
    assert switch._screen_state(items) == expected


@pytest.mark.parametrize(
    ("item", "state"),
    [
        (TITLE, "title"),
        (DIALOG, "dialog"),
        (PANEL, "panel"),
        (("输入密码", CENTER), "password"),
        (("隐私政策", CENTER), "privacy"),
    ],
)
def test_static_miss_and_independent_confirmation(replay, item, state):
    run = replay([[], [], [], [item], [item]], static=True)
    assert switch._wait_until_state(1, print, (state,)) == (1, state)
    assert run.reads == pytest.approx([0, 9, 9.6])


def test_verification_resets_on_splash_and_state_change(replay):
    run = replay([[TITLE], [TITLE, SPLASH], [TITLE], [TITLE, DIALOG], [DIALOG]])
    assert switch._wait_for_actionable_state(1, print) == (1, "dialog")
    assert len(run.reads) == 5


def test_reacquired_window_needs_two_new_samples(replay, monkeypatch):
    run = replay([[TITLE], None, [TITLE], [TITLE]], static=True)
    monkeypatch.setattr(switch, "_reacquire_game_hwnd", lambda log: 2)
    assert switch._wait_for_actionable_state(1, print) == (2, "title")
    assert run.captures == [1, 1, 2, 2]


@pytest.mark.parametrize(
    ("static", "confirmed", "expected"),
    [
        (True, False, [("confirm", 60), ("escape", 90)]),
        (True, True, [("confirm", 60)]),
        (False, False, [("escape", 90)]),
    ],
)
def test_refresh_does_not_extend_deadlines(
    replay, monkeypatch, static, confirmed, expected
):
    run = replay([[]], static=static)
    events = []

    def confirm(*args):
        events.append(("confirm", run.now))
        return confirmed

    monkeypatch.setattr(switch, "_IN_GAME_UPDATE_TIMEOUT", 93)
    monkeypatch.setattr(switch, "_click_confirm_dialog", confirm)
    monkeypatch.setattr(
        switch,
        "_exit_to_title_from_game",
        lambda *a: events.append(("escape", run.now)),
    )
    with pytest.raises(RuntimeError, match="超时"):
        switch._wait_for_actionable_state(1, print)
    assert run.now == 93
    assert events == expected


def test_cancel_during_verification_does_not_release_state(replay, monkeypatch):
    run = replay([[TITLE]])
    stop = threading.Event()
    token = switch._stop_event.set(stop)
    monkeypatch.setattr(switch, "_wait", lambda seconds: stop.set())
    try:
        with pytest.raises(asyncio.CancelledError):
            switch._wait_for_actionable_state(1, print)
    finally:
        switch._stop_event.reset(token)
    assert run.reads == [0]


@pytest.mark.parametrize(
    "wait", [switch._wait_login_success, switch._wait_bili_panel_closed]
)
def test_partial_panel_resets_absence_count(replay, wait):
    run = replay(
        [[], [("上次登录", CENTER)], [], [("138***78", CENTER)], [], [("同意", SIDE)]]
    )
    wait(1, print)
    assert len(run.reads) == 6
    assert not run.clicks


def test_enter_clicks_second_box_and_waits_for_two_absences(replay):
    moved = ("点击进入", (890, 942, 120, 32))
    run = replay([[TITLE], [TITLE, PANEL], [TITLE], [moved], [], [TITLE], [], []])
    switch._enter_game(1, print)
    assert run.clicks == [(1, moved[1], 4)]
    assert len(run.reads) == 8


def test_enter_retries_only_three_times(replay):
    run = replay([[TITLE]])
    with pytest.raises(RuntimeError, match="未进入主世界"):
        switch._enter_game(1, print)
    assert len(run.clicks) == 3


def test_bili_privacy_panel_and_title_use_confirmed_state(replay, monkeypatch):
    privacy = [("隐私政策", CENTER)]
    run = replay([privacy, privacy, [PANEL], [PANEL], [TITLE, PANEL], [TITLE], [TITLE]])
    actions = []
    for name in (
        "_click_bili_agree",
        "_select_bili_account",
        "_click_bili_login",
        "_wait_bili_panel_closed",
        "_enter_game",
    ):
        monkeypatch.setattr(switch, name, lambda *args, step=name: actions.append(step))
    switch._switch_account_bili(1, "nickname", print)
    assert actions == [
        "_click_bili_agree",
        "_select_bili_account",
        "_click_bili_login",
        "_wait_bili_panel_closed",
        "_enter_game",
    ]
    assert len(run.reads) == 7
    assert not run.clicks


def test_confirmation_requires_prompt_and_in_panel_button(replay):
    buttons = [("确定", SIDE), ("确 定", CENTER), ("确定", (600, 500, 80, 30))]
    run = replay([buttons, [*buttons, ("确认切换账号？", CENTER)], [PANEL]])
    switch._open_bili_panel_from_title(1, print)
    assert run.clicks == [
        (1, (*switch._BILI_SWITCH_ICON_POINT, 1, 1), 0),
        (1, CENTER, 2),
    ]


def test_ocr_error_does_not_reacquire_window(replay, monkeypatch):
    replay([[]])

    def fail(frame):
        raise RuntimeError("OCR failed")

    monkeypatch.setattr(switch._tool_ocr, "ocr_image", fail)
    with pytest.raises(RuntimeError, match="OCR failed"):
        switch._wait_for_actionable_state(1, print)


def test_stall_dialog_lost_window_resets_signature(replay, monkeypatch):
    run = replay([[], [], None, [TITLE], [TITLE]], static=True)
    monkeypatch.setattr(switch, "_IN_GAME_STALL_SECONDS", 3)
    monkeypatch.setattr(switch, "_reacquire_game_hwnd", lambda log: 2)
    assert switch._wait_for_actionable_state(1, print) == (2, "title")
    assert run.captures == [1, 1, 1, 2, 2]
    assert run.reads == pytest.approx([0, 3, 3.6])


def test_paimon_exit_ignores_unrelated_buttons(replay, monkeypatch):
    exit_box = (100, 950, 120, 32)
    run = replay(
        [
            [("退出游戏", SIDE), ("退出 游戏", exit_box)],
            [("确认", SIDE), ("确认退出？", CENTER), ("确 认", CENTER)],
        ]
    )
    monkeypatch.setattr(switch, "_press_escape", lambda *a, **kw: None)
    assert switch._exit_to_title_from_game(1, print)
    assert run.clicks == [(1, exit_box, 1), (1, CENTER, 2)]


def test_enter_without_title_does_not_click(replay):
    run = replay([[("点击进入", SIDE)]])
    switch._enter_game(1, print)
    assert run.now == 20
    assert not run.clicks


def test_enter_verifies_title_across_appearance_deadline(replay):
    # 首次短暂出现使轮询时间偏移 0.6s，真正标题在 19.6s 出现。
    run = replay([[TITLE]] + [[]] * 19 + [[TITLE], [TITLE], [], []])
    switch._enter_game(1, print)
    assert run.reads[20:22] == pytest.approx([19.6, 20.2])
    assert run.clicks == [(1, TITLE[1], 22)]


@pytest.mark.parametrize("miss", [29, 30])
def test_enter_rechecks_after_single_miss_at_retry_deadline(replay, miss):
    # 两帧确认后点击，点击结束时即采样第 0 秒。
    frames = [[TITLE]] * (2 + miss) + [[], [TITLE], [TITLE], [], []]
    run = replay(frames)
    switch._enter_game(1, print)
    assert run.clicks == [(1, TITLE[1], 2), (1, TITLE[1], 2 + miss + 3)]


def test_enter_verifies_first_title_hit_at_appearance_deadline(replay):
    # 第 20 秒边缘才首次命中标题时，仍应补采确认并点击，而非误判已进主世界。
    run = replay([[]] * 20 + [[TITLE], [TITLE], [], []])
    switch._enter_game(1, print)
    assert run.clicks == [(1, TITLE[1], 22)]


@pytest.mark.parametrize("frame", [[TITLE, PANEL], [PANEL]])
def test_enter_fails_when_blocked_by_panel_past_deadline(replay, frame):
    run = replay([frame])
    with pytest.raises(RuntimeError, match="未进入主世界"):
        switch._enter_game(1, print)
    assert not run.clicks


def test_bili_agree_ignores_single_frame_miss_on_entry_and_close(replay):
    privacy = [("隐私政策", CENTER), ("同意", CENTER)]
    run = replay([[], privacy, [], privacy, [], []])
    switch._click_bili_agree(1, print)
    assert run.clicks == [(1, CENTER, 2)]
    assert len(run.reads) == 6
