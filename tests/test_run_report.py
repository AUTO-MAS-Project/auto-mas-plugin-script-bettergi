"""三流程 v2 报告：任务名、警告、掉落、路线与渲染的纯层回归。"""

from __future__ import annotations

import json

import pytest

from bettergi_adapter.report import build_statistics_payload
from bettergi_adapter.tools import drop_statistics as drops
from bettergi_adapter.tools import flows
from bettergi_adapter.tools import pathing_routes as routes
from bettergi_adapter.tools.one_dragon_report import (
    parse_execution_layer_report,
    parse_one_dragon_report,
)
from bettergi_adapter.tools.push_log import steps_to_push_log
from bettergi_adapter.tools.run_report import (
    build_run_report,
    canonicalize_steps,
    render_account_result,
    step_warning_messages,
)


def _header(time: str, logger: str = "TaskControl") -> str:
    return f"[{time}] [INF] [inst] BetterGenshinImpact.GameTask.{logger}"


def _native_log(count: int, total: int, *, warning: str = "") -> str:
    lines: list[str] = []
    for index in range(1, count + 1):
        lines.extend(
            [
                _header(f"12:00:{index * 2:02d}.000", "OneDragonTask"),
                f"一条龙任务执行: {index}/{total}",
                _header(f"12:00:{index * 2:02d}.500", "OneDragonTask"),
                '→ "任务结束"',
            ]
        )
    if warning:
        # 把警告放进最后一步内，验证它不会被收尾行洗掉。
        lines.insert(-1, warning)
    return "\n".join(lines)


def _descriptors() -> list[dict]:
    return [
        {"kind": "native", "name": "合成树脂"},
        {"kind": "embedded_group", "name": "MAS-临时组"},
        {"kind": "native", "name": "合成树脂"},
        {"kind": "native", "name": "领取邮件"},
        {"kind": "native", "name": "领取尘歌壶奖励"},
        {"kind": "native", "name": "领取每日奖励"},
    ]


def test_v2_task_names_use_materialized_descriptors_not_process_text():
    log = _native_log(5, 6, warning="奖励结果页未检测到退出按钮，已跳过本轮奖励识别")
    raw = parse_one_dragon_report(log, task_names=[], task_descriptors=_descriptors())
    assert raw is not None
    assert [s["task"] for s in raw] == [
        "合成树脂",
        "合成树脂",
        "领取邮件",
        "领取尘歌壶奖励",
        "领取每日奖励",
    ]
    assert all(s["name_provenance"] == "config" for s in raw)
    assert raw[-1]["reward_recognition_skipped"] is True
    assert "跳过本轮奖励识别" in raw[-1]["warning_text"]
    steps = canonicalize_steps("daily", "daily:1", raw)
    assert steps[-1]["outcome"] == "success"
    assert "跳过本轮奖励识别" in step_warning_messages(steps)[0]
    assert steps[-1]["flow_id"] == "daily"
    assert steps[-1]["attempt_id"] == "daily:1"
    assert len({s["step_key"] for s in steps}) == len(steps)


def test_v2_task_index_may_follow_task_order_but_only_for_native_slots():
    # 另一种已观察口径：x 是整个 TaskOrder 位置，自定义组不打印数字进度。
    lines: list[str] = []
    for x in (1, 3, 4, 5, 6):
        lines.extend(
            [
                _header("12:00:00.000", "OneDragonTask"),
                f"一条龙任务执行: {x}/6",
                _header("12:00:01.000", "OneDragonTask"),
                '→ "任务结束"',
            ]
        )
    raw = parse_one_dragon_report(
        "\n".join(lines), task_names=[], task_descriptors=_descriptors()
    )
    assert [s["task"] for s in raw] == [
        "合成树脂",
        "合成树脂",
        "领取邮件",
        "领取尘歌壶奖励",
        "领取每日奖励",
    ]


def test_unknown_counter_semantics_never_fall_back_to_process_text():
    lines = [
        _header("12:00:00.000", "TaskControl"),
        "一条龙任务执行: 9/9",
        "前往合成台",
        _header("12:00:01.000", "OneDragonTask"),
        '→ "任务结束"',
    ]
    raw = parse_one_dragon_report(
        "\n".join(lines), task_names=[], task_descriptors=_descriptors()
    )
    assert raw[0]["task"] == ""
    assert raw[0]["name_provenance"] == "unnamed"
    step = canonicalize_steps("daily", "daily:1", raw)[0]
    assert step["task"] == "未确认任务（进度 9/9）"
    assert "前往合成台" not in step["task"]


def test_generic_upstream_step_warning_is_diagnostic_hint_not_attention():
    log = "\n".join(
        [
            _header("12:00:00.000", "OneDragonTask"),
            "一条龙任务执行: 1/1",
            "[12:00:01.000] [WRN] [inst] BetterGenshinImpact.GameTask.SwitchPartyTask",
            "队伍列表暂时不可用，稍后自动重试",
            _header("12:00:02.000", "OneDragonTask"),
            '→ "任务结束"',
        ]
    )
    raw = parse_one_dragon_report(
        log,
        task_names=[],
        task_descriptors=[{"kind": "native", "name": "领取邮件"}],
    )
    assert raw[0]["task"] == "领取邮件"
    assert raw[0]["ok"] is True
    assert "warning_text" not in raw[0]
    assert raw[0]["process_hints"] == ["队伍列表暂时不可用，稍后自动重试"]
    step = canonicalize_steps("daily", "daily:1", raw)[0]
    assert step["outcome"] == "success"
    assert step["process_hints"] == ["队伍列表暂时不可用，稍后自动重试"]
    assert step_warning_messages([step]) == []
    result = flows.make_flow_result(
        "daily",
        "completed",
        attempt_id="daily:1",
        steps=[step],
    )
    report = build_run_report(
        [result], evidence={"daily": [{"attempt_id": "daily:1", "steps": [step]}]}
    )
    assert report["status"] == "completed"
    assert report["warnings_count"] == 0
    assert report["attention_steps_count"] == 0
    assert report["process_hint_count"] == 1
    assert report["operational_issue_count"] == 0


