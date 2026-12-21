#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team
#
#   This file is part of AUTO-MAS.
#
#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of the
#   License, or (at your option) any later version.

"""BetterGI 任务报错时的窗口截图。

截图是诊断旁路：只在 BGI 日志出现错误信号时尽力抓取当前原神窗口，不参与
任务成败判定，任何采集/落盘失败都只记日志，不能覆盖原始异常。BGI 的
PathExecutor 等链路不会为所有失败自动留图，而分步表要到账号收尾才解析，
那时进程和画面通常已经不存在，所以必须在运行中按增量日志触发。
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from auto_mas_core.host.tools import error_screenshot as _tool_error_screenshot
from auto_mas_core.host.utils import IS_WINDOWS, get_logger
from auto_mas_core.host.utils_common import game_window as _game_window
from PIL import Image

logger = get_logger("BetterGI 报错截图")

ERROR_SCREENSHOT_MODES: tuple[str, ...] = ("关闭", "仅保存", "保存并推送")
ERROR_SCREENSHOT_PUSH_MODE = "保存并推送"
ERROR_SCREENSHOT_LIMIT = 4
_SCREENSHOT_DIR = "bgi-task-errors"

# 与 AutoProxy 中用于结束/收尾的游戏进程集合一致；云原神没有本地游戏路径，
# 但仍有可截图的游戏窗口，因此同样纳入。
_GAME_WINDOW_PROCESS_NAMES: tuple[str, ...] = (
    "YuanShen.exe",
    "GenshinImpact.exe",
    "Genshin Impact Cloud Game.exe",
    "Genshin Impact Cloud.exe",
)

_LOGGER_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*$")
_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


@dataclass(frozen=True)
class ErrorScreenshot:
    """一张已落盘的报错截图及其通知标签。"""

    path: Path
    label: str
    captured_at: datetime


def _one_line(text: str, limit: int = 100) -> str:
    cleaned = " ".join(_ANSI_RE.sub("", str(text)).split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1] + "…"


def _mas_step_label(line: str, marker: str, prefix: str) -> str:
    """解析 ``MARKER: uid name detail``；uid 只作内部身份，不进截图标签。"""

    rest = line.partition(marker)[2].strip()
    parts = rest.split(" ", 2)
    name = parts[1].strip() if len(parts) > 1 else ""
    detail = parts[2].strip() if len(parts) > 2 else ""
    fallback = parts[0] if parts else "未知任务"
    label = f"{prefix}：{name or fallback}"
    return f"{label}（{detail}）" if detail else label


def scan_error_signals(lines: Iterable[str]) -> list[str]:
    """从新增日志行提取应当留图的错误信号，保持出现顺序。

    只认日志级别头、MAS 的失败标记和少量明确的终态警告；不把每条普通
    ``[WRN]`` 都当失败。Serilog 头行下面紧跟的是同一条错误的消息正文，
    已由头行留图后不再重复触发。纯 ``TaskControl`` 可恢复错误也会留作
    “报错现场”，但本函数不参与最终成败判定。
    """

    signals: list[str] = []
    after_error_header = False
    for raw in lines:
        line = _ANSI_RE.sub("", str(raw)).strip()
        if not line:
            continue
        if "[FTL]" in line or "[ERR]" in line:
            tail = line.rsplit(" ", 1)[-1].strip() if line.startswith("[") else ""
            source = ""
            if _LOGGER_NAME_RE.fullmatch(tail):
                source = f"（{tail.rsplit('.', 1)[-1]}）"
            level = "BetterGI 致命错误" if "[FTL]" in line else "BetterGI 错误日志"
            signals.append(level + source)
            after_error_header = True
            continue

        if "MAS_STEP_FAIL:" in line:
            signals.append(_mas_step_label(line, "MAS_STEP_FAIL:", "步骤失败"))
            after_error_header = False
            continue
        if "MAS_STEP_MISSING_CONFIG:" in line:
            signals.append(
                _mas_step_label(line, "MAS_STEP_MISSING_CONFIG:", "步骤配置缺失")
            )
            after_error_header = False
            continue
        if "MAS_PLAN_FAIL" in line:
            detail = line.partition("MAS_PLAN_FAIL")[2].strip()
            signals.append(f"执行层编排失败：{detail}" if detail else "执行层编排失败")
            after_error_header = False
            continue

        if after_error_header:
            after_error_header = False
            continue

        if "执行配置组任务时失败" in line:
            signals.append("BGI 执行配置组任务时失败")
        elif "任务启动失败" in line:
            signals.append("BetterGI 任务启动失败")
        elif "此追踪脚本未正常走完" in line:
            signals.append("地图追踪未正常走完")
        elif "判定失败" in line and (
            "实际战斗次数" in line or "路径追踪任务未完全走完" in line
        ):
            signals.append("地图追踪未达到完成条件")
    return signals


def capture_window_client_image(hwnd: int) -> Image.Image:
    """只从目标窗口 DC 取客户区，绝不读取桌面像素。

    宿主的通用 ``capture_window_image`` 按窗口坐标裁剪桌面截图，窗口被其他
    程序遮挡时会把前方窗口截进来。报错截图可能外发，不能沿用该实现：
    这里用 ``PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT)`` 让窗口
    自己渲染到独立位图；失败或得到纯色时由采集器跳过，不回退桌面裁剪。
    """

    if not IS_WINDOWS:
        raise RuntimeError("报错截图仅支持 Windows 窗口捕获")
    import ctypes
    from ctypes import wintypes

    import win32gui
    import win32ui

    if not win32gui.IsWindow(hwnd):
        raise RuntimeError("目标游戏窗口已失效")
    _, _, width, height = win32gui.GetClientRect(hwnd)
    if width <= 0 or height <= 0 or width > 16384 or height > 16384:
        raise RuntimeError(f"目标游戏窗口客户区尺寸异常: {width}x{height}")

    window_dc = win32gui.GetWindowDC(hwnd)
    if not window_dc:
        raise RuntimeError("无法获取目标游戏窗口 DC")
    source_dc = memory_dc = bitmap = None
    try:
        source_dc = win32ui.CreateDCFromHandle(window_dc)
        memory_dc = source_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(source_dc, width, height)
        memory_dc.SelectObject(bitmap)
        # 3 = PW_CLIENTONLY | PW_RENDERFULLCONTENT：只渲染目标窗口客户区。
        print_window = ctypes.windll.user32.PrintWindow
        print_window.argtypes = [
            wintypes.HWND,
            wintypes.HDC,
            wintypes.UINT,
        ]
        print_window.restype = wintypes.BOOL
        rendered = print_window(int(hwnd), memory_dc.GetSafeHdc(), 3)
        if not rendered:
            raise RuntimeError("目标游戏窗口未返回可捕获画面")
        bits = bitmap.GetBitmapBits(True)
        return Image.frombuffer(
            "RGB", (width, height), bits, "raw", "BGRX", 0, 1
        ).copy()
    finally:
        if bitmap is not None:
            win32gui.DeleteObject(bitmap.GetHandle())
        if memory_dc is not None:
            memory_dc.DeleteDC()
        if source_dc is not None:
            source_dc.DeleteDC()
        win32gui.ReleaseDC(hwnd, window_dc)


def capture_game_window_image() -> Image.Image:
    """按原神进程定位窗口，再只捕获该窗口自己的客户区。"""

    hwnd = _game_window.find_window(process_names=_GAME_WINDOW_PROCESS_NAMES)
    if hwnd is None:
        raise RuntimeError("未找到原神游戏窗口")
    return capture_window_client_image(hwnd)


def save_error_screenshot(image: Image.Image) -> Path | None:
    """交给宿主统一压缩、落盘到 ``debug/bgi-task-errors``。"""

    return _tool_error_screenshot.save_error_screenshot(
        image=image,
        dir_name=_SCREENSHOT_DIR,
        file_prefix="error",
    )


class ErrorScreenshotCollector:
    """一个账号一次运行内的报错截图采集器。

    采集是尽力而为的旁路：同一时刻只允许一次抓屏；窗口找不到、画面纯色、
    保存失败都吞掉并记日志。最多尝试 ``limit`` 次、保留 ``limit`` 张，
    避免某个反复报错的步骤拖慢日志监控或塞满通知。
    """

    def __init__(
        self,
        *,
        mode: str,
        account: str = "",
        limit: int = ERROR_SCREENSHOT_LIMIT,
    ) -> None:
        self.mode = mode if mode in ERROR_SCREENSHOT_MODES else "关闭"
        self.account = str(account or "")
        self.limit = max(1, int(limit))
        self.records: list[ErrorScreenshot] = []
        self._attempts = 0
        self._lock = asyncio.Lock()

    @property
    def enabled(self) -> bool:
        return self.mode != "关闭"

    @property
    def should_push(self) -> bool:
        return self.mode == ERROR_SCREENSHOT_PUSH_MODE

    @property
    def full(self) -> bool:
        return len(self.records) >= self.limit or self._attempts >= self.limit

    async def capture(self, trigger: str) -> bool:
        """在报错信号到达时抓一张图；返回本信号是否新产生了一张可用截图。"""

        if not self.enabled or self.full or self._lock.locked():
            return False
        async with self._lock:
            if self.full:
                return False
            self._attempts += 1
            try:
                image = await asyncio.to_thread(capture_game_window_image)
            except Exception as error:
                logger.warning(f"账号 {self.account} 报错截图抓取失败: {error}")
                return False
            try:
                low, high = image.convert("L").getextrema()
                if high - low < 8:
                    logger.warning(f"账号 {self.account} 报错截图为纯色画面，放弃保存")
                    return False
                path = await asyncio.to_thread(save_error_screenshot, image)
            except Exception as error:
                logger.warning(f"账号 {self.account} 报错截图保存失败: {error}")
                return False
            if path is None:
                return False
            detail = _one_line(trigger) or "任务报错"
            label = f"{self.account} · {detail}" if self.account else detail
            self.records.append(
                ErrorScreenshot(
                    path=Path(path), label=label, captured_at=datetime.now()
                )
            )
            logger.warning(f"账号 {self.account} 报错截图已保存（{detail}）: {path}")
            return True
