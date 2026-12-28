#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team
#
#   This file is part of AUTO-MAS.
#
#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of the
#   License, or (at your option) any later version.
#
#   AUTO-MAS is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See
#   the GNU Affero General Public License for more details.
#
#   You should have received a copy of the GNU Affero General Public License
#   along with AUTO-MAS. If not, see <https://www.gnu.org/licenses/>.

"""BetterGI「奖励识别」日志解析与掉落统计聚合。

BGI 侧对应开关为 ``RewardRecognitionEnabled``（UI：每轮领取后识别奖励名称与数量，
任务结束打印汇总）。开启后每轮领奖会打印一行可解析的掉落明细；**实测（2026-09-14 日志）
明细段被一对 ASCII 双引号包住，首领的来源名也带引号**：

    自动秘境：本轮奖励识别结果 "摩拉 x1000, 大英雄的经验 x5"
    "自动首领讨伐"：本轮奖励识别结果 "冒险家的经验 x2, 摩拉 x800"

本模块只做「把日志行解析成 {物品: 数量}」这一件事；日志文案属上游对外契约
（见 blackbox-boundary.md），上游改文案时解析不到即为空表，不误报。
"""

import re
from typing import Any, Iterable, Mapping, Sequence

# 明细行：<来源>：本轮奖励识别结果 <物品> x<数量>, <物品> x<数量>…
# 日志文件里消息独占一行，但仍允许行首带时间戳/logger 前缀，故用 search 而非 match。
_REWARD_LINE = re.compile(
    r"(?P<source>[^：\n]{1,32})：本轮奖励识别结果[ \t　]*(?P<body>[^\n]*)$"
)
# 单个条目：物品名 + 空格 + x + 数量（物品名允许含空格，如「大英雄的经验」）
_ITEM = re.compile(r"(?P<name>[^,，\n]+?)\s*[xX×]\s*(?P<count>\d+)")
# 明细段两侧的包裹引号。只剥引号类字符：物品名本身可能以「开头（如「久雨莲」的种子），
# 把「」一并计入会破坏名字。不剥则首条物品名带引号（`"摩拉`），且同一物品处于首位/非首位
# 时会被拆成两个键、数量合不到一起。
_QUOTES = "\"'“”"

# 空结果提示（BGI 在没识别到奖励时打印，不产生条目）
_EMPTY_MARK = "本轮奖励识别结果为空"


def parse_drop_lines(lines: Iterable[str]) -> dict[str, int]:
    """把日志行里的掉落明细解析为 ``{物品名: 数量}``（跨轮、跨来源累加）。

    Args:
        lines: 日志行序列（可以带时间戳/logger 前缀）。

    Returns:
        按物品汇总的数量表；没有任何掉落行时返回空字典。
    """

    totals: dict[str, int] = {}
    for raw in lines:
        if not raw or _EMPTY_MARK in raw:
            continue
        matched = _REWARD_LINE.search(raw)
        if matched is None:
            continue
        for item in _ITEM.finditer(matched.group("body")):
            name = item.group("name").strip().strip(_QUOTES)
            if not name:
                continue
            totals[name] = totals.get(name, 0) + int(item.group("count"))
    return totals


def format_drop_statistics(statistics: dict[str, int] | None) -> str:
    """把掉落统计渲染成通知正文段落（「物品: 数量」逐行，数量降序）。"""

    if not statistics:
        return ""
    lines = ["【掉落统计】"]
    for name, count in sorted(statistics.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"{name}: {count}")
    return "\n".join(lines)


# ───────────────────────── v2：带证据归属的奖励事件 ─────────────────────────

_REWARD_CAPABLE_PREFIXES = ("自动秘境", "自动首领讨伐")
FLOW_DROP_LABELS = {"activity": "活动流程", "daily": "日常流程", "free": "自由流程"}