@pytest.mark.parametrize("level", ["WRN", "ERR"])
def test_resultive_step_hints_fail_instead_of_becoming_attention(level):
    """白名单信号可能意味着仗没打/队伍不可用，不能仅作警告把结果洗成完成。"""

    raw = parse_one_dragon_report(
        _one_native_result_log(
            "未找到队伍: 测试队，无法切换",
            task="自动秘境",
            logger="TaskControl",
            level=level,
        ),
        task_names=[],
        task_descriptors=[{"kind": "native", "name": "自动秘境"}],
    )
    step = raw[0]
    assert step["ok"] is False
    assert "未找到队伍" in step["issue_text"]
    assert "warning_text" not in step
    assert "attention_reasons" not in step

    step = canonicalize_steps("daily", "daily:1", raw)[0]
    assert step["outcome"] == "failed"
    result = flows.make_flow_result(
        "daily", "partial", attempt_id="daily:1", steps=[step]
    )
    report = build_run_report(
        [result], evidence={"daily": [{"attempt_id": "daily:1", "steps": [step]}]}
    )
    assert report["status"] == "partial"
    assert report["failed_steps_count"] == 1
    assert report["attention_steps_count"] == 0
    assert report["warnings_count"] == 0


def test_taskrunner_partial_is_attention_but_not_a_failed_step():
    raw = parse_one_dragon_report(
        _one_native_result_log(
            "自动秘境任务结果：Partial，只完成了前半段。",
            task="自动秘境",
            logger="TaskRunner",
        ),
        task_names=[],
        task_descriptors=[{"kind": "native", "name": "自动秘境"}],
    )
    step = canonicalize_steps("daily", "daily:1", raw)[0]
    assert step["ok"] is True
    assert step["outcome"] == "success"
    assert "任务结果：Partial" in step["warning_text"]
    assert step["attention_reasons"] == [raw[0]["warning_text"]]

    result = flows.make_flow_result(
        "daily",
        "completed",
        attempt_id="daily:1",
        steps=[step],
        warnings=step_warning_messages([step]),
    )
    report = build_run_report(
        [result], evidence={"daily": [{"attempt_id": "daily:1", "steps": [step]}]}
    )
    assert report["status"] == "completed"
    assert report["failed_steps_count"] == 0
    assert report["attention_steps_count"] == 1
    assert report["warnings_count"] == 1
    assert report["process_hint_count"] == 0


def test_operational_issues_do_not_count_as_attention_or_fail_completed_run():
    step = {"index": 1, "total": 1, "task": "自动秘境", "ok": True}
    result = flows.make_flow_result(
        "daily",
        "completed",
        attempt_id="daily:1",
        steps=[step],
        operational_issues=["步骤报告生成失败：RuntimeError: 模拟失败"],
    )
    report = build_run_report(
        [result], evidence={"daily": [{"attempt_id": "daily:1", "steps": [step]}]}
    )
    assert report["status"] == "completed"
    assert report["failed_steps_count"] == 0
    assert report["attention_steps_count"] == 0
    assert report["warnings_count"] == 0
    assert report["operational_issue_count"] == 1
    text, symbol, count = render_account_result(report)
    assert text == "代理任务全部完成"
    assert symbol == "√" and count == 0
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "测试账号",
            "start_time": "",
            "end_time": "",
            "user_result": text,
            "one_dragon_steps": [step],
            "run_report": report,
        },
    )
    assert "日常流程：完成" in payload.summary.text
    assert "运行提示：步骤报告生成失败" in payload.summary.text
    assert "需关注" not in payload.summary.text


def test_multi_reason_step_counts_once_and_each_reason_renders_once():
    first = "奖励退出按钮未识别"
    second = "奖励领取状态尚未确认"
    step = canonicalize_steps(
        "daily",
        "daily:1",
        [
            {
                "index": 1,
                "total": 1,
                "task": "领取每日奖励",
                "ok": True,
                "start": "12:00:00.000",
                "end": "12:00:01.000",
                "attention_reasons": [first, second],
                "warning_text": f"{first}；{second}",
            }
        ],
    )[0]
    result = flows.make_flow_result(
        "daily",
        "completed",
        attempt_id="daily:1",
        steps=[step],
        warnings=step_warning_messages([step]),
    )
    report = build_run_report(
        [result], evidence={"daily": [{"attempt_id": "daily:1", "steps": [step]}]}
    )
    assert report["status"] == "completed"
    assert report["failed_steps_count"] == 0
    assert report["attention_steps_count"] == 1
    assert report["warning_steps_count"] == 1
    assert report["warnings_count"] == 1
    assert report["flows"][0]["warnings"] == [first, second]

    # 旧调用方若把兼容拼接串也塞进 FlowResult.warnings，报告只保留逐项原因，不再多计。
    legacy_result = flows.make_flow_result(
        "daily",
        "completed",
        attempt_id="daily:1",
        steps=[step],
        warnings=[f"{first}；{second}"],
    )
    legacy_report = build_run_report(
        [legacy_result],
        evidence={"daily": [{"attempt_id": "daily:1", "steps": [step]}]},
    )
    assert legacy_report["warnings_count"] == 1
    assert legacy_report["flows"][0]["warnings"] == [first, second]

    text, symbol, count = render_account_result(report)
    assert symbol == "⚠" and count == 1
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "测试账号",
            "start_time": "",
            "end_time": "",
            "user_result": text,
            "one_dragon_steps": [step],
            "run_report": report,
        },
    )
    for surface in (payload.summary.text, payload.text, payload.html):
        assert surface.count(first) == 1
        assert surface.count(second) == 1


def test_node_details_carry_flow_but_legacy_steps_are_unchanged():
    canonical = canonicalize_steps(
        "daily", "daily:1", [{"task": "领取邮件", "ok": True, "start": "12:00:00"}]
    )
    assert steps_to_push_log(canonical)[0][1] == "✅ 成功: 【日常】领取邮件"
    legacy = [{"task": "领取邮件", "ok": True, "start": "12:00:00"}]
    assert steps_to_push_log(legacy)[0][1] == "✅ 成功: 领取邮件"


