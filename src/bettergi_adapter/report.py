#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team
#
#   This file is part of AUTO-MAS.
#
#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of
#   the License, or (at your option) any later version.
#
#   AUTO-MAS is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See
#   the GNU Affero General Public License for more details.
#
#   You should have received a copy of the GNU Affero General Public License
#   along with AUTO-MAS. If not, see <https://www.gnu.org/licenses/>.

from datetime import datetime
from html import escape

from auto_mas_core.host.core_notify import templates as _notification_template
from auto_mas_core.host.core_notify_report import render_aggregate_push_log
from auto_mas_core.host.core_notify_task_content import user_statistics_text
from auto_mas_core.host.models_notification import NotificationSummary, NotifyPayload

from bettergi_adapter.tools.drop_statistics import (
    format_drop_report,
    format_drop_statistics,
)
from bettergi_adapter.tools.flow_runtime import format_flow_result
from bettergi_adapter.tools.push_log import steps_to_push_log
from bettergi_adapter.tools.run_report import notification_flows

_STEP_TIME_FMT = "%H:%M:%S"


def _step_duration(step: dict) -> str:
    """把一步的起止时刻换算成人类可读用时（秒/分+秒）；缺时间或解析失败返回 —。"""
    try:
        a = datetime.strptime(step["start"].split(".")[0], _STEP_TIME_FMT)
        b = datetime.strptime(step["end"].split(".")[0], _STEP_TIME_FMT)
    except (KeyError, ValueError, AttributeError):
        return "—"
    total = (
        (b.hour - a.hour) * 3600 + (b.minute - a.minute) * 60 + (b.second - a.second)
    )
    if total < 0:
        # 跨零点（如 23:59:30 → 00:00:30）：时间戳只有时分秒，差值为负即补一天
        total += 86400
    if total < 60:
        return f"{total}秒"
    return f"{total // 60}分{total % 60}秒"


def _render_one_dragon_steps(steps: list[dict]) -> str:
    """把「一条龙分步执行」拼成通知文本段落：每步一行，成功 ✓+时间，异常标注原因/次数+时间。"""
    if not steps:
        return ""
    lines = ["【一条龙分步执行】"]
    for s in steps:
        tag = f"{s['index']}/{s['total']}"
        span = f"{s['start']} → {s['end']}（{_step_duration(s)}）"
        note = str(s.get("completion_note") or "").strip()
        if s.get("ok", True) and note:
            extra = ""
            if s.get("warning_text"):
                extra += f"；仍需关注：{s['warning_text']}"
            if s.get("issue_count"):
                extra += (
                    f"；另有 {s['issue_count']} 处异常：{s.get('issue_text') or ''}"
                )
            icon = "⚠" if extra else "✓"
            lines.append(f"{icon} {tag} {s['task']} 完成（附注：{note}{extra}） {span}")
        elif s["ok"] and s.get("skipped"):
            reason = f" · {s['skip_text']}" if s.get("skip_text") else ""
            lines.append(f"⏭ {tag} {s['task']} 已跳过{reason} {span}")
        elif s["ok"] and s.get("outcome") == "partial":
            detail = str(s.get("warning_text") or "目标已达成，但路径未完全走完")
            if detail.startswith("部分完成："):
                detail = detail[len("部分完成：") :]
            lines.append(f"◐ {tag} {s['task']} 部分完成 · {detail} {span}")
        elif s["ok"] and s.get("warning_text"):
            lines.append(f"⚠ {tag} {s['task']} 需关注 · {s['warning_text']} {span}")
        elif s["ok"] and not s["issue_count"]:
            lines.append(f"✓ {tag} {s['task']} 成功 {span}")
        elif s["ok"]:
            lines.append(
                f"✓ {tag} {s['task']} 成功（含 {s['issue_count']} 处异常: {s['issue_text']}） {span}"
            )
        else:
            reason = (
                f" · {s['issue_text']}" if s["issue_text"] else " · 未走完就结束/中断"
            )
            lines.append(f"✗ {tag} {s['task']} 失败{reason} {span}")
    return "\n".join(lines)


def _render_completion_notes(steps: list[dict]) -> str:
    """精简通知也保留树脂耗尽等正常完成的原因，不用警告/失败措辞。"""

    notes = [
        f"✓ {step.get('task') or '未知任务'} 完成（附注：{str(step['completion_note']).strip()}）"
        for step in steps
        if step.get("ok", True) and step.get("completion_note")
    ]
    return "\n".join(notes)


