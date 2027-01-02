"""三流程运行期的纯辅助：账号私有活动账本与人类可读流程摘要。

进程/文件物化由 FlowRunner 适配器负责；本模块不触碰 BetterGI 安装目录，也
不自行标记活动完成——只有引擎返回明确 completed 且资源安全时调用方才记账。
账本只是防 MAS 重复调度的第二道锁，不替代原生“仅活动双倍/未知次数不支付”。
"""

from __future__ import annotations

import asyncio
import json
import os
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .flows import (
    ACTIVITY_LABELS,
    FLOW_LABELS,
    FLOW_ORDER,
    FlowRunCancelled,
    aggregate_account_status,
    build_run_plan,
    execute_flow_plan,
    make_flow_result,
    total_normal_launches,
)

_UTC8 = timezone(timedelta(hours=8))
LEDGER_VERSION = 1
LEDGER_MAX_AGE_DAYS = 45

STATUS_LABELS = {
    "completed": "完成",
    "partial": "部分完成",
    "skipped": "跳过",
    "failed": "失败",
    "cancelled": "已取消",
    "blocked": "被阻断",
}

REASON_LABELS = {
    "flow_disabled": "流程已关闭",
    "calendar_disabled": "宿主活动日程未开启",
    "calendar_unavailable": "活动日程不可用或已过期",
    "calendar_window_unknown": "活动有效窗口无法确认（规则漂移），未执行",
    "no_active_activity": "当前没有可执行的活动",
    "activity_conflict": "同时命中多个活动，无法唯一选择，未执行",
    "task_disabled": "当前活动对应任务未开启",
    "not_configured": "当前活动对应任务未配置",
    "clock_invalid": "运行时钟无效",
    "activity_executor_unavailable": "BGI 原生严格活动执行器未就绪，安全跳过",
    "activity_executor_not_strict": "原生执行器不能保证仅活动/未知次数不支付，安全跳过",
    "activity_already_completed_today": "该活动今天已由本账号完成，自动调度不重复执行",
    "no_runnable_steps": "没有启用的可运行日常步骤",
    "no_runnable_items": "没有启用的自由流程项",
    "free_schedule_off_day": "配置组今日不在运行日，已按日期跳过",
    "cancelled": "用户取消",
    "runner_exception": "执行器异常",
    "runner_result_invalid": "执行器返回无效结果",
    "no_flow_runner": "流程执行器未注册",
    "missing_plan": "缺少流程计划",
    "engine_failed": "BetterGI 返回失败结果",
    "materialize_failed": "流程物化失败，未启动 BetterGI",
    "advanced_strategy_global_conflict": (
        "多套高级战斗策略对同一全局 AutoFight 设置要求不同，已安全跳过"
    ),
    "owner_cache_changed": "owner 缓存被意外改写，已中止",
    "bgi_stop_unconfirmed": "BetterGI 进程停止未确认，已保留回执并阻断后续流程",
    "cleanup_failed": "运行时回执恢复失败，已阻断后续流程",
    "account_time_limit": "账号运行达到总时限，已终止",
    "game_update_failed": "游戏更新未完成，三流程未开始",
    "account_switch_failed": "切换账号失败，三流程未开始",
}


def _game_day_date(now: datetime):
    if now.tzinfo is None:
        now = now.replace(tzinfo=_UTC8)
    local = now.astimezone(_UTC8)
    return (local - timedelta(hours=4)).date()


def game_day(now: datetime) -> str:
    """按原神国服的 04:00 日切返回自然日标签（仅供账本/展示）。"""

    return _game_day_date(now).isoformat()


def game_weekday(now: datetime | None = None) -> int:
    """当前游戏日对应的星期编号：1=周一 … 7=周日。

    与活动账本共用北京时间（UTC+8）04:00 日切；运行日判断必须使用同一口径。
    """

    if now is None:
        now = datetime.now(tz=_UTC8)
    return _game_day_date(now).isoweekday()


def _now_iso(now: datetime) -> str:
    if now.tzinfo is None:
        now = now.replace(tzinfo=_UTC8)
    return now.astimezone(_UTC8).isoformat()