def _one_native_result_log(
    message: str,
    *,
    task: str = "自动首领讨伐",
    logger: str = "TaskRunner",
    level: str = "INF",
) -> str:
    return "\n".join(
        [
            _header("12:00:00.000", "OneDragonTask"),
            "一条龙任务执行: 1/1",
            f"[12:00:01.000] [{level}] [inst] BetterGenshinImpact.GameTask.{logger}",
            message,
            _header("12:00:02.000", "OneDragonTask"),
            '→ "任务结束"',
        ]
    )


def _parse_one_daily(message: str, *, task: str = "自动首领讨伐", **kwargs) -> dict:
    raw = parse_one_dragon_report(
        _one_native_result_log(message, task=task, **kwargs),
        task_names=[],
        task_descriptors=[{"kind": "native", "name": task}],
    )
    assert raw is not None and len(raw) == 1
    step = canonicalize_steps("daily", "daily:1", raw)[0]
    assert step["outcome"] == "success"
    assert step["ok"] is True
    assert step["issue_count"] == 0
    assert not step.get("warning_text")
    assert not step.get("skipped")
    assert not step.get("fatal")
    assert step["completion_reason"] == "resin_exhausted"
    assert step["resin_exhausted"] is True
    return step


def test_bgi_069_resin_exhausted_results_are_completed_with_reason_not_warning():
    skipped = _parse_one_daily("自动首领讨伐任务结果：Skipped，树脂不足，未开始领奖。")
    assert skipped["completion_note"] == "树脂不足，未开始领奖"

    partial = _parse_one_daily(
        "自动首领讨伐任务结果：Partial，首领讨伐流程已结束：领奖 1/3 次，树脂不足，提前结束。"
    )
    assert "树脂不足，提前结束" in partial["completion_note"]

    exhausted = _parse_one_daily(
        "自动秘境任务结果：Success，秘境流程已结束：领奖 2 次（原粹 40），树脂已用完。",
        task="自动秘境",
    )
    assert "树脂已用完" in exhausted["completion_note"]

    unverified = _parse_one_daily(
        "自动秘境任务结果：Unverified，秘境流程已结束：领奖 2/4 次，树脂不足，提前结束。",
        task="自动秘境",
    )
    assert "树脂不足，提前结束" in unverified["completion_note"]


def test_intermediate_resin_hint_is_not_a_warning_or_premature_completion():
    log = "\n".join(
        [
            _header("12:00:00.000", "OneDragonTask"),
            "一条龙任务执行: 1/1",
            "[12:00:01.000] [WRN] [inst] BetterGenshinImpact.GameTask.AutoDomainTask",
            "自动秘境：检测到树脂不足提示：补充原粹树脂",
            _header("12:00:02.000", "TaskRunner"),
            "自动秘境任务结果：Skipped，树脂不足，未开始领奖。",
            _header("12:00:03.000", "OneDragonTask"),
            '→ "任务结束"',
        ]
    )
    raw = parse_one_dragon_report(
        log,
        task_names=[],
        task_descriptors=[{"kind": "native", "name": "自动秘境"}],
    )
    step = canonicalize_steps("daily", "daily:1", raw)[0]
    assert step["completion_note"] == "树脂不足，未开始领奖"
    assert step["outcome"] == "success"
    assert not step.get("warning_text")
    assert step["issue_count"] == 0


def test_legacy_resin_errors_and_info_stops_are_normal_completion_notes():
    old_error = _parse_one_daily(
        "自动地脉花执行失败: 树脂耗尽，任务结束",
        task="自动地脉花",
        level="ERR",
    )
    assert "树脂耗尽" in old_error["completion_note"]

    boss_info = _parse_one_daily(
        "自动首领讨伐：原粹树脂不足或无法领取奖励，结束任务",
        logger="AutoBossTask",
    )
    assert (
        boss_info["completion_note"]
        == "自动首领讨伐：原粹树脂不足或无法领取奖励，结束任务"
    )

    specified = _parse_one_daily(
        "自动首领讨伐：指定讨伐次数模式未开启补充树脂，停止讨伐",
        logger="AutoBossTask",
    )
    assert "未开启补充树脂" in specified["completion_note"]

    refill = _parse_one_daily(
        "自动首领讨伐：补充树脂未成功，停止讨伐",
        logger="AutoBossTask",
    )
    assert refill["completion_note"] == "自动首领讨伐：补充树脂未成功，停止讨伐"

    craft = _parse_one_daily(
        "前往合成台任务结果：Unverified，无需合成浓缩树脂。",
        task="合成树脂",
        logger="TaskRunner",
    )
    assert craft["completion_note"] == "无需合成浓缩树脂"


def test_mas_resin_end_is_completion_without_issue_or_warning():
    steps = parse_execution_layer_report(
        "\n".join(
            [
                "MAS_STEP_BEGIN: uid-leyline 自动地脉花-测试",
                "MAS_STEP_RESIN_END: uid-leyline 自动地脉花-测试 树脂耗尽，任务结束",
                "MAS_PLAN_RESIN_END",
                "MAS_PLAN_DONE",
            ]
        )
    )
    assert steps is not None
    canonical = canonicalize_steps("daily", "daily:1", steps)[0]
    assert canonical["ok"] is True
    assert canonical["outcome"] == "success"
    assert canonical["issue_count"] == 0
    assert canonical["completion_note"] == "树脂耗尽，任务结束"
    assert canonical["completion_reason"] == "resin_exhausted"
    assert step_warning_messages([canonical]) == []


def test_non_resin_shortfall_or_other_errors_are_not_laundered_as_completion():
    raw_no_option = parse_one_dragon_report(
        _one_native_result_log(
            "自动秘境任务结果：Unverified，秘境流程已结束，未找到可用的树脂选项，提前结束。",
            task="自动秘境",
        ),
        task_names=[],
        task_descriptors=[{"kind": "native", "name": "自动秘境"}],
    )
    no_option = canonicalize_steps("daily", "daily:1", raw_no_option)[0]
    assert "completion_note" not in no_option
    assert no_option.get("warning_text")

    raw = parse_one_dragon_report(
        _one_native_result_log(
            "识别浓缩树脂数量失败: -1", task="合成树脂", level="ERR"
        ),
        task_names=[],
        task_descriptors=[{"kind": "native", "name": "合成树脂"}],
    )
    failed = canonicalize_steps("daily", "daily:1", raw)[0]
    assert failed["ok"] is False
    assert failed["outcome"] == "failed"
    assert "completion_note" not in failed

    raw_claim = parse_one_dragon_report(
        _one_native_result_log("领取奖励时发生未知错误", task="自动秘境", level="ERR"),
        task_names=[],
        task_descriptors=[{"kind": "native", "name": "自动秘境"}],
    )
    failed_claim = canonicalize_steps("daily", "daily:1", raw_claim)[0]
    assert failed_claim["ok"] is False
    assert "completion_note" not in failed_claim


