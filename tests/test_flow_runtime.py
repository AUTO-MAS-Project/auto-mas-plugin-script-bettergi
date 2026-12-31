"""流程运行期辅助：账号私有账本、日切、结果摘要补全。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from bettergi_adapter.tools import flows
from bettergi_adapter.tools.flow_runtime import (
    FlowLedger,
    activity_occurrence,
    format_flow_results,
    game_day,
    gate_activity_with_ledger,
    missing_flow_results,
    record_completed_activity,
    run_account_flows,
)

CST = timezone(timedelta(hours=8))


def test_game_day_resets_at_four_utc8():
    assert game_day(datetime(2026, 12, 27, 3, 59, 59, tzinfo=CST)) == "2026-12-26"
    assert game_day(datetime(2026, 12, 27, 4, 0, 0, tzinfo=CST)) == "2026-12-27"
    assert game_day(datetime(2026, 12, 26, 23, 0, tzinfo=timezone.utc)) == "2026-12-27"
    with pytest.raises(ValueError):
        FlowLedger.activity_key("bad", "x", datetime(2026, 12, 27, tzinfo=CST))


def test_ledger_roundtrip_daily_idempotency_and_private_file(tmp_path):
    path = tmp_path / "account-private" / "flow_runs.json"
    ledger = FlowLedger(path)
    evening = datetime(2026, 12, 26, 23, 0, tzinfo=CST)
    assert (
        ledger.is_activity_done(
            "leyline_overflow",
            "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00",
            evening,
        )
        is False
    )
    key = ledger.mark_activity_done(
        "leyline_overflow",
        "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00",
        evening,
        detail={"claimed": 3},
    )
    assert ledger.is_activity_done(
        "leyline_overflow",
        "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00",
        evening,
    )
    # 同一天不同时间不再自动执行；04:00 后新自然日可以再次判断
    assert ledger.is_activity_done(
        "leyline_overflow",
        "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00",
        evening + timedelta(hours=1),
    )
    next_day = datetime(2026, 12, 27, 4, 0, tzinfo=CST)
    assert not ledger.is_activity_done(
        "leyline_overflow",
        "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00",
        next_day,
    )
    # 不同类型/不同场次/不同文件互不影响
    assert not ledger.is_activity_done(
        "material_overflow",
        "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00",
        evening,
    )
    assert not ledger.is_activity_done("leyline_overflow", "other-occurrence", evening)
    other = FlowLedger(tmp_path / "other.json")
    assert not other.is_activity_done(
        "leyline_overflow",
        "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00",
        evening,
    )
    # 重新加载后仍在，detail 保留
    restored = FlowLedger(path)
    snap = restored.snapshot()
    assert snap["activity_completions"][key]["detail"] == {"claimed": 3}
    assert key in snap["activity_completions"]
    assert (tmp_path / "account-private" / "flow_runs.json").is_file()


def test_corrupt_or_version_unknown_ledger_is_empty_not_crash(tmp_path):
    path = tmp_path / "ledger.json"
    path.write_text("{not json", encoding="utf-8")
    assert FlowLedger(path).snapshot()["activity_completions"] == {}
    path.write_text('{"version":999,"activity_completions":{"k":{}}}', encoding="utf-8")
    assert FlowLedger(path).snapshot()["activity_completions"] == {}
    path.write_text("[]", encoding="utf-8")
    assert FlowLedger(path).snapshot()["activity_completions"] == {}


def test_prune_old_entries_and_invalid_kind(tmp_path):
    path = tmp_path / "ledger.json"
    ledger = FlowLedger(path)
    now = datetime(2026, 12, 27, 12, 0, tzinfo=CST)
    ledger.mark_activity_done("stygian_outbreak", "old", now - timedelta(days=60))
    recent_at = now - timedelta(days=2)
    ledger.mark_activity_done("stygian_outbreak", "recent", recent_at)
    # _prune 触发并只保留窗口内最近记录
    assert not ledger.is_activity_done("stygian_outbreak", "old", now)
    assert ledger.is_activity_done("stygian_outbreak", "recent", recent_at)
    with pytest.raises(ValueError):
        ledger.mark_activity_done("not_an_activity", "x", now)
    with pytest.raises(ValueError):
        ledger.mark_activity_done("stygian_outbreak", "  ", now)


def test_format_order_reasons_and_missing_results():
    skipped = flows.make_flow_result(
        "activity", "skipped", reasons=["activity_executor_unavailable"]
    )
    free_before = flows.make_flow_result("free_before", "completed", launches=1)
    daily = flows.make_flow_result(
        "daily", "partial", launches=1, reasons=["runner_exception"]
    )
    free = flows.make_flow_result("free", "cancelled", launches=1)
    lines = format_flow_results([free, daily, skipped, free_before])
    assert lines[0].startswith("活动流程：跳过")
    assert "严格活动执行器未就绪" in lines[0] and "BGI 启动" not in lines[0]
    assert lines[1].startswith("自由流程（日常前）：完成（BGI 启动 1 次）")
    assert (
        lines[2].startswith("日常流程：部分完成（BGI 启动 1 次）")
        and "执行器异常" in lines[2]
    )
    assert lines[3].startswith("自由流程（日常后）：已取消（BGI 启动 1 次）")
    full = missing_flow_results([daily])
    assert [x["flow"] for x in full] == ["activity", "free_before", "daily", "free"]
    assert [x["status"] for x in full] == ["blocked", "blocked", "partial", "blocked"]
    assert full[0]["reasons"] == ["runner_result_invalid"]
    assert full[1]["reasons"] == ["runner_result_invalid"]
    assert full[2]["status"] == "partial"


def test_ledger_gates_only_activity_and_records_only_explicit_completion(tmp_path):
    now = datetime(2026, 12, 27, 12, 0, tzinfo=CST)
    cfg = flows.default_flow_config()
    cfg["activity"]["tasks"]["stygian_outbreak"]["enabled"] = True
    sty = {
        "name": "「幽境危战」紊乱地脉挑战",
        "startTime": "2026-12-23T10:00:00",
        "endTime": "2027-01-26T03:59:59",
    }
    snap = {"enabled": True, "status": "ready", "activities": [sty]}
    caps = {"activity_only_resin_plan": True, "requires_known_event_claims": True}
    plan = flows.build_run_plan(cfg, snap, now, caps)
    assert plan["flows"]["activity"]["action"] == "run"
    occurrence = activity_occurrence(plan["flows"]["activity"])
    assert occurrence == "2026-12-23T10:00:00+08:00~2027-01-02T04:00:00+08:00"
    ledger = FlowLedger(tmp_path / "private-ledger.json")

    # 未完成时计划原样（仅补 ledgerOccurrence），不改入参
    first = gate_activity_with_ledger(plan, ledger, now)
    assert first["flows"]["activity"]["action"] == "run"
    assert first["flows"]["activity"]["ledgerOccurrence"] == occurrence
    assert first["normalBgiLaunches"] == 2  # 活动 + 默认日常
    assert "ledgerOccurrence" not in plan["flows"]["activity"]

    # 只有显式 completed 才记账；skipped/partial/failed 都不记
    for status in ("skipped", "partial", "failed", "cancelled", "blocked"):
        r = flows.make_flow_result("activity", status, launches=1)
        assert record_completed_activity(first, [r], ledger, now) is False
    assert ledger.snapshot()["activity_completions"] == {}
    done = flows.make_flow_result(
        "activity", "completed", engine="native_resin_plan_activity_only", launches=1
    )
    assert record_completed_activity(first, [done], ledger, now) is True
    # 不重复记账
    assert record_completed_activity(first, [done], ledger, now) is False

    # 同一天已完成后只跳过活动，日常照跑；正常启动数减到只算日常
    second = gate_activity_with_ledger(plan, ledger, now + timedelta(hours=1))
    assert second["flows"]["activity"]["action"] == "skip"
    assert second["flows"]["activity"]["reason"] == "activity_already_completed_today"
    assert second["flows"]["daily"]["action"] == "run"
    assert second["flows"]["free"]["action"] == "skip"
    assert second["normalBgiLaunches"] == 1
    # 次日04:00后重新允许判断，账本不永久禁用
    next_day = gate_activity_with_ledger(
        plan, ledger, datetime(2026, 12, 28, 4, 0, tzinfo=CST)
    )
    assert next_day["flows"]["activity"]["action"] == "run"
    # 计划里没有实际 run（活动原本就跳过）时，即便传入 completed 也不记
    skipped_plan = flows.build_run_plan(cfg, snap, now, None)
    assert (
        record_completed_activity(
            skipped_plan, [done], FlowLedger(tmp_path / "other.json"), now
        )
        is False
    )


async def test_account_flow_coordinator_ledger_idempotency_and_failure_isolation(
    tmp_path,
):
    now = datetime(2026, 12, 27, 12, 0, tzinfo=CST)
    cfg = flows.default_flow_config()
    cfg["activity"]["tasks"]["stygian_outbreak"]["enabled"] = True
    cfg["freeBefore"]["enabled"] = True
    cfg["freeBefore"]["items"] = [
        {"kind": "pathing", "name": "日常前路线", "enabled": True}
    ]
    cfg["free"]["enabled"] = True
    cfg["free"]["items"] = [{"kind": "scriptgroup", "name": "我的组", "enabled": True}]
    snap = {
        "enabled": True,
        "status": "ready",
        "activities": [
            {
                "name": "「幽境危战」紊乱地脉挑战",
                "startTime": "2026-12-23T10:00:00",
                "endTime": "2027-01-26T03:59:59",
            }
        ],
    }
    caps = {"activity_only_resin_plan": True, "requires_known_event_claims": True}
    ledger = FlowLedger(tmp_path / "private-ledger.json")
    calls: list[str] = []

    async def activity(entry):
        calls.append("activity")
        assert entry["activityKind"] == "stygian_outbreak"
        return flows.make_flow_result(
            "activity", "completed", engine=entry["engine"], launches=1
        )

    async def daily(entry):
        calls.append("daily")
        return flows.make_flow_result(
            "daily", "completed", engine=entry["engine"], launches=1
        )

    async def free(entry):
        calls.append("free")
        assert [x["name"] for x in entry["items"]] == ["我的组"]
        return flows.make_flow_result(
            "free", "completed", engine=entry["engine"], launches=1
        )

    async def free_before(entry):
        calls.append("free_before")
        assert [x["name"] for x in entry["items"]] == ["日常前路线"]
        return flows.make_flow_result(
            "free_before", "completed", engine=entry["engine"], launches=1
        )

    runners = {
        "activity": activity,
        "free_before": free_before,
        "daily": daily,
        "free": free,
    }
    first = await run_account_flows(
        cfg, ledger=ledger, runners=runners, now=now, snapshot=snap, capabilities=caps
    )
    assert calls == ["activity", "free_before", "daily", "free"]
    assert [r["status"] for r in first["results"]] == ["completed"] * 4
    assert first["status"] == "completed"
    assert first["normalBgiLaunches"] == 4
    assert first["activityRecorded"] is True
    assert len(ledger.snapshot()["activity_completions"]) == 1
    assert first["lines"][0].startswith("活动流程：完成（BGI 启动 1 次）")

    # 同一天第二次调度：活动不调用引擎，由账本跳过；两段自由与日常继续
    calls.clear()
    second = await run_account_flows(
        cfg,
        ledger=ledger,
        runners=runners,
        now=now + timedelta(hours=2),
        snapshot=snap,
        capabilities=caps,
    )
    assert calls == ["free_before", "daily", "free"]
    assert second["plan"]["flows"]["activity"]["action"] == "skip"
    assert (
        second["plan"]["flows"]["activity"]["reason"]
        == "activity_already_completed_today"
    )
    assert [r["status"] for r in second["results"]] == [
        "skipped",
        "completed",
        "completed",
        "completed",
    ]
    assert second["normalBgiLaunches"] == 3
    assert second["activityRecorded"] is False
    assert len(ledger.snapshot()["activity_completions"]) == 1

    # 结构上可运行但引擎异常：日常失败，自由仍执行；不写活动完成
    ledger2 = FlowLedger(tmp_path / "other-account.json")
    calls.clear()

    async def daily_boom(entry):
        calls.append("daily")
        raise RuntimeError("模拟引擎异常")

    third = await run_account_flows(
        cfg,
        ledger=ledger2,
        runners={
            "activity": activity,
            "free_before": free_before,
            "daily": daily_boom,
            "free": free,
        },
        now=now,
        snapshot=snap,
        capabilities=caps,
    )
    assert calls == ["activity", "free_before", "daily", "free"]
    assert [r["status"] for r in third["results"]] == [
        "completed",
        "completed",
        "failed",
        "completed",
    ]
    assert third["results"][2]["resource_possible"] is True
    assert third["status"] == "partial"
    # 异常 runner 的结果不虚报已确认启动次数；只统计其余三个确有结果报告的流程
    assert third["normalBgiLaunches"] == 3
    # 活动已完成仍记一次；整个账号部分失败不等于抹掉已完成事实
    assert third["activityRecorded"] is True
    assert third["lines"][2].startswith("日常流程：失败")

    # 原生能力缺席：即使日历命中也不调用 activity；不会写完成账本
    ledger3 = FlowLedger(tmp_path / "third-account.json")
    calls.clear()
    fourth = await run_account_flows(
        cfg, ledger=ledger3, runners=runners, now=now, snapshot=snap, capabilities=None
    )
    assert calls == ["free_before", "daily", "free"]
    assert (
        fourth["plan"]["flows"]["activity"]["reason"] == "activity_executor_unavailable"
    )
    assert fourth["results"][0]["status"] == "skipped"
    assert fourth["results"][1]["status"] == "completed"
    assert ledger3.snapshot()["activity_completions"] == {}


async def test_account_flow_coordinator_cancel_before_start_and_skip_only(tmp_path):
    now = datetime(2026, 12, 27, 12, 0, tzinfo=CST)
    ledger = FlowLedger(tmp_path / "ledger.json")
    cfg = flows.default_flow_config()
    called = False

    async def never(entry):
        nonlocal called
        called = True
        return flows.make_flow_result("daily", "completed", launches=1)

    result = await run_account_flows(
        cfg, ledger=ledger, runners={"daily": never}, now=now, is_cancelled=lambda: True
    )
    assert called is False
    assert result["status"] == "cancelled"
    assert [r["status"] for r in result["results"]] == [
        "cancelled",
        "blocked",
        "blocked",
        "blocked",
    ]
    assert result["normalBgiLaunches"] == 0

    cfg["daily"]["enabled"] = False
    result = await run_account_flows(cfg, ledger=ledger, runners={}, now=now)
    assert result["status"] == "skipped"
    assert all(r["status"] == "skipped" for r in result["results"])
    assert result["normalBgiLaunches"] == 0
    assert result["activityRecorded"] is False


async def test_hard_deadline_cancellation_propagates_as_timeout(tmp_path):
    """硬时限触发的 CancelledError 不能被状态机吞成“用户取消”的正常返回。"""

    cfg = flows.default_flow_config()
    ledger = FlowLedger(tmp_path / "ledger.json")
    now = datetime(2026, 12, 27, 12, 0, tzinfo=CST)

    async def slow_daily(entry):
        await asyncio.sleep(30)
        return flows.make_flow_result("daily", "completed", launches=1)

    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.05):
            await run_account_flows(
                cfg,
                ledger=ledger,
                runners={"daily": slow_daily},
                now=now,
            )


async def test_hard_cancel_keeps_completed_flows_before_propagating(tmp_path):
    cfg = flows.default_flow_config()
    cfg["free"]["enabled"] = True
    cfg["free"]["items"] = [
        {"uid": 7, "kind": "scriptgroup", "name": "我的组", "enabled": True}
    ]
    ledger = FlowLedger(tmp_path / "ledger.json")
    now = datetime(2026, 12, 27, 12, 0, tzinfo=CST)
    started = asyncio.Event()
    captured: list[dict] = []

    async def daily(entry):
        return flows.make_flow_result(
            "daily", "completed", engine="native_daily_container", launches=1
        )

    async def slow_free(entry):
        started.set()
        await asyncio.sleep(60)

    task = asyncio.create_task(
        run_account_flows(
            cfg,
            ledger=ledger,
            runners={"daily": daily, "free": slow_free},
            now=now,
            on_cancel=captured.append,
        )
    )
    await asyncio.wait_for(started.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(captured) == 1
    summary = captured[0]
    statuses = {item["flow"]: item["status"] for item in summary["results"]}
    assert statuses["daily"] == "completed"
    assert statuses["free"] == "cancelled"
    assert summary["normalBgiLaunches"] == 1