class FlowLedger:
    """账号私有活动完成账本（JSON 原子写，shared 账号之间不共用文件）。"""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._data: dict[str, Any] = {
            "version": LEDGER_VERSION,
            "activity_completions": {},
        }
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, json.JSONDecodeError, UnicodeError):
            return
        if not isinstance(raw, dict) or raw.get("version") != LEDGER_VERSION:
            return
        entries = raw.get("activity_completions")
        if isinstance(entries, dict):
            self._data["activity_completions"] = {
                str(k): v for k, v in entries.items() if isinstance(v, dict)
            }

    def _prune(self, now: datetime) -> None:
        cutoff = now.astimezone(_UTC8) - timedelta(days=LEDGER_MAX_AGE_DAYS)
        kept = {}
        for key, entry in self._data["activity_completions"].items():
            try:
                when = datetime.fromisoformat(str(entry.get("recordedAt") or ""))
            except ValueError:
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=_UTC8)
            if when >= cutoff:
                kept[key] = entry
        self._data["activity_completions"] = kept

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + f".{os.getpid()}.tmp")
        tmp.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

    @staticmethod
    def activity_key(kind: str, occurrence: str, now: datetime) -> str:
        """一场活动在一个游戏自然日内至多自动完成一次。"""

        if kind not in ACTIVITY_LABELS:
            raise ValueError(f"未知活动类型：{kind}")
        return f"{kind}|{str(occurrence).strip()}|{game_day(now)}"

    def is_activity_done(self, kind: str, occurrence: str, now: datetime) -> bool:
        self._prune(now)
        return (
            self.activity_key(kind, occurrence, now)
            in self._data["activity_completions"]
        )

    def mark_activity_done(
        self,
        kind: str,
        occurrence: str,
        now: datetime,
        *,
        detail: Mapping[str, Any] | None = None,
    ) -> str:
        if kind not in ACTIVITY_LABELS:
            raise ValueError(f"未知活动类型：{kind}")
        if not str(occurrence).strip():
            raise ValueError("缺少活动场次标识")
        self._prune(now)
        key = self.activity_key(kind, occurrence, now)
        self._data["activity_completions"][key] = {
            "kind": kind,
            "occurrence": str(occurrence).strip(),
            "gameDay": game_day(now),
            "recordedAt": _now_iso(now),
            "detail": dict(detail or {}),
        }
        self._save()
        return key

    def snapshot(self) -> dict[str, Any]:
        return json.loads(json.dumps(self._data))


def format_flow_result(result: Mapping[str, Any]) -> str:
    flow = str(result.get("flow") or "")
    label = FLOW_LABELS.get(flow, flow)
    status = STATUS_LABELS.get(
        str(result.get("status") or ""), str(result.get("status") or "")
    )
    launches = int(result.get("launches") or 0)
    details = [
        REASON_LABELS.get(str(reason), str(reason))
        for reason in (result.get("reasons") or [])
    ]
    line = f"{label}：{status}"
    if launches:
        line += f"（BGI 启动 {launches} 次）"
    if details:
        line += " — " + "；".join(details)
    return line


def activity_occurrence(plan_entry: Mapping[str, Any]) -> str:
    """从活动计划的有效窗口诊断取出本场活动标识；没有唯一命中返回空串。"""

    kind = plan_entry.get("activityKind") or plan_entry.get("plannedActivityKind")
    if not kind:
        return ""
    for item in plan_entry.get("diagnostics") or []:
        if not isinstance(item, Mapping):
            continue
        if (
            item.get("kind") == kind
            and item.get("status") == "active"
            and item.get("effectiveStart")
            and item.get("effectiveEnd")
        ):
            return f"{item['effectiveStart']}~{item['effectiveEnd']}"
    return ""


def gate_activity_with_ledger(
    plan: Mapping[str, Any], ledger: FlowLedger, now: datetime
) -> dict[str, Any]:
    """在提交引擎前应用账号账本：今天同一场活动已完成则只跳过活动。

    返回新计划不修改入参。这里不能把账本当成支付安全，原生严格门控仍必须存在。
    """

    result = deepcopy(dict(plan))
    activity = (result.get("flows") or {}).get("activity")
    if not isinstance(activity, dict) or activity.get("action") != "run":
        return result
    kind = str(activity.get("activityKind") or "")
    occurrence = activity_occurrence(activity)
    if not kind or not occurrence:
        # 无法确定场次标识时不猜测，也不记账重复；交给下游原生能力继续门控。
        activity["ledgerOccurrence"] = ""
        return result
    activity["ledgerOccurrence"] = occurrence
    if ledger.is_activity_done(kind, occurrence, now):
        activity.update(
            {
                "action": "skip",
                "reason": "activity_already_completed_today",
                "plannedActivityKind": kind,
            }
        )
        result["normalBgiLaunches"] = max(
            0, int(result.get("normalBgiLaunches") or 0) - 1
        )
    return result