def test_resin_completion_is_neutral_in_v2_text_summary_html_and_push():
    step = _parse_one_daily(
        "自动秘境任务结果：Unverified，秘境流程已结束：领奖 2/4 次，树脂不足，提前结束。",
        task="自动秘境",
    )
    result = flows.make_flow_result(
        "daily",
        "completed",
        attempt_id="daily:1",
        engine="native_daily_container",
        launches=1,
        steps=[step],
        warnings=step_warning_messages([step]),
    )
    report = build_run_report(
        [result],
        evidence={"daily": [{"attempt_id": "daily:1", "steps": [step]}]},
        drop_statistics_enabled=True,
    )
    assert report["status"] == "completed"
    assert report["warnings_count"] == 0
    assert report["drop_summary"]["applicable"] is False
    assert drops.format_drop_report(report["drop_summary"]) == ""

    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "测试账号",
            "start_time": report["started_at"],
            "end_time": report["ended_at"],
            "user_result": "代理任务全部完成",
            "one_dragon_steps": [step],
            "run_report": report,
        },
    )
    for text in (payload.summary.text, payload.text):
        assert "树脂不足，提前结束" in text
        assert "完成（附注：" in text
        assert "需关注" not in text
        assert "部分完成" not in text
    assert "✓ 完成" in payload.html
    assert "附注：秘境流程已结束" in payload.html
    assert "需关注" not in payload.html
    assert "部分完成" not in payload.html
    assert "⚠" not in payload.summary.text
    assert "日常流程：完成" in payload.summary.text
    node = steps_to_push_log([step])[0][1]
    assert node.startswith("✅ 成功:")
    assert "完成，附注：秘境流程已结束" in node
    assert "异常" not in node


def test_resin_completion_is_neutral_in_v1_summary_text_html_and_push():
    step = _parse_one_daily("自动首领讨伐任务结果：Skipped，树脂不足，未开始领奖。")
    legacy = dict(step)
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "测试账号",
            "start_time": "2026-12-28 12:00:00",
            "end_time": "2026-12-28 12:01:00",
            "user_result": "代理任务全部完成",
            "one_dragon_steps": [legacy],
        },
    )
    assert "自动首领讨伐 完成（附注：树脂不足，未开始领奖）" in payload.summary.text
    assert "完成（附注：树脂不足，未开始领奖）" in payload.text
    assert "完成（附注：树脂不足，未开始领奖）" in payload.html
    for text in (payload.summary.text, payload.text, payload.html):
        assert "需关注" not in text
        assert "已跳过" not in text
        assert "部分完成" not in text


def test_resin_note_does_not_hide_an_unrelated_warning():
    step = _parse_one_daily("自动首领讨伐任务结果：Skipped，树脂不足，未开始领奖。")
    step["warning_text"] = "奖励结果页未检测到退出按钮，已跳过本轮奖励识别"
    result = flows.make_flow_result(
        "daily",
        "completed",
        attempt_id="daily:1",
        steps=[step],
        warnings=step_warning_messages([step]),
    )
    report = build_run_report(
        [result], evidence={"daily": [{"attempt_id": "daily:1", "steps": [step]}]}
    )
    assert report["warning_steps_count"] == 1
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "测试账号",
            "start_time": "",
            "end_time": "",
            "user_result": "代理流程完成（有警告）",
            "one_dragon_steps": [step],
            "run_report": report,
        },
    )
    assert "完成（附注：树脂不足，未开始领奖；仍需关注：" in payload.text
    assert "跳过本轮奖励识别" in payload.text
    node = steps_to_push_log([step])[0][1]
    assert node.startswith("⚠ 异常:")
    assert "完成，附注：树脂不足" in node


def test_drop_events_keep_line_evidence_and_derive_all_views_once():
    raw_steps = [
        {
            "index": 1,
            "total": 1,
            "task": "自动秘境",
            "ok": True,
            "start": "12:00:00.000",
            "end": "12:01:00.000",
            "log_line": 1,
        }
    ]
    steps = canonicalize_steps("daily", "daily:1", raw_steps)
    lines = [
        "启动",
        _header("12:00:00.000"),
        '自动秘境：本轮奖励识别结果 "摩拉 x1000, 大英雄的经验 x5"',
        '自动秘境：本轮奖励识别结果 "摩拉 x1000, 大英雄的经验 x5"',
        "自动秘境：本轮奖励识别结果为空",
    ]
    events, diag = drops.parse_drop_events(
        lines, flow_id="daily", log_ref="daily:1:log", steps=steps
    )
    assert len(events) == 2
    assert [e["event_key"] for e in events] == [
        "daily:1:log:2",
        "daily:1:log:3",
    ]
    assert all(e["step_key"] == steps[0]["step_key"] for e in events)
    assert events[0]["source"] == "自动秘境"
    summary = drops.summarize_drops(
        events, enabled=True, steps=steps, diagnostics=[diag]
    )
    assert summary["quality"] == "complete"
    assert summary["total"] == {"摩拉": 2000, "大英雄的经验": 10}
    assert summary["by_flow"]["daily"] == summary["total"]
    assert summary["by_step"][steps[0]["step_key"]]["total"] == summary["total"]
    assert summary["unattributed"] == {}
    assert diag["empty_rounds"] == 1
    text = drops.format_drop_report(summary)
    assert "摩拉: 2000" in text
    assert "日常流程" in text
    assert "自动秘境" in text
    compact = drops.format_drop_report(summary, compact=True)
    assert "来源：日常流程：摩拉 x2000，大英雄的经验 x10" in compact
    assert "按步骤" not in compact
    # 新增的日常前自由流程与改名后的日常后有各自的掉落来源文案。
    assert drops.FLOW_DROP_LABELS["free_before"] == "自由流程（日常前）"
    assert drops.FLOW_DROP_LABELS["free"] == "自由流程（日常后）"