def _render_one_dragon_notices(steps: list[dict]) -> str:
    """与 ZZZ-OD 共用按状态归并的汇总渲染，任务名与具体原因一起合并。"""
    notices = [
        step
        for step in steps
        if not step["ok"] or step.get("warning_text") or step.get("skipped")
    ]
    return "\n".join(render_aggregate_push_log(steps_to_push_log(notices)))


_FLOW_ICONS = {
    "completed": "✓",
    "partial": "◐",
    "skipped": "⏭",
    "failed": "✗",
    "cancelled": "⊘",
    "blocked": "⛔",
}


def _flow_report_lines(report: dict, *, include_step_warnings: bool) -> list[str]:
    """流程状态与可见警告；紧凑渠道也保留需关注的具体原因。"""

    visible_steps = report.get("_visible_steps")
    lines: list[str] = []
    for flow in notification_flows(report):
        result = format_flow_result(flow)
        icon = _FLOW_ICONS.get(str(flow.get("status")), "•")
        lines.append(f"{icon} {result}")
        visible_warning_texts = {
            str(step.get("warning_text")).strip()
            for step in visible_steps or ()
            if step.get("flow_id") == flow.get("flow_id") and step.get("warning_text")
        }
        reasons = list(flow.get("warnings") or [])
        for warning in reasons:
            text = str(warning)
            if text in visible_warning_texts:
                # 可见步骤会在下方（或完整版分步表）带任务名展示同一原因。
                # 隐藏路线只去掉路线名/详情，流程级警告原因仍必须保留。
                continue
            lines.append(f"   ⚠ {text}")
        for issue in flow.get("operational_issues") or []:
            lines.append(f"   · 运行提示：{issue}")
        if include_step_warnings and visible_steps is not None:
            for step in visible_steps:
                if step.get("flow_id") != flow.get("flow_id"):
                    continue
                warning = str(step.get("warning_text") or "").strip()
                if warning:
                    lines.append(f"   ⚠ {step.get('task') or '未知任务'}：{warning}")
                note = str(step.get("completion_note") or "").strip()
                if note and step.get("ok", True):
                    lines.append(
                        f"   ✓ {step.get('task') or '未知任务'} 完成（附注：{note}）"
                    )
    return lines


def _report_step_lines(steps: list[dict]) -> list[str]:
    lines: list[str] = []
    for step in steps:
        tag = f"{step.get('index', '?')}/{step.get('total', '?')}"
        span = (
            f"{step.get('start') or '—'} → {step.get('end') or '—'}"
            f"（{_step_duration(step)}）"
        )
        outcome = str(step.get("outcome") or "")
        note = str(step.get("completion_note") or "").strip()
        if note and step.get("ok", True):
            extra = ""
            if step.get("warning_text"):
                extra += f"；仍需关注：{step['warning_text']}"
            if step.get("issue_count"):
                extra += f"；另有 {step['issue_count']} 处异常：{step.get('issue_text') or ''}"
            icon = "⚠" if extra else "✓"
            lines.append(
                f"   {icon} {tag} {step.get('task')} 完成（附注：{note}{extra}） {span}"
            )
        elif outcome == "skipped":
            reason = f" · {step.get('skip_text')}" if step.get("skip_text") else ""
            lines.append(f"   ⏭ {tag} {step.get('task')} 已跳过{reason} {span}")
        elif outcome == "partial":
            detail = str(
                step.get("warning_text") or "目标已达成，但路径未完全走完"
            ).removeprefix("部分完成：")
            lines.append(f"   ◐ {tag} {step.get('task')} 部分完成 · {detail} {span}")
        elif not step.get("ok", True) or outcome == "failed":
            reason = (
                f" · {step.get('issue_text')}"
                if step.get("issue_text")
                else " · 未走完就结束/中断"
            )
            lines.append(f"   ✗ {tag} {step.get('task')} 失败{reason} {span}")
        elif step.get("warning_text"):
            lines.append(
                f"   ⚠ {tag} {step.get('task')} 需关注 · {step.get('warning_text')} {span}"
            )
        elif step.get("issue_count"):
            lines.append(
                f"   ✓ {tag} {step.get('task')} 成功（含 {step.get('issue_count')} 处异常: "
                f"{step.get('issue_text')}） {span}"
            )
        else:
            lines.append(f"   ✓ {tag} {step.get('task')} 成功 {span}")
    return lines


