"""三流程运行期辅助：账号私有账本、日切、结果摘要补全。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from bettergi_adapter.tools import flows
from bettergi_adapter.tools.flow_runtime import (
    FlowLedger,
    format_flow_results,
    game_day,
    missing_flow_results,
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
    assert ledger.is_activity_done("leyline_overflow", "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00", evening) is False
    key = ledger.mark_activity_done(
        "leyline_overflow",
        "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00",
        evening,
        detail={"claimed": 3},
    )
    assert ledger.is_activity_done("leyline_overflow", "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00", evening)
    # 同一天不同时间不再自动执行；04:00 后新自然日可以再次判断
    assert ledger.is_activity_done("leyline_overflow", "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00", evening + timedelta(hours=1))
    next_day = datetime(2026, 12, 27, 4, 0, tzinfo=CST)
    assert not ledger.is_activity_done("leyline_overflow", "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00", next_day)
    # 不同类型/不同场次/不同文件互不影响
    assert not ledger.is_activity_done("material_overflow", "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00", evening)
    assert not ledger.is_activity_done("leyline_overflow", "other-occurrence", evening)
    other = FlowLedger(tmp_path / "other.json")
    assert not other.is_activity_done("leyline_overflow", "2026-12-07T04:00:00+08:00/2026-12-14T03:59:59+08:00", evening)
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
    daily = flows.make_flow_result("daily", "partial", launches=1, reasons=["runner_exception"])
    free = flows.make_flow_result("free", "cancelled", launches=1)
    lines = format_flow_results([free, daily, skipped])
    assert lines[0].startswith("活动流程：跳过")
    assert "严格活动执行器未就绪" in lines[0] and "BGI 启动" not in lines[0]
    assert lines[1].startswith("日常流程：部分完成（BGI 启动 1 次）") and "执行器异常" in lines[1]
    assert lines[2].startswith("自由流程：已取消（BGI 启动 1 次）")
    full = missing_flow_results([daily])
    assert [x["flow"] for x in full] == ["activity", "daily", "free"]
    assert [x["status"] for x in full] == ["blocked", "partial", "blocked"]
    assert full[0]["reasons"] == ["runner_result_invalid"]
    assert full[1]["status"] == "partial"