def test_drops_distinguish_incomplete_unknown_and_unattributed():
    skipped = canonicalize_steps(
        "daily",
        "daily:1",
        [
            {
                "task": "自动秘境",
                "ok": True,
                "warning_text": "奖励结果页未检测到退出按钮，已跳过本轮奖励识别",
                "reward_recognition_skipped": True,
                "log_line": 0,
            }
        ],
    )[0]
    partial = drops.summarize_drops([], enabled=True, steps=[skipped])
    assert partial["quality"] == "partial"
    assert partial["skipped_recognition_steps"] == 1
    assert "不是全部收益" in drops.format_drop_report(partial)

    unavailable = drops.summarize_drops(
        [],
        enabled=True,
        steps=[{"task": "自动秘境", "outcome": "success", "step_key": "s"}],
    )
    assert unavailable["quality"] == "unavailable"
    assert "不代表没有掉落" in drops.format_drop_report(unavailable)

    events, diag = drops.parse_drop_events(
        ['自动秘境：本轮奖励识别结果 "摩拉 x5"'],
        flow_id="daily",
        log_ref="daily:1:log",
        steps=[],
    )
    flow_only = drops.summarize_drops(events, enabled=True)
    assert flow_only["total"] == {"摩拉": 5}
    assert flow_only["by_flow"]["daily"] == {"摩拉": 5}
    assert flow_only["by_step"] == {}
    assert flow_only["unattributed"]["daily"] == {"摩拉": 5}

    malformed, diag = drops.parse_drop_events(
        ["自动秘境：本轮奖励识别结果 无法解析的新格式"],
        flow_id="daily",
        log_ref="daily:1:log",
    )
    assert malformed == []
    assert diag["malformed"]
    assert (
        drops.summarize_drops([], enabled=True, diagnostics=[diag])["quality"]
        == "partial"
    )
    assert drops.summarize_drops([], enabled=False)["quality"] == "disabled"