def _run_report_text(
    report: dict,
    *,
    compact: bool,
    visible_steps: list[dict] | None,
    drops: str,
    route_text: str,
) -> str:
    view = {**report, "_visible_steps": visible_steps}
    parts = ["\n".join(_flow_report_lines(view, include_step_warnings=compact))]
    if not compact and visible_steps:
        grouped: list[str] = []
        for flow in notification_flows(report):
            flow_steps = [
                step
                for step in visible_steps
                if step.get("flow_id") == flow.get("flow_id")
            ]
            if flow_steps:
                grouped.append(f"【{flow.get('label') or flow.get('flow_id')}】")
                grouped.extend(_report_step_lines(flow_steps))
        if grouped:
            parts.append("\n".join(grouped))
    if route_text:
        parts.append(route_text)
    if drops:
        parts.append(drops)
    return "\n\n".join(part for part in parts if part)


def _run_report_html(
    message: dict,
    report: dict,
    *,
    visible_steps: list[dict] | None,
    drops_text: str,
    route_text: str,
) -> str:
    """插件自有的 v2 HTML 视图：不假定宿主模板认识新字段。"""

    esc = escape
    visible_steps = visible_steps or []
    steps_by_flow: dict[str, list[dict]] = {}
    for step in visible_steps:
        steps_by_flow.setdefault(str(step.get("flow_id")), []).append(step)
    blocks: list[str] = []
    for flow in notification_flows(report):
        flow_id = str(flow.get("flow_id") or "")
        icon = _FLOW_ICONS.get(str(flow.get("status")), "•")
        flow_steps = steps_by_flow.get(flow_id, [])
        visible_warning_texts = {
            str(step.get("warning_text")).strip()
            for step in flow_steps
            if step.get("warning_text")
        }
        warnings = [
            str(w)
            for w in (flow.get("warnings") or [])
            if str(w) not in visible_warning_texts
        ]
        body = [
            f'<section class="flow"><h3>{esc(icon)} {esc(format_flow_result(flow))}</h3>'
        ]
        for warning in warnings:
            body.append(f'<p class="warn">⚠ {esc(warning)}</p>')
        for issue in flow.get("operational_issues") or []:
            body.append(f'<p class="note">运行提示：{esc(str(issue))}</p>')
        if flow_steps:
            body.append(
                "<table><thead><tr><th>步骤</th><th>任务</th><th>结果</th><th>经过</th></tr></thead><tbody>"
            )
            for step in flow_steps:
                outcome = str(step.get("outcome") or "")
                note = str(step.get("completion_note") or "").strip()
                if note and step.get("ok", True):
                    extra = ""
                    if step.get("warning_text"):
                        extra += f"；仍需关注：{step.get('warning_text')}"
                    if step.get("issue_count"):
                        extra += f"；另有 {step['issue_count']} 处异常：{step.get('issue_text') or ''}"
                    mark = "⚠ 需关注" if extra else "✓ 完成"
                    detail = f"附注：{note}{extra}"
                elif outcome == "failed" or not step.get("ok", True):
                    mark = "✗ 失败"
                    detail = str(step.get("issue_text") or "未走完就结束/中断")
                elif outcome == "partial":
                    mark = "◐ 部分完成"
                    detail = str(step.get("warning_text") or "路径未完全走完")
                elif outcome == "skipped":
                    mark = "⏭ 跳过"
                    detail = str(step.get("skip_text") or "")
                elif step.get("warning_text"):
                    mark = "⚠ 需关注"
                    detail = str(step.get("warning_text"))
                else:
                    mark = "✓ 成功"
                    detail = str(step.get("issue_text") or "")
                span = (
                    f"{step.get('start') or '—'} → {step.get('end') or '—'}"
                    f"（{_step_duration(step)}）"
                )
                body.append(
                    "<tr>"
                    f"<td>{esc(str(step.get('index', '?')))}/{esc(str(step.get('total', '?')))}</td>"
                    f"<td>{esc(str(step.get('task') or '未知任务'))}</td>"
                    f"<td>{esc(mark)}<br><small>{esc(detail)}</small></td>"
                    f"<td>{esc(span)}</td>"
                    "</tr>"
                )
            body.append("</tbody></table>")
        body.append("</section>")
        blocks.append("".join(body))
    extras = ""
    if route_text:
        extras += f'<section class="flow"><pre>{esc(route_text)}</pre></section>'
    if drops_text:
        extras += f'<section class="flow"><pre>{esc(drops_text)}</pre></section>'
    return (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "body{font-family:system-ui,'Microsoft YaHei',sans-serif;color:#222;line-height:1.55}"
        ".wrap{max-width:880px;margin:20px auto}.flow{border:1px solid #ddd;border-radius:8px;"
        "padding:12px 16px;margin:12px 0}h2,h3{margin:.35em 0}"
        "table{border-collapse:collapse;width:100%;font-size:14px}th,td{border-top:1px solid #eee;"
        "padding:6px 8px;text-align:left;vertical-align:top}.warn{color:#ad6800}.note{color:#666}"
        "pre{white-space:pre-wrap;margin:0;font-family:inherit}"
        "</style></head><body><div class='wrap'>"
        f"<h2>{esc(str(message.get('user_result') or ''))}</h2>"
        f"<p>账号：{esc(str(message.get('user_info') or ''))}<br>"
        f"开始时间：{esc(str(message.get('start_time') or ''))}<br>"
        f"结束时间：{esc(str(message.get('end_time') or ''))}</p>"
        + "".join(blocks)
        + extras
        + "</div></body></html>"
    )


