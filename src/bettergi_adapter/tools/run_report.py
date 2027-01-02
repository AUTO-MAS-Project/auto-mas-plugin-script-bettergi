"""三流程 v2 的结构化运行报告。

本模块只做纯投影：执行器已经给出 ``FlowResult`` 与各流程尝试绑定的证据，
这里按固定流程顺序汇总给通知与历史快照。它不启动引擎、不读取日志文件，
也不根据渲染后的步骤反推流程成败。
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Iterable, Mapping, Sequence

from .drop_statistics import summarize_drops
from .flow_runtime import aggregate_account_status, format_flow_result
from .flows import FLOW_LABELS, FLOW_ORDER, make_flow_result

REPORT_VERSION = 1


def attempt_key(flow_id: str, number: int) -> str:
    return f"{flow_id}:{number}"


def _step_outcome(step: Mapping[str, Any]) -> str:
    explicit = str(step.get("outcome") or "")
    if explicit in {"success", "partial", "failed", "skipped", "uncertain"}:
        return explicit
    if step.get("skipped"):
        return "skipped"
    if not step.get("ok", True):
        return "failed"
    if step.get("warning_text") and step.get("project_kind") == "pathing":
        return "partial"
    return "success"


def canonicalize_steps(
    flow_id: str,
    attempt_id: str,
    steps: Iterable[Mapping[str, Any]] | None,
    *,
    task_descriptors: Sequence[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """给解析器步骤补充只属于本次流程尝试的稳定身份与统一状态。"""

    native_count = 0
    result: list[dict[str, Any]] = []
    for ordinal, raw in enumerate(steps or (), 1):
        if not isinstance(raw, Mapping):
            continue
        step = deepcopy(dict(raw))
        source = str(step.get("report_source") or "")
        if not source:
            if step.get("project_kind"):
                source = "bgi_project"
            elif step.get("instance_uid"):
                source = "mas_marker"
            else:
                # 调用方已准备的结构化步骤（例如离线纯投影）保留其权威名称。
                source = "prepared"
        step["report_source"] = source
        # 过程日志兜底出来的名字永远不能冒充配置里的权威任务名。
        if source == "native_container":
            native_count += 1
            provenance = str(step.get("name_provenance") or "")
            if provenance not in {"config", "marker"}:
                provenance = "unnamed"
                if not str(step.get("task") or "").strip():
                    index, total = step.get("index"), step.get("total")
                    step["task"] = f"未确认任务（进度 {index}/{total}）"
                else:
                    # 保留日志解析出的时间/异常证据，但明确它不是可信任务名。
                    step["observed_text"] = str(step.get("task") or "")
                    step["task"] = (
                        f"未确认任务（进度 {step.get('index')}/{step.get('total')}）"
                    )
            step["name_provenance"] = provenance
        elif source == "prepared":
            step["name_provenance"] = str(step.get("name_provenance") or "config")
        elif source == "mas_marker":
            step["name_provenance"] = "marker"
        else:
            step["name_provenance"] = "marker"

        uid = str(step.get("instance_uid") or step.get("uid") or "").strip()
        name = str(step.get("task") or "未知任务").strip()
        # attempt_id 已含流程和轮次；稳定键不采用本次物化随机生成的临时 UUID。
        identity = uid or name.casefold() or "unknown"
        step["flow_id"] = flow_id
        step["attempt_id"] = attempt_id
        step["step_key"] = f"{attempt_id}:{ordinal}:{identity}"
        step["outcome"] = _step_outcome(step)
        attention = step_attention_reasons(step)
        if attention:
            step["attention_reasons"] = attention
            step["warning_text"] = "；".join(attention)
        hints = step_process_hints(step)
        if hints:
            step["process_hints"] = hints
        step.setdefault("instance_uid", uid)
        step.setdefault("start", "")
        step.setdefault("end", "")
        step.setdefault("issue_count", 0)
        step.setdefault("issue_text", "")
        result.append(step)
    return result


def step_warning_messages(steps: Iterable[Mapping[str, Any]]) -> list[str]:
    """步骤级需关注原因（去重、保序）；过程提示不属于此列。"""

    out: list[str] = []
    for step in steps:
        for text in step_attention_reasons(step):
            if text not in out:
                out.append(text)
    return out


def step_attention_reasons(step: Mapping[str, Any]) -> list[str]:
    """读取不计失败、但需要用户关注的步骤原因；兼容只有 warning_text 的旧数据。"""

    raw = step.get("attention_reasons")
    if isinstance(raw, list):
        reasons = [str(item).strip() for item in raw if str(item).strip()]
        if reasons:
            return list(dict.fromkeys(reasons))
    text = str(step.get("warning_text") or "").strip()
    return [text] if text else []


def step_attention_tokens(step: Mapping[str, Any]) -> set[str]:
    """报告去重标识：逐项原因及旧数据拼接后的展示文本。"""

    tokens = set(step_attention_reasons(step))
    text = str(step.get("warning_text") or "").strip()
    if text:
        tokens.add(text)
    return tokens


def step_process_hints(step: Mapping[str, Any]) -> list[str]:
    """读取仅用于诊断的普通 WRN 过程提示。"""

    raw = step.get("process_hints")
    if not isinstance(raw, list):
        return []
    return list(dict.fromkeys(str(item).strip() for item in raw if str(item).strip()))


def build_attention_summary(
    steps: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """构造每条历史记录可独立展开的轻量提示摘要，不依赖完整日志二次解析。"""

    attention: list[dict[str, Any]] = []
    hints: list[dict[str, Any]] = []
    hint_count = 0
    for step in steps:
        identity = {
            "index": step.get("index"),
            "task": str(step.get("task") or "未知任务"),
            "flow_id": str(step.get("flow_id") or ""),
        }
        reasons = step_attention_reasons(step)
        if reasons:
            attention.append({**identity, "reasons": reasons})
        process_hints = step_process_hints(step)
        if process_hints:
            hints.append({**identity, "hints": process_hints})
            hint_count += len(process_hints)
    return {
        "version": 1,
        "attention_steps": attention,
        "attention_steps_count": len(attention),
        "process_hint_steps": hints,
        "process_hint_count": hint_count,
    }


def _flow_report(
    result: Mapping[str, Any],
    *,
    evidence: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    flow = str(result.get("flow") or "")
    if flow not in FLOW_LABELS:
        raise ValueError(f"未知流程：{flow}")
    attempts: list[dict[str, Any]] = []
    if evidence:
        for item in evidence:
            attempts.append(
                {
                    "attempt_id": str(item.get("attempt_id") or ""),
                    "log_ref": str(item.get("log_ref") or ""),
                    "steps": deepcopy(list(item.get("steps") or [])),
                    "routes": deepcopy(list(item.get("routes") or [])),
                    "drop_events": deepcopy(list(item.get("drop_events") or [])),
                    "drop_diagnostics": deepcopy(
                        dict(item.get("drop_diagnostics") or {})
                    ),
                }
            )
    elif result.get("steps"):
        attempts.append(
            {
                "attempt_id": str(result.get("attempt_id") or f"{flow}:1"),
                "log_ref": "",
                "steps": deepcopy(list(result.get("steps") or [])),
                "routes": [],
                "drop_events": [],
                "drop_diagnostics": {},
            }
        )
    warnings = list(dict.fromkeys(str(x) for x in result.get("warnings") or []))
    operational_issues = list(
        dict.fromkeys(str(x) for x in result.get("operational_issues") or [])
    )
    # 新调用方传逐项原因，旧调用方可能传拼接后的 warning_text；后者若包含多项原因，
    # 只是同一步的兼容投影，不能作为额外流程警告保留。单项拼接文本与逐项原因相同，不冲突。
    individual_reasons = {
        reason
        for attempt in attempts
        for step in attempt["steps"]
        for reason in step_attention_reasons(step)
    }
    combined_reasons = {
        str(step.get("warning_text") or "").strip()
        for attempt in attempts
        for step in attempt["steps"]
        if len(step_attention_reasons(step)) > 1
    }
    warnings = [
        warning
        for warning in warnings
        if warning not in combined_reasons or warning in individual_reasons
    ]
    # 取消/超时可能由状态机合成没有 warnings 的 FlowResult；真正的步骤警告
    # 已经随日志证据保存，投影时并入流程级原因，展示层隐藏路线也仍有原因可读。
    for attempt in attempts:
        for warning in step_warning_messages(attempt["steps"]):
            if warning not in warnings:
                warnings.append(warning)
    return {
        "flow_id": flow,
        # 兼容现有纯摘要函数/旧视图对 flow 字段的读取。
        "flow": flow,
        "label": FLOW_LABELS[flow],
        "status": str(result.get("status") or "failed"),
        "engine": str(result.get("engine") or ""),
        "launches": int(result.get("launches") or 0),
        "resource_possible": bool(result.get("resource_possible", False)),
        "reasons": list(dict.fromkeys(str(x) for x in result.get("reasons") or [])),
        "warnings": warnings,
        "operational_issues": operational_issues,
        "attempts": attempts,
    }


def build_run_report(
    results: Sequence[Mapping[str, Any]],
    *,
    evidence: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    terminal: Mapping[str, Any] | None = None,
    account: str = "",
    started_at: str = "",
    ended_at: str = "",
    drop_statistics_enabled: bool = False,
) -> dict[str, Any]:
    """把本次账号运行的 FlowResult 与账号边界终态投影成可序列化报告。"""

    by_flow = {
        str(result.get("flow")): result
        for result in results
        if isinstance(result, Mapping)
    }
    evidence = evidence or {}
    terminal_state = deepcopy(dict(terminal)) if terminal else None
    if terminal_state is not None:
        # 超时/前置阻断由账号边界判定：三流程尚未启动时也必须有明确的阻断结果，
        # 不能把空 results 聚合成“全部正常跳过”。已经完成的流程结果原样保留。
        reason = str(terminal_state.get("reason") or "account_aborted")
        for flow in FLOW_ORDER:
            if flow not in by_flow:
                by_flow[flow] = make_flow_result(flow, "blocked", reasons=[reason])
    flows = [
        _flow_report(by_flow[flow], evidence=list(evidence.get(flow) or []))
        for flow in FLOW_ORDER
        if flow in by_flow
    ]
    if terminal_state is not None:
        reason = str(terminal_state.get("reason") or "account_aborted")
        for flow in flows:
            if flow["status"] == "cancelled" or "cancelled" in flow["reasons"]:
                # 当前中断流程及状态机为其后未启动流程补的 cancelled/blocked
                # 都是账号边界终态的派生结果，统一归因到真实原因，不能显示成
                # 用户主动取消；独立完成/失败的结果与其他原因保持不动。
                if flow["status"] == "cancelled":
                    flow["status"] = "blocked"
                flow["reasons"] = list(
                    dict.fromkeys(
                        reason if item == "cancelled" else item
                        for item in flow["reasons"]
                    )
                )
                if reason not in flow["reasons"]:
                    flow["reasons"].append(reason)
        status = str(terminal_state.get("status") or "failed")
    else:
        # 状态机本应已补齐三个流程；直接调用本函数时仍保持固定顺序且不臆造缺项。
        status = aggregate_account_status(flows)
    all_steps = [
        step
        for flow in flows
        for attempt in flow["attempts"]
        for step in attempt["steps"]
    ]
    all_events = [
        event
        for flow in flows
        for attempt in flow["attempts"]
        for event in attempt["drop_events"]
    ]
    all_drop_diag: list[dict[str, Any]] = []
    for flow in flows:
        for attempt in flow["attempts"]:
            diag = attempt.pop("drop_diagnostics", {})
            if diag:
                entry = {"flow_id": flow["flow_id"], **diag}
                all_drop_diag.append(entry)
    drops = summarize_drops(
        all_events,
        enabled=drop_statistics_enabled,
        steps=all_steps,
        diagnostics=all_drop_diag,
    )
    failed_steps = sum(1 for step in all_steps if step.get("outcome") == "failed")
    warning_steps = sum(
        1
        for step in all_steps
        if step.get("outcome") != "failed" and step.get("warning_text")
    )
    step_warning_tokens = set().union(
        *(step_attention_tokens(step) for step in all_steps)
    )
    flow_warnings = sum(
        1
        for flow in flows
        for warning in flow["warnings"]
        if warning not in step_warning_tokens
    )
    process_hints = sum(len(step_process_hints(step)) for step in all_steps)
    operational_issues = sum(
        len(flow.get("operational_issues") or []) for flow in flows
    )
    return {
        "version": REPORT_VERSION,
        "account": account,
        "started_at": started_at,
        "ended_at": ended_at,
        "status": status,
        "flows": flows,
        "terminal": terminal_state,
        # 仅统计非失败层面的告警；失败步骤、过程提示、运行操作问题各有独立计数。
        "warnings_count": warning_steps + flow_warnings,
        "failed_steps_count": failed_steps,
        "warning_steps_count": warning_steps,
        "attention_steps_count": warning_steps,
        "process_hint_count": process_hints,
        "operational_issue_count": operational_issues,
        "drop_summary": drops,
    }


def report_for_snapshot(report: Mapping[str, Any]) -> dict[str, Any]:
    """只保留可 JSON 保存的公开报告字段，不携带日志对象或路线目录。"""

    return deepcopy(dict(report))


# 这些跳过原因表示流程根本没有开启，或开启后没有任何可执行任务/活动。
# 它们留在 RunReport/历史快照里供排障，但属于通知里的无效信息，不参与展示。
# 注意不要吞掉需要解释的跳过：执行器未就绪、日程不可用、活动已完成、安全阻断等
# 仍必须出现在通知中，否则用户无法知道为什么该跑的活动没有跑。
_NON_INFORMATIVE_SKIP_REASONS = frozenset(
    {
        "flow_disabled",
        "no_runnable_steps",
        "no_runnable_items",
        "calendar_disabled",
        "no_active_activity",
        "task_disabled",
        "not_configured",
    }
)


def is_flow_visible(flow: Mapping[str, Any]) -> bool:
    """该流程是否应在通知中展示（不改写报告状态与历史快照）。"""

    if str(flow.get("status") or "") != "skipped":
        return True
    reasons = [str(reason) for reason in (flow.get("reasons") or []) if str(reason)]
    if not reasons:
        # 没有原因码的跳过无法证明是“没开/没任务”，保留以免丢失信息。
        return True
    return not all(reason in _NON_INFORMATIVE_SKIP_REASONS for reason in reasons)


def notification_flows(report: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """通知视图使用的流程列表；完整 RunReport 本身仍保留全部流程。"""

    return [
        flow
        for flow in report.get("flows") or []
        if isinstance(flow, Mapping) and is_flow_visible(flow)
    ]


def render_account_result(report: Mapping[str, Any]) -> tuple[str, str, int]:
    """返回 (账号结果文案, 标题图标, 需关注数)；标题与正文共用此投影。"""

    flows = notification_flows(report)
    status = str(report.get("status") or "")
    warning_count = int(report.get("warnings_count") or 0)
    bad = [
        flow
        for flow in flows
        if flow.get("status") in {"failed", "partial", "cancelled", "blocked"}
    ]
    terminal = report.get("terminal") or {}
    if status == "timeout" or terminal.get("kind") == "timeout":
        detail = str(terminal.get("message") or "账号运行总时限已到")
        return f"代理任务超时：{detail}", "✗", warning_count
    if status == "cancelled":
        text = "；".join(format_flow_result(flow) for flow in flows)
        return text or "代理任务已取消", "✗", warning_count
    if status == "skipped":
        return "本次未执行任何流程", "–", warning_count
    if status == "failed":
        if terminal.get("message"):
            return f"代理任务未执行：{terminal['message']}", "✗", warning_count
        return (
            "代理任务失败：" + "；".join(format_flow_result(f) for f in bad),
            "✗",
            warning_count,
        )
    if status == "partial" or bad:
        return (
            "代理流程部分完成：" + "；".join(format_flow_result(f) for f in flows),
            "⚠",
            warning_count,
        )
    if warning_count:
        return (
            f"代理流程完成（有警告：{int(report.get('failed_steps_count') or 0)} 个步骤失败，"
            f"{int(report.get('warning_steps_count') or 0)} 项需关注）",
            "⚠",
            warning_count,
        )
    return "代理任务全部完成", "√", 0