def _reward_source(raw_source: str) -> str:
    value = raw_source.strip().strip(_QUOTES)
    if "]" in value:
        value = value.rsplit("]", 1)[-1].strip()
    for level in ("[INF]", "[WRN]", "[ERR]", "[DBG]"):
        value = value.replace(level, "")
    return value.strip().strip(_QUOTES)


def _reward_step_for_line(
    line_index: int, steps: Sequence[Mapping[str, Any]]
) -> str | None:
    """奖励行只能归给最近开始、且明确支持奖励识别的实际步骤。"""

    candidates: list[tuple[int, int, Mapping[str, Any]]] = []
    for ordinal, step in enumerate(steps):
        try:
            start_line = int(step.get("log_line"))
        except (TypeError, ValueError):
            continue
        if start_line <= line_index:
            candidates.append((start_line, ordinal, step))
    if not candidates:
        return None
    latest = max(item[0] for item in candidates)
    active = [item[2] for item in candidates if item[0] == latest]
    if len(active) != 1:
        return None
    step = active[0]
    task = str(step.get("task") or "").strip().lstrip("▶→ ").strip(_QUOTES)
    if not task.startswith(_REWARD_CAPABLE_PREFIXES):
        return None
    if step.get("outcome") in {"skipped", "uncertain"} or step.get("skipped"):
        return None
    key = str(step.get("step_key") or "").strip()
    return key or None