def _legacy_completion_html(message: dict, steps: list[dict], drops_text: str) -> str:
    """旧版分步表出现“完成附注”时由插件自排 HTML，避免宿主旧模板误标成异常。"""

    detail = _render_one_dragon_steps(steps) + (
        f"\n\n{drops_text.strip()}" if drops_text else ""
    )
    esc = escape
    return (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "body{font-family:system-ui,'Microsoft YaHei',sans-serif;color:#222;line-height:1.6}"
        ".wrap{max-width:900px;margin:20px auto}pre{white-space:pre-wrap;font-family:inherit;"
        "background:#fafafa;border:1px solid #ddd;border-radius:8px;padding:14px}"
        "</style></head><body><div class='wrap'>"
        f"<h2>{esc(str(message.get('user_result') or ''))}</h2>"
        f"<p>账号：{esc(str(message.get('user_info') or ''))}<br>"
        f"开始时间：{esc(str(message.get('start_time') or ''))}<br>"
        f"结束时间：{esc(str(message.get('end_time') or ''))}</p>"
        f"<pre>{esc(detail)}</pre></div></body></html>"
    )


def build_statistics_payload(*, title: str, message: dict) -> NotifyPayload:
    """构造专项统计正文，投递由注入的通知服务负责。"""

    report = message.get("run_report")
    if isinstance(report, dict):
        header = user_statistics_text(message)
        visible_steps = (
            message["one_dragon_steps"] if "one_dragon_steps" in message else None
        )
        route_text = str(message.get("route_report_text") or "").strip()
        drops = report.get("drop_summary") or {}
        compact_drops = format_drop_report(drops, compact=True)
        full_drops = format_drop_report(drops, compact=False)
        compact = "\n\n".join(
            part
            for part in (
                header
                + "\n\n"
                + _run_report_text(
                    report,
                    compact=True,
                    visible_steps=visible_steps,
                    drops=compact_drops,
                    route_text=route_text,
                ),
            )
            if part
        )
        full = (
            header
            + "\n\n"
            + _run_report_text(
                report,
                compact=False,
                visible_steps=visible_steps,
                drops=full_drops,
                route_text=route_text,
            )
        )
        return NotifyPayload(
            title=title,
            text=full,
            html=_run_report_html(
                message,
                report,
                visible_steps=visible_steps,
                drops_text=full_drops,
                route_text=route_text,
            ),
            summary=NotificationSummary(text=compact),
        )

    steps = list(message.get("one_dragon_steps") or [])
    notices = _render_one_dragon_notices(steps)
    completion_notes = _render_completion_notes(steps)
    route_text = str(message.get("route_report_text") or "").strip()
    if notices or route_text:
        extra = "\n".join(part for part in (route_text, notices) if part)
        message = {**message, "user_result": f"{message['user_result']}\n{extra}"}
    # 简略渠道也必须带具体问题，不能只剩失败/警告数量。
    message_text = user_statistics_text(message)
    compact_text = (
        f"{message_text}\n{completion_notes}" if completion_notes else message_text
    )
    steps_text = "\n\n" + _render_one_dragon_steps(steps) if steps else ""
    # 掉落统计（BGI 奖励识别）：物品 + 数量两列，排在「一条龙分步执行」之后
    drops_text = (
        f"\n\n{drops}"
        if (drops := format_drop_statistics(message.get("drop_statistics")))
        else ""
    )
    # 完整版：4 字段 + 「一条龙分步执行」+ 掉落统计
    message_text_full = f"{message_text}{steps_text}{drops_text}"
    message_html = (
        _legacy_completion_html(message, steps, drops_text)
        if any(step.get("completion_note") for step in steps)
        else _notification_template.deferred_notification_template(
            "general_statistics.html", message
        )
    )

    return NotifyPayload(
        title=title,
        text=message_text_full,
        html=message_html,
        summary=NotificationSummary(text=compact_text),
    )