def record_completed_activity(
    plan: Mapping[str, Any],
    results: Sequence[Mapping[str, Any]],
    ledger: FlowLedger,
    now: datetime,
) -> bool:
    """仅当活动为计划内 run 且实际结果 completed 时记完成，返回是否新记账。"""

    activity_plan = (plan.get("flows") or {}).get("activity") or {}
    if activity_plan.get("action") != "run":
        return False
    kind = str(activity_plan.get("activityKind") or "")
    occurrence = str(
        activity_plan.get("ledgerOccurrence") or activity_occurrence(activity_plan)
    )
    if not kind or not occurrence:
        return False
    activity_result = next(
        (r for r in results if isinstance(r, Mapping) and r.get("flow") == "activity"),
        None,
    )
    if not activity_result or activity_result.get("status") != "completed":
        return False
    if ledger.is_activity_done(kind, occurrence, now):
        return False
    ledger.mark_activity_done(
        kind,
        occurrence,
        now,
        detail={
            "engine": activity_result.get("engine") or "",
            "resourcePossible": bool(activity_result.get("resource_possible")),
        },
    )
    return True


def format_flow_results(results: Sequence[Mapping[str, Any]]) -> list[str]:
    """按固定流程顺序汇总可推送日志行；不因调用方给乱序而改变展示顺序。"""

    by_flow = {str(r.get("flow")): r for r in results if isinstance(r, Mapping)}
    lines = []
    for flow in FLOW_ORDER:
        if flow in by_flow:
            lines.append(format_flow_result(by_flow[flow]))
    return lines


def missing_flow_results(results: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """补齐未报告流程为 blocked，避免汇总静默漏掉一段。"""

    complete: list[dict[str, Any]] = []
    for flow in FLOW_ORDER:
        existing = next(
            (r for r in results if isinstance(r, Mapping) and r.get("flow") == flow),
            None,
        )
        if existing is not None:
            complete.append(dict(existing))
        else:
            complete.append(
                make_flow_result(
                    flow,
                    "blocked",
                    reasons=["runner_result_invalid"],
                    operational_issues=["运行器没有报告此流程结果"],
                )
            )
    return complete


async def run_account_flows(
    flows_cfg: Mapping[str, Any],
    *,
    ledger: FlowLedger,
    runners: Mapping[str, Any],
    now: datetime,
    snapshot: Mapping[str, Any] | None = None,
    capabilities: Mapping[str, Any] | None = None,
    is_cancelled: Any = None,
    on_cancel: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """一次账号运行的三流程协调入口（引擎由 ``runners`` 注入）。

    串联已验证的纯部件：生成计划 → 账本门控 → 顺序执行 → 仅对明确完成记完成 →
    汇总。这样真实 FlowRunner 只需实现各引擎适配器/清理，不再重写状态规则；
    测试也可注入假引擎验证顺序、跳过、异常隔离与账本，不会启动真实 BGI。
    """

    raw_plan = build_run_plan(
        flows_cfg, snapshot=snapshot, now=now, capabilities=capabilities
    )
    plan = gate_activity_with_ledger(raw_plan, ledger, now)
    try:
        results = await execute_flow_plan(plan, runners, is_cancelled=is_cancelled)
    except FlowRunCancelled as exc:
        # 记录已完成流程后继续向上传播：外层 asyncio.timeout 需要把真正的
        # CancelledError 转成 TimeoutError，不能当作显式用户停止的正常汇总。
        partial = list(exc.results)
        reported = {str(r.get("flow")) for r in partial if isinstance(r, Mapping)}
        for flow in FLOW_ORDER:
            if flow not in reported:
                partial.append(make_flow_result(flow, "blocked", reasons=["cancelled"]))
        recorded = record_completed_activity(plan, partial, ledger, now)
        summary = {
            "plan": plan,
            "results": partial,
            "lines": format_flow_results(partial),
            "status": aggregate_account_status(partial),
            "normalBgiLaunches": total_normal_launches(partial),
            "activityRecorded": recorded,
        }
        if on_cancel is not None:
            try:
                on_cancel(summary)
            except Exception:  # noqa: BLE001 - 留痕失败不能阻止硬取消上抛
                pass
        # 必须抛出精确的 asyncio.CancelledError：asyncio.timeout.__aexit__ 用
        # ``exc_type is CancelledError`` 判定并转换为 TimeoutError，子类不会被识别。
        raise asyncio.CancelledError() from None
    recorded = record_completed_activity(plan, results, ledger, now)
    normalized = missing_flow_results(results)
    summary = format_flow_results(normalized)
    return {
        "plan": plan,
        "results": normalized,
        "lines": summary,
        "status": aggregate_account_status(normalized),
        "normalBgiLaunches": total_normal_launches(normalized),
        "activityRecorded": recorded,
    }