def parse_drop_events(
    lines: Iterable[str],
    *,
    flow_id: str,
    log_ref: str,
    steps: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """解析一条已绑定流程日志中的奖励事件，并保留物理行证据位置。

    同一物理行只有一条事件；同一物品在不同轮次出现仍是不同事件。事件只含
    已成功读出的正数收益，空识别与疑似格式漂移另记诊断，不算收益。
    """

    events: list[dict[str, Any]] = []
    empty_rounds = 0
    malformed: list[dict[str, Any]] = []
    for line_index, raw in enumerate(lines):
        if not raw:
            continue
        if _EMPTY_MARK in raw:
            empty_rounds += 1
            continue
        matched = _REWARD_LINE.search(raw)
        if matched is None:
            if "本轮奖励识别结果" in raw:
                malformed.append({"line": line_index, "text": raw.strip()[:240]})
            continue
        items: list[dict[str, Any]] = []
        for item in _ITEM.finditer(matched.group("body")):
            name = item.group("name").strip().strip(_QUOTES)
            if name:
                items.append({"name": name, "count": int(item.group("count"))})
        if not items:
            malformed.append({"line": line_index, "text": raw.strip()[:240]})
            continue
        events.append(
            {
                "event_key": f"{log_ref}:{line_index}",
                "flow_id": flow_id,
                "log_ref": log_ref,
                "line": line_index,
                "source": _reward_source(matched.group("source")),
                "step_key": _reward_step_for_line(line_index, steps or ()),
                "items": items,
            }
        )
    return events, {"empty_rounds": empty_rounds, "malformed": malformed}


def _add_items(target: dict[str, int], items: Iterable[Mapping[str, Any]]) -> None:
    for item in items:
        name = str(item.get("name") or "").strip()
        count = int(item.get("count") or 0)
        if name and count > 0:
            target[name] = target.get(name, 0) + count


def summarize_drops(
    events: Iterable[Mapping[str, Any]],
    *,
    enabled: bool,
    steps: Sequence[Mapping[str, Any]] = (),
    diagnostics: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """由同一事件列表派生总计、流程、步骤明细与完整性。"""

    events = list(events)
    total: dict[str, int] = {}
    by_flow: dict[str, dict[str, int]] = {}
    by_step: dict[str, dict[str, Any]] = {}
    unattributed: dict[str, dict[str, int]] = {}
    step_names = {
        str(step.get("step_key") or ""): str(step.get("task") or "未确认步骤")
        for step in steps
    }
    for event in events:
        flow = str(event.get("flow_id") or "")
        items = list(event.get("items") or [])
        _add_items(total, items)
        _add_items(by_flow.setdefault(flow, {}), items)
        step_key = str(event.get("step_key") or "").strip()
        if step_key:
            entry = by_step.setdefault(
                step_key,
                {
                    "flow_id": flow,
                    "name": step_names.get(step_key, "未确认步骤"),
                    "total": {},
                },
            )
            _add_items(entry["total"], items)
        else:
            _add_items(unattributed.setdefault(flow, {}), items)

    malformed = [line for diag in diagnostics for line in (diag.get("malformed") or [])]
    empty_rounds = sum(int(diag.get("empty_rounds") or 0) for diag in diagnostics)
    skipped_steps = [step for step in steps if step.get("reward_recognition_skipped")]
    eligible = [
        step
        for step in steps
        if str(step.get("task") or "").startswith(_REWARD_CAPABLE_PREFIXES)
        and not step.get("resin_exhausted")
        and not step.get("completion_reason") == "resin_exhausted"
        and step.get("outcome") not in {"skipped", "uncertain"}
        and not step.get("skipped")
    ]
    applicable = bool(eligible or events or skipped_steps or malformed)
    if not enabled:
        quality = "disabled"
    elif malformed or skipped_steps:
        quality = "partial"
    elif not events and not empty_rounds and eligible:
        quality = "unavailable"
    else:
        quality = "complete"
    return {
        "enabled": bool(enabled),
        "applicable": applicable,
        "quality": quality,
        "total": total,
        "by_flow": by_flow,
        "by_step": by_step,
        "unattributed": unattributed,
        "events_count": len(events),
        "recognized_rounds": len(events),
        "empty_rounds": empty_rounds,
        "malformed_lines": len(malformed),
        "skipped_recognition_steps": len(skipped_steps),
    }


def format_drop_report(
    summary: Mapping[str, Any] | None, *, compact: bool = False
) -> str:
    """渲染 v2 掉落区。未知/不完整必须与真实零收益区分。"""

    if not summary or not summary.get("applicable"):
        return ""
    quality = str(summary.get("quality") or "")
    total = summary.get("total") or {}
    if quality == "disabled":
        return ""
    lines = ["【掉落统计】"]
    if not total:
        if quality == "partial":
            lines.append("已识别部分暂无收益（部分轮次未识别，以下不是全部收益）")
        elif quality == "unavailable":
            lines.append("未获取到奖励识别结果（不代表没有掉落）")
        else:
            lines.append("本轮未识别到奖励")
        return "\n".join(lines)
    for name, count in sorted(
        ((str(k), int(v)) for k, v in total.items()), key=lambda kv: (-kv[1], kv[0])
    ):
        lines.append(f"{name}: {count}")
    flow_parts: list[str] = []
    for flow_id, items in summary.get("by_flow", {}).items():
        detail = "，".join(
            f"{name} x{count}"
            for name, count in sorted(
                ((str(k), int(v)) for k, v in items.items()),
                key=lambda kv: (-kv[1], kv[0]),
            )
        )
        if detail:
            flow_parts.append(
                f"{FLOW_DROP_LABELS.get(str(flow_id), str(flow_id))}：{detail}"
            )
    if compact and flow_parts:
        lines.append("来源：" + "；".join(flow_parts))
    if not compact:
        for part in flow_parts:
            lines.append(f"· {part}")
        for entry in (summary.get("by_step") or {}).values():
            detail = "，".join(
                f"{name} x{count}"
                for name, count in sorted(
                    ((str(k), int(v)) for k, v in (entry.get("total") or {}).items()),
                    key=lambda kv: (-kv[1], kv[0]),
                )
            )
            if detail:
                flow_label = FLOW_DROP_LABELS.get(
                    str(entry.get("flow_id") or ""), str(entry.get("flow_id") or "")
                )
                lines.append(
                    f"  - {flow_label}/{entry.get('name') or '未确认步骤'}：{detail}"
                )
    if quality == "partial":
        lines.append("注：部分轮次未识别或解析失败，以上仅为已确认部分，不是全部收益。")
    return "\n".join(lines)