def test_route_catalog_snapshot_survives_v2_group_cleanup(tmp_path):
    group = tmp_path / "MAS-temp.json"
    group.write_text(
        json.dumps(
            {
                "projects": [
                    {
                        "type": "Pathing",
                        "name": "月落银.json",
                        "folderName": "地方特产/挪德卡莱/月落银",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    catalog = routes.RouteCatalog([group], root=tmp_path).freeze()
    group.unlink()
    steps = canonicalize_steps(
        "free",
        "free:1",
        [
            {
                "index": 1,
                "total": 1,
                "task": "月落银.json",
                "project_kind": "pathing",
                "ok": False,
                "start": "12:00:00.000",
                "end": "12:00:10.000",
                "issue_text": "此追踪脚本未正常走完！",
            }
        ],
    )
    attempts = routes.enrich_route_steps(steps, catalog=catalog)
    assert attempts[0]["category_label"] == "月落银"
    assert attempts[0]["outcome"] == "failed"
    assert attempts[0]["flow_id"] == "free"
    detail = "\n".join(routes.route_report_lines(attempts, "详细", include_flow=True))
    assert "【自由（日常后）】月落银" in detail
    # 新增的日常前自由流程有独立的大地图路线来源标签，不与日常后混淆。
    before_steps = canonicalize_steps(
        "free_before",
        "free_before:1",
        [
            {
                "index": 1,
                "total": 1,
                "task": "月落银.json",
                "project_kind": "pathing",
                "ok": True,
                "start": "11:00:00.000",
                "end": "11:00:10.000",
            }
        ],
    )
    before_attempts = routes.enrich_route_steps(before_steps, catalog=catalog)
    before_detail = "\n".join(
        routes.route_report_lines(before_attempts, "详细", include_flow=True)
    )
    assert "【自由（日常前）】月落银" in before_detail
    # 只过滤展示，不改写 canonical 步骤的失败结果。
    visible, lines = routes.select_route_reporting(steps, "无")
    assert visible is None and lines == []
    assert steps[0]["outcome"] == "failed"


def test_run_report_is_shared_by_text_summary_html_and_account_title():
    daily_steps = canonicalize_steps(
        "daily",
        "daily:1",
        [
            {
                "index": 1,
                "total": 2,
                "task": "自动秘境",
                "ok": True,
                "warning_text": "奖励结果页未检测到退出按钮，已跳过本轮奖励识别",
                "reward_recognition_skipped": True,
                "start": "12:00:00.000",
                "end": "12:01:00.000",
                "log_line": 0,
            },
            {
                "index": 2,
                "total": 2,
                "task": "领取邮件",
                "ok": True,
                "start": "12:01:00.000",
                "end": "12:01:02.000",
                "log_line": 10,
            },
        ],
    )
    free_steps = canonicalize_steps(
        "free",
        "free:1",
        [{"index": 1, "total": 1, "task": "我的脚本", "ok": True}],
    )
    free_before_steps = canonicalize_steps(
        "free_before",
        "free_before:1",
        [{"index": 1, "total": 1, "task": "上岗前脚本", "ok": True}],
    )
    results = [
        flows.make_flow_result(
            "activity",
            "skipped",
            reasons=["activity_executor_unavailable"],
        ),
        flows.make_flow_result(
            "free_before",
            "completed",
            attempt_id="free_before:1",
            engine="mas_execution_layer",
            launches=1,
            steps=free_before_steps,
        ),
        flows.make_flow_result(
            "daily",
            "completed",
            attempt_id="daily:1",
            engine="native_daily_container",
            launches=1,
            steps=daily_steps,
            warnings=step_warning_messages(daily_steps),
        ),
        flows.make_flow_result(
            "free",
            "completed",
            attempt_id="free:1",
            engine="mas_execution_layer",
            launches=1,
        ),
    ]
    events, diag = drops.parse_drop_events(
        ['自动秘境：本轮奖励识别结果 "摩拉 x100"'],
        flow_id="daily",
        log_ref="daily:1:log",
        steps=daily_steps,
    )
    evidence = {
        "free_before": [
            {
                "attempt_id": "free_before:1",
                "log_ref": "free_before:1:log",
                "steps": free_before_steps,
            }
        ],
        "daily": [
            {
                "attempt_id": "daily:1",
                "log_ref": "daily:1:log",
                "steps": daily_steps,
                "drop_events": events,
                "drop_diagnostics": diag,
            }
        ],
        "free": [{"attempt_id": "free:1", "steps": free_steps}],
    }
    report = build_run_report(
        results,
        evidence=evidence,
        account="测试账号",
        started_at="2026-12-28 12:00:00",
        ended_at="2026-12-28 12:02:00",
        drop_statistics_enabled=True,
    )
    assert report["status"] == "completed"
    assert [f["flow_id"] for f in report["flows"]] == [
        "activity",
        "free_before",
        "daily",
        "free",
    ]
    assert [f["label"] for f in report["flows"]] == [
        "活动流程",
        "自由流程（日常前）",
        "日常流程",
        "自由流程（日常后）",
    ]
    assert report["warning_steps_count"] == 1
    assert report["drop_summary"]["quality"] == "partial"
    account_text, symbol, count = render_account_result(report)
    assert "有警告" in account_text and symbol == "⚠" and count >= 1

    message = {
        "user_info": "测试账号",
        "start_time": report["started_at"],
        "end_time": report["ended_at"],
        "user_result": account_text,
        "warning_count": count,
        "one_dragon_steps": free_before_steps + daily_steps + free_steps,
        "drop_statistics": report["drop_summary"]["total"],
        "route_report_text": "【大地图路线】\n月落银：1/1",
        "run_report": report,
    }
    payload = build_statistics_payload(title="测试", message=message)
    assert "活动流程：跳过" in payload.summary.text
    assert "自由流程（日常前）：完成（BGI 启动 1 次）" in payload.summary.text
    assert "自由流程（日常后）：完成（BGI 启动 1 次）" in payload.summary.text
    assert (
        payload.summary.text.index("自由流程（日常前）")
        < payload.summary.text.index("日常流程：完成")
        < payload.summary.text.index("自由流程（日常后）")
    )
    assert "跳过本轮奖励识别" in payload.summary.text
    assert "摩拉: 100" in payload.summary.text
    assert "不是全部收益" in payload.summary.text
    assert "【大地图路线】" in payload.summary.text
    assert (
        "【日常流程】" in payload.text
        and "【自由流程（日常前）】" in payload.text
        and "【自由流程（日常后）】" in payload.text
    )
    assert (
        payload.text.index("【自由流程（日常前）】")
        < payload.text.index("【日常流程】")
        < payload.text.index("【自由流程（日常后）】")
    )
    assert "上岗前脚本" in payload.text
    assert (
        steps_to_push_log(free_before_steps)[0][1]
        == "✅ 成功: 【自由（日常前）】上岗前脚本"
    )
    assert "⚠ 1/2 自动秘境" in payload.text
    assert payload.text.count("月落银：1/1") == 1
    html = payload.html
    assert "活动流程：跳过" in html
    assert "自由流程（日常前）" in html and "自由流程（日常后）" in html
    assert "自动秘境" in html
    assert "我的脚本" in html
    assert "月落银：1/1" in html
    assert "<script>" not in html

    route_off = build_statistics_payload(
        title="测试",
        message={**message, "one_dragon_steps": daily_steps, "route_report_text": ""},
    )
    assert "我的脚本" not in route_off.text
    assert "自动秘境" in route_off.text
    # 即使路线节点被隐藏，“需关注”仍让标题与账号摘要反映真实状态。
    assert route_off.summary.text.startswith("账号: 测试账号")
    assert "⚠" in payload.title or render_account_result(report)[1] == "⚠"


def test_all_skipped_is_not_presented_as_success():
    report = build_run_report(
        [
            flows.make_flow_result("activity", "skipped", reasons=["flow_disabled"]),
            flows.make_flow_result("free_before", "skipped", reasons=["flow_disabled"]),
            flows.make_flow_result("daily", "skipped", reasons=["flow_disabled"]),
            flows.make_flow_result("free", "skipped", reasons=["flow_disabled"]),
        ]
    )
    text, symbol, count = render_account_result(report)
    assert text == "本次未执行任何流程"
    assert symbol == "–" and count == 0


def test_disabled_or_empty_flows_are_omitted_from_notifications():
    daily_steps = canonicalize_steps(
        "daily",
        "daily:1",
        [{"index": 1, "total": 1, "task": "领取邮件", "ok": True}],
    )
    results = [
        flows.make_flow_result("activity", "skipped", reasons=["no_active_activity"]),
        flows.make_flow_result("free_before", "skipped", reasons=["flow_disabled"]),
        flows.make_flow_result(
            "daily",
            "completed",
            attempt_id="daily:1",
            engine="native_daily_container",
            launches=1,
            steps=daily_steps,
        ),
        flows.make_flow_result("free", "skipped", reasons=["flow_disabled"]),
    ]
    report = build_run_report(
        results, evidence={"daily": [{"attempt_id": "daily:1", "steps": daily_steps}]}
    )
    # 完整报告/历史快照仍保留全部流程，只有通知不展示无效流程。
    assert [flow["flow_id"] for flow in report["flows"]] == [
        "activity",
        "free_before",
        "daily",
        "free",
    ]
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "测试账号",
            "start_time": report["started_at"],
            "end_time": report["ended_at"],
            "user_result": "代理任务全部完成",
            "one_dragon_steps": daily_steps,
            "run_report": report,
        },
    )
    for text in (payload.summary.text, payload.text, payload.html):
        assert "活动流程" not in text
        assert "自由流程" not in text
        assert "日常前" not in text and "日常后" not in text
        assert "日常流程：完成" in text
        assert "本次未执行任何流程" not in text
    # 测试标题/账号摘要也不因关闭的流程而出现“跳过/关闭”。
    text, symbol, _ = render_account_result(report)
    assert "活动流程" not in text and "自由流程" not in text
    assert symbol in ("√", "⚠")


@pytest.mark.parametrize(
    ("reason", "shown"),
    [
        ("flow_disabled", False),
        ("no_runnable_steps", False),
        ("no_runnable_items", False),
        ("calendar_disabled", False),
        ("no_active_activity", False),
        ("task_disabled", False),
        ("not_configured", False),
        ("activity_executor_unavailable", True),
        ("calendar_unavailable", True),
        ("activity_already_completed_today", True),
        ("activity_conflict", True),
        ("materialize_failed", True),
    ],
)
def test_only_non_informative_skips_are_hidden(reason, shown):
    report = build_run_report(
        [flows.make_flow_result("activity", "skipped", reasons=[reason])]
    )
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "测试账号",
            "start_time": "",
            "end_time": "",
            "user_result": "本次未执行任何流程",
            "run_report": report,
        },
    )
    assert ("活动流程：跳过" in payload.summary.text) is shown
    assert ("活动流程：跳过" in payload.text) is shown
    assert ("活动流程：跳过" in payload.html) is shown


def test_account_result_for_failed_flow_omits_disabled_flows():
    report = build_run_report(
        [
            flows.make_flow_result("activity", "skipped", reasons=["flow_disabled"]),
            flows.make_flow_result("daily", "failed", reasons=["engine_failed"]),
            flows.make_flow_result("free", "skipped", reasons=["no_runnable_items"]),
        ]
    )
    text, symbol, _ = render_account_result(report)
    assert symbol == "✗"
    assert "日常流程：失败" in text
    assert "活动流程" not in text and "自由流程" not in text


def test_stamina_combat_internal_warnings_do_not_reach_notification():
    log = "\n".join(
        [
            "MAS_STEP_BEGIN: uid-stygian 自动幽境危战-uid-stygian",
            _header("13:17:34.546"),
            "[13:17:34.546] [WRN] [inst] BetterGenshinImpact.GameTask.Common.TaskControl",
            '未完整匹配到当前队伍，使用匹配度最高的队伍："万能战斗策略（萌新推荐）"',
            "[13:18:59.566] [WRN] [inst] BetterGenshinImpact.GameTask.Common.TaskControl",
            "切换角色卡住，执行脱困（方向：MoveForward）",
            "[13:19:00.000] [WRN] [inst] BetterGenshinImpact.GameTask.AutoFight.Script.ConditionEvaluator",
            '"枫原万叶" 战技cd未更新',
            "[13:19:01.000] [ERR] [inst] BetterGenshinImpact.GameTask.Common.TaskControl",
            "自动战斗：钟离开盾 执行失败：未找到按键",
            "MAS_STEP_DONE: uid-stygian 自动幽境危战-uid-stygian",
            "MAS_PLAN_DONE",
        ]
    )
    steps = parse_execution_layer_report(log)
    assert steps is not None and len(steps) == 1
    assert steps[0]["ok"] is True
    assert steps[0]["issue_count"] == 0
    assert steps[0]["issue_text"] == ""
    assert not steps[0].get("warning_text")
    daily_steps = canonicalize_steps("daily", "daily:1", steps)
    report = build_run_report(
        [
            flows.make_flow_result(
                "daily",
                "completed",
                attempt_id="daily:1",
                engine="native_daily_container",
                launches=1,
                steps=daily_steps,
            )
        ],
        evidence={"daily": [{"attempt_id": "daily:1", "steps": daily_steps}]},
    )
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "测试账号",
            "start_time": "",
            "end_time": "",
            "user_result": "自动幽境危战 成功",
            "one_dragon_steps": daily_steps,
            "run_report": report,
        },
    )
    for text in (payload.summary.text, payload.text, payload.html):
        assert "自动幽境危战" in text
        assert "切换角色卡住" not in text
        assert "战技cd未更新" not in text
        assert "未完整匹配到当前队伍" not in text
        assert "自动战斗：" not in text
        assert "需关注" not in text


def test_stamina_combat_task_result_still_decides_outcome():
    success = parse_one_dragon_report(
        _one_native_result_log(
            "自动幽境危战任务结果：Success，挑战成功。", task="自动幽境危战"
        ),
        task_names=[],
        task_descriptors=[{"kind": "native", "name": "自动幽境危战"}],
    )
    ok_step = canonicalize_steps("daily", "daily:1", success)[0]
    assert ok_step["ok"] is True and ok_step["outcome"] == "success"

    # 任务级失败/异常即使伴随角色战斗消息也绝不能被忽略。
    failed_log = "\n".join(
        [
            _header("12:00:00.000", "OneDragonTask"),
            "一条龙任务执行: 1/1",
            "[12:00:01.000] [ERR] [inst] BetterGenshinImpact.GameTask.TaskRunner",
            "自动秘境执行异常：切换角色失败：钟离",
            _header("12:00:02.000", "OneDragonTask"),
            '→ "任务结束"',
        ]
    )
    failed = parse_one_dragon_report(
        failed_log,
        task_names=[],
        task_descriptors=[{"kind": "native", "name": "自动秘境"}],
    )
    failed_step = canonicalize_steps("daily", "daily:1", failed)[0]
    assert failed_step["ok"] is False
    assert failed_step["outcome"] == "failed"
    assert "自动秘境执行异常" in failed_step["issue_text"]

    # 非战斗类任务级警告（奖励识别被跳过）仍然保留。
    warning_log = "\n".join(
        [
            _header("12:00:00.000", "OneDragonTask"),
            "一条龙任务执行: 1/1",
            "[12:00:01.000] [WRN] [inst] BetterGenshinImpact.GameTask.Common.TaskControl",
            "自动秘境：奖励结果页未检测到退出按钮，已跳过本轮奖励识别",
            "[12:00:02.000] [WRN] [inst] BetterGenshinImpact.GameTask.Common.TaskControl",
            "当前获取焦点的窗口为: electron，不是原神，暂停",
            _header("12:00:03.000", "OneDragonTask"),
            '→ "任务结束"',
        ]
    )
    warned = parse_one_dragon_report(
        warning_log,
        task_names=[],
        task_descriptors=[{"kind": "native", "name": "自动秘境"}],
    )[0]
    assert "跳过本轮奖励识别" in warned["warning_text"]
    # 普通焦点切换 WRN 只是可恢复过程提示，不随奖励识别的“需关注”一起计入。
    assert "当前获取焦点的窗口" not in warned["warning_text"]
    assert warned["process_hints"] == ["当前获取焦点的窗口为: electron，不是原神，暂停"]


def test_v2_html_escapes_user_controlled_task_names():
    task = "<img src=x onerror=alert(1)>"
    steps = canonicalize_steps(
        "free", "free:1", [{"task": task, "ok": True, "start": "12:00:00"}]
    )
    result = flows.make_flow_result(
        "free",
        "completed",
        attempt_id="free:1",
        engine="mas_execution_layer",
        launches=1,
        steps=steps,
    )
    report = build_run_report(
        [result], evidence={"free": [{"attempt_id": "free:1", "steps": steps}]}
    )
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "账号",
            "start_time": report["started_at"],
            "end_time": report["ended_at"],
            "user_result": "代理任务全部完成",
            "one_dragon_steps": steps,
            "run_report": report,
        },
    )
    assert "&lt;img src=x onerror=alert(1)&gt;" in payload.html
    assert "<img src=x" not in payload.html


def test_hidden_route_keeps_warning_reason_without_exposing_route_details():
    reason = "部分完成：战斗次数已达标，但路径未完全走完"
    step = canonicalize_steps(
        "free",
        "free:1",
        [
            {
                "task": "秘密路线-月落银.json",
                "project_kind": "pathing",
                "ok": True,
                "outcome": "partial",
                "warning_text": reason,
                "start": "12:00:00.000",
                "end": "12:00:10.000",
            }
        ],
    )[0]
    result = flows.make_flow_result(
        "free",
        "partial",
        attempt_id="free:1",
        engine="mas_execution_layer",
        launches=1,
        steps=[step],
        warnings=step_warning_messages([step]),
    )
    report = build_run_report(
        [result], evidence={"free": [{"attempt_id": "free:1", "steps": [step]}]}
    )
    visible, _ = routes.select_route_reporting([step], "无")
    assert visible is None
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "测试账号",
            "start_time": report["started_at"],
            "end_time": report["ended_at"],
            "user_result": "代理流程部分完成",
            "run_report": report,
        },
    )
    for text in (payload.summary.text, payload.text, payload.html):
        assert reason in text
        assert "秘密路线-月落银.json" not in text


def test_timeout_rewrites_cancelled_blocking_reason_for_not_started_flows():
    results = [
        flows.make_flow_result("activity", "skipped", reasons=["flow_disabled"]),
        flows.make_flow_result("daily", "cancelled", reasons=["cancelled"]),
        flows.make_flow_result("free", "blocked", reasons=["cancelled"]),
    ]
    report = build_run_report(
        results,
        terminal={
            "kind": "timeout",
            "reason": "account_time_limit",
            "message": "运行超过 1 分钟，已终止",
            "status": "timeout",
        },
    )
    by_flow = {flow["flow_id"]: flow for flow in report["flows"]}
    assert by_flow["activity"]["status"] == "skipped"
    assert by_flow["daily"]["status"] == "blocked"
    assert by_flow["free"]["status"] == "blocked"
    assert by_flow["daily"]["reasons"] == ["account_time_limit"]
    assert by_flow["free"]["reasons"] == ["account_time_limit"]
    assert report["status"] == "timeout"


def test_cancelled_flow_projects_warning_reason_from_saved_step_evidence():
    reason = "部分完成：战斗次数已达标，但路径未完全走完"
    step = canonicalize_steps(
        "free",
        "free:1",
        [
            {
                "task": "秘密路线-月落银.json",
                "project_kind": "pathing",
                "ok": True,
                "outcome": "partial",
                "warning_text": reason,
            }
        ],
    )[0]
    # 取消时状态机可能只合成 cancelled 结果，没有机会携带步骤 warnings。
    cancelled = flows.make_flow_result(
        "free", "cancelled", attempt_id="free:1", reasons=["cancelled"]
    )
    assert cancelled["warnings"] == []
    report = build_run_report(
        [cancelled],
        evidence={"free": [{"attempt_id": "free:1", "steps": [step]}]},
    )
    free = next(flow for flow in report["flows"] if flow["flow_id"] == "free")
    assert free["status"] == "cancelled"
    assert free["warnings"] == [reason]
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "测试账号",
            "start_time": "",
            "end_time": "",
            "user_result": "自由流程已取消",
            "run_report": report,
        },
    )
    for text in (payload.summary.text, payload.text, payload.html):
        assert reason in text
        assert "秘密路线-月落银.json" not in text


def test_direct_bgi_project_keeps_fatal_combat_error_and_still_fails():
    """直连 BGI 项目的 TaskRunner 致命错误不能被角色战斗降噪吞掉。"""

    fatal_message = "切换角色卡住，执行脱困（方向：MoveForward）"
    log = "\n".join(
        [
            '→ 开始执行地图追踪任务: "秘密路线.json"',
            "[12:00:01.000] [ERR] [inst] BetterGenshinImpact.GameTask.TaskRunner",
            fatal_message,
            '→ 脚本执行结束: "秘密路线.json", 耗时: 0分1.000秒',
        ]
    )
    steps = parse_execution_layer_report(log)
    assert steps is not None and len(steps) == 1
    step = steps[0]
    assert step["project_kind"] == "pathing"
    assert step["ok"] is False
    assert step["outcome"] == "failed"
    assert step["issue_count"] == 1
    assert step["issue_text"] == fatal_message

    # 非致命的同类角色战斗日志仍按降噪规则忽略，不能让普通成功项目变失败。
    noise_log = log.replace("[ERR]", "[WRN]").replace(".TaskRunner", ".TaskControl")
    clean = parse_execution_layer_report(noise_log)
    assert clean is not None and len(clean) == 1
    assert clean[0]["ok"] is True
    assert clean[0]["issue_count"] == 0
    assert not clean[0].get("warning_text")
