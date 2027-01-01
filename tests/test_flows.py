"""流程纯领域模型：迁移、校验、日常顺序、活动门控与两段自由流程。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from bettergi_adapter.tools import flows

CST = timezone(timedelta(hours=8))


def _snapshot(*items, **kwargs):
    return {
        "enabled": True,
        "status": "ready",
        "fetched_at": "2026-12-26T23:00:00+08:00",
        "activities": list(items),
        **kwargs,
    }


def test_migration_default_has_four_stamina_in_fixed_order_and_new_defaults():
    legacy = {
        "queue": "[]",
        "plan": "",
        "groups": [
            "领取邮件",
            "合成树脂",
            "自动幽境危战",
            "自动地脉花",
            "自动首领讨伐",
            "自动秘境",
            "领取尘歌壶奖励",
            "领取每日奖励",
        ],
        "custom_groups": "[]",
        "if_use_custom_groups": False,
    }
    migrated, plan_json = flows.migrate_legacy_task_fields(**legacy)
    assert migrated["version"] == 2
    assert migrated["activity"]["enabled"] is True
    assert all(t["enabled"] is False for t in migrated["activity"]["tasks"].values())
    # 新增的日常前自由流程默认关闭且为空；旧自由队列迁移到原 free（日常后）字段。
    assert migrated["freeBefore"] == {"enabled": False, "items": []}
    assert migrated["free"] == {"enabled": False, "items": []}
    daily = migrated["daily"]
    assert daily["enabled"] is True
    assert [x["type"] for x in daily["staminaOrder"]] == list(
        flows.DEFAULT_STAMINA_ORDER
    )
    assert all(x["enabled"] for x in daily["staminaOrder"])
    assert daily["resin"] == {"enabled": True, "beforeStaminaEnabled": False}
    assert daily["rewards"] == {"mail": True, "serenitea": True, "daily": True}
    plan = json.loads(plan_json)
    ids = {s["uid"] for s in plan["steps"]}
    assert all(x["uid"] in ids for x in daily["staminaOrder"])
    assert set(flows.activity_step_uid(k) for k in flows.ACTIVITY_ORDER) <= ids
    activity_plan = {s["name"]: s["settings"] for s in plan["steps"] if s["uid"] in ids}
    assert (
        activity_plan["自动地脉花-活动-地脉移涌"]
        == flows.ACTIVITY_FIXED_PLAN_SETTINGS[flows.ACTIVITY_LEGEND]
    )
    assert (
        activity_plan["自动秘境-活动-盛材移涌"]
        == flows.ACTIVITY_FIXED_PLAN_SETTINGS[flows.ACTIVITY_MATERIAL]
    )
    # 确定性幂等：再次迁移同一个内存配置不改变结果
    again, plan_again = flows.migrate_legacy_task_fields(**legacy)
    assert again == migrated and plan_again == plan_json


def test_migration_preserves_plan_instance_settings_and_separates_free_order():
    legacy_rows = [
        {"kind": "builtin", "name": "自动秘境", "uid": 11, "planUid": "p-domain"},
        {"kind": "scriptgroup", "name": "我的探索", "uid": 12},
        {"kind": "builtin", "name": "自动秘境", "uid": 13, "planUid": "p-domain2"},
        {"kind": "builtin", "name": "合成树脂", "uid": 14},
        {"kind": "pathing", "name": "路线A", "uid": 15, "displayName": "自定义名"},
        {"kind": "builtin", "name": "领取每日奖励", "uid": 16},
        {"kind": "builtin", "name": "领取邮件", "uid": 17},
        {"kind": "builtin", "name": "领取尘歌壶奖励", "uid": 18},
        {"kind": "builtin", "name": "自动地脉花", "uid": 19},
    ]
    plan = {
        "version": 1,
        "steps": [
            {
                "uid": "p-domain",
                "kind": "builtin",
                "name": "自动秘境",
                "enabled": True,
                "settings": {"domainName": "A"},
            },
            {
                "uid": "p-domain2",
                "kind": "builtin",
                "name": "自动秘境-13",
                "enabled": False,
                "settings": {"domainName": "B"},
            },
            {
                "uid": "p-ley",
                "kind": "builtin",
                "name": "自动地脉花",
                "enabled": True,
                "settings": {"country": "蒙德"},
            },
            {
                "uid": "p-orphan",
                "kind": "builtin",
                "name": "自动首领讨伐",
                "enabled": True,
                "settings": {"bossName": "X"},
            },
        ],
    }
    migrated, plan_json = flows.migrate_legacy_task_fields(
        queue=json.dumps(legacy_rows, ensure_ascii=False),
        plan=json.dumps(plan, ensure_ascii=False),
        groups=[
            "自动秘境",
            "合成树脂",
            "领取邮件",
            "领取尘歌壶奖励",
            "领取每日奖励",
            "自动地脉花",
        ],
        custom_groups=json.dumps([{"name": "我的探索", "enabled": True}]),
        if_use_custom_groups=True,
    )
    daily = migrated["daily"]
    stamina = daily["staminaOrder"]
    assert [(x["type"], x["uid"], x["enabled"]) for x in stamina] == [
        ("自动秘境", "p-domain", True),
        ("自动秘境", "p-domain2", False),
        ("自动地脉花", "p-ley", True),
    ]
    # 原 Plan 实例/设置/孤儿保留，不能复制/覆盖用户数据
    out_plan = json.loads(plan_json)
    by_uid = {s["uid"]: s for s in out_plan["steps"]}
    assert by_uid["p-domain"]["settings"] == {"domainName": "A"}
    assert by_uid["p-domain2"]["settings"] == {"domainName": "B"}
    assert by_uid["p-orphan"]["settings"] == {"bossName": "X"}
    # 非内置项保持原相对顺序和展示字段，即使旧队列中插在默认组之间
    assert [x["name"] for x in migrated["free"]["items"]] == ["我的探索", "路线A"]
    assert migrated["free"]["items"][1]["displayName"] == "自定义名"
    assert migrated["free"]["enabled"] is True
    # 迁移只落原 free 字段，日常前流程保持关闭空队列，不抢走旧条目。
    assert migrated["freeBefore"] == {"enabled": False, "items": []}
    assert flows.plan_free(migrated, flows.FLOW_FREE_BEFORE) == []
    # 外层/奖励固定，不继承旧队列的乱序
    assert daily["rewards"] == {"mail": True, "serenitea": True, "daily": True}
    assert [x["kind"] for x in flows.plan_free(migrated)] == ["scriptgroup", "pathing"]


def test_migrated_default_plan_steps_get_deterministic_names():
    a, pa = flows.migrate_legacy_task_fields(
        queue="[]",
        plan="",
        groups=[
            "自动秘境",
            "自动地脉花",
            "自动首领讨伐",
            "自动幽境危战",
            "合成树脂",
            "领取邮件",
        ],
    )
    b, pb = flows.migrate_legacy_task_fields(
        queue="[]",
        plan="",
        groups=[
            "自动秘境",
            "自动地脉花",
            "自动首领讨伐",
            "自动幽境危战",
            "合成树脂",
            "领取邮件",
        ],
    )
    assert a == b and pa == pb
    assert len({x["uid"] for x in a["daily"]["staminaOrder"]}) == 4
    assert len({x["stepUid"] for x in a["activity"]["tasks"].values()}) == 3
    assert not {"自动秘境", "自动地脉花"} & {x["name"] for x in a["free"]["items"]}


def test_validate_rejects_default_or_runtime_items_in_free_and_unknown_stamina():
    base = flows.default_flow_config()
    for key in ("free", "freeBefore"):
        bad = json.loads(json.dumps(base))
        bad[key]["items"] = [{"kind": "builtin", "name": "自动秘境", "enabled": True}]
        with pytest.raises(ValueError, match="不能添加默认配置组"):
            flows.validate_flows(bad)
        for name in (
            "MASOneDragon",
            "MAS切换账号",
            "MAS-123-执行层段1",
            flows.ACTIVITY_STEP_NAMES[flows.ACTIVITY_STYGIAN],
        ):
            bad = json.loads(json.dumps(base))
            bad[key]["items"] = [{"kind": "js", "name": name}]
            with pytest.raises(ValueError):
                flows.validate_flows(bad)
    bad = json.loads(json.dumps(base))
    bad["daily"]["staminaOrder"].append(
        {"uid": "x", "type": "合成树脂", "enabled": True}
    )
    with pytest.raises(ValueError, match="只能添加四种战斗"):
        flows.validate_flows(bad)


def test_legacy_v2_without_free_before_defaults_closed_and_keeps_free_items():
    cfg = flows.default_flow_config()
    cfg["free"] = {
        "enabled": True,
        "items": [
            {"uid": 1, "kind": "scriptgroup", "name": "旧自由项", "enabled": True}
        ],
    }
    legacy = json.loads(json.dumps(cfg))
    del legacy["freeBefore"]
    normalized = flows.validate_flows(legacy)
    assert normalized["freeBefore"] == {"enabled": False, "items": []}
    assert normalized["free"] == cfg["free"]
    assert [x["name"] for x in flows.plan_free(normalized)] == ["旧自由项"]
    assert flows.plan_free(normalized, flows.FLOW_FREE_BEFORE) == []
    # 字段存在但不是对象/items 不是列表时仍严格拒绝，不悄悄吞掉坏配置。
    for malformed in ([], "x", {"enabled": True, "items": "bad"}):
        bad = json.loads(json.dumps(cfg))
        bad["freeBefore"] = malformed
        with pytest.raises(ValueError):
            flows.validate_flows(bad)


def test_daily_order_and_pre_craft_sequence():
    flows_cfg = flows.default_flow_config()
    daily = flows_cfg["daily"]
    daily["staminaOrder"] = [
        {"uid": "u1", "type": "自动秘境", "enabled": True},
        {"uid": "u2", "type": "自动地脉花", "enabled": False},
        {"uid": "u3", "type": "自动首领讨伐", "enabled": True},
    ]
    daily["rewards"] = {"daily": True, "mail": True, "serenitea": False}
    steps = flows.plan_daily(flows_cfg)
    assert [
        (s["kind"], s.get("type") or s.get("position") or s.get("reward"))
        for s in steps
    ] == [
        ("stamina", "自动秘境"),
        ("stamina", "自动首领讨伐"),
        ("resin", "after_stamina"),
        ("reward", "mail"),
        ("reward", "daily"),
    ]
    daily["resin"]["beforeStaminaEnabled"] = True
    steps = flows.plan_daily(flows_cfg)
    assert [
        (s["kind"], s.get("type") or s.get("position") or s.get("reward"))
        for s in steps
    ] == [
        ("resin", "before_stamina"),
        ("stamina", "自动秘境"),
        ("stamina", "自动首领讨伐"),
        ("resin", "after_stamina"),
        ("reward", "mail"),
        ("reward", "daily"),
    ]
    # 两个树脂任务互相独立：关普通合成，只开启战前任务仍会执行一次战前合成。
    daily["resin"]["enabled"] = False
    assert [(s["kind"], s.get("position")) for s in flows.plan_daily(flows_cfg)] == [
        ("resin", "before_stamina"),
        ("stamina", None),
        ("stamina", None),
        ("reward", None),
        ("reward", None),
    ]
    daily["resin"]["enabled"] = True
    daily["resin"]["beforeStaminaEnabled"] = False
    # 没有可运行体力项：不凭空多做一次前置合成；正常的一次仍保留
    for item in daily["staminaOrder"]:
        item["enabled"] = False
    assert [(s["kind"], s.get("position")) for s in flows.plan_daily(flows_cfg)] == [
        ("resin", "after_stamina"),
        ("reward", None),
        ("reward", None),
    ]
    daily["enabled"] = False
    assert flows.plan_daily(flows_cfg) == []


def test_early_v2_resin_flag_is_normalized_to_independent_before_stamina_task():
    cfg = flows.default_flow_config()
    cfg["daily"]["resin"] = {"enabled": False, "craftBeforeStamina": True}
    normalized = flows.validate_flows(cfg)["daily"]["resin"]
    assert normalized == {"enabled": False, "beforeStaminaEnabled": False}
    cfg["daily"]["resin"] = {"enabled": True, "craftBeforeStamina": True}
    normalized = flows.validate_flows(cfg)["daily"]["resin"]
    assert normalized == {"enabled": True, "beforeStaminaEnabled": True}
    # 新字段存在时不再读取旧字段，之后两个任务可以独立关闭/开启。
    cfg["daily"]["resin"] = {
        "enabled": True,
        "beforeStaminaEnabled": False,
        "craftBeforeStamina": True,
    }
    assert flows.validate_flows(cfg)["daily"]["resin"] == {
        "enabled": True,
        "beforeStaminaEnabled": False,
    }


def test_free_disabled_or_empty_produces_no_steps():
    cfg = flows.default_flow_config()
    cfg["free"]["items"] = [{"kind": "scriptgroup", "name": "A", "enabled": True}]
    assert flows.plan_free(cfg) == []
    cfg["free"]["enabled"] = True
    cfg["free"]["items"].append({"kind": "js", "name": "B", "enabled": False})
    assert [x["name"] for x in flows.plan_free(cfg)] == ["A"]
    # 两段自由流程各用各的开关与队列，互不串用。
    assert flows.plan_free(cfg, flows.FLOW_FREE_BEFORE) == []
    cfg["freeBefore"] = {
        "enabled": True,
        "items": [
            {"kind": "pathing", "name": "C", "enabled": True},
            {"kind": "keymouse", "name": "D", "enabled": True},
        ],
    }
    assert [x["name"] for x in flows.plan_free(cfg)] == ["A"]
    assert [x["name"] for x in flows.plan_free(cfg, flows.FLOW_FREE_BEFORE)] == [
        "C",
        "D",
    ]
    cfg["free"]["enabled"] = False
    assert flows.plan_free(cfg) == []
    assert [x["name"] for x in flows.plan_free(cfg, flows.FLOW_FREE_BEFORE)] == [
        "C",
        "D",
    ]
    with pytest.raises(ValueError):
        flows.plan_free(cfg, "daily")


@pytest.mark.parametrize(
    "name,kind",
    [
        ("「地脉移涌」活动", flows.ACTIVITY_LEGEND),
        ("「盛材移涌」活动：双倍", flows.ACTIVITY_MATERIAL),
        ("「精通移涌」旧名", flows.ACTIVITY_MATERIAL),
        ("「幽境危战」紊乱地脉挑战", flows.ACTIVITY_STYGIAN),
        ("「祝圣移涌」活动", None),
        ("深境螺旋", None),
        ("", None),
    ],
)
def test_classify_only_in_scope_activities(name, kind):
    assert flows.classify_activity(name) == kind


def test_stygian_uses_outbreak_not_full_window():
    start = datetime(2026, 12, 23, 10, 0, tzinfo=CST)
    end = datetime(2027, 1, 26, 3, 59, 59, tzinfo=CST)
    w = flows.effective_activity_window(flows.ACTIVITY_STYGIAN, start, end)
    assert w == (start, datetime(2027, 1, 2, 4, 0, tzinfo=CST))
    # 只给整体窗口但开启时刻不再符合已核对规则：规则漂移，不推导
    assert (
        flows.effective_activity_window(
            flows.ACTIVITY_STYGIAN, start.replace(hour=9), end
        )
        is None
    )
    # 显式爆发期优先且不可超出整体
    explicit = flows.effective_activity_window(
        flows.ACTIVITY_STYGIAN,
        start,
        end,
        outbreak_start=start,
        outbreak_end=datetime(2026, 12, 25, 4, tzinfo=CST),
    )
    assert explicit[1] == datetime(2026, 12, 25, 4, tzinfo=CST)
    # 地脉/盛材使用公告整体窗口
    assert flows.effective_activity_window(
        flows.ACTIVITY_LEGEND,
        "2026-12-07T04:00:00+08:00",
        "2026-12-14T03:59:59+08:00",
    ) == (
        datetime(2026, 12, 7, 4, tzinfo=CST),
        datetime(2026, 12, 14, 3, 59, 59, tzinfo=CST),
    )


def _enable(cfg, kind):
    cfg["activity"]["tasks"][kind]["enabled"] = True
    return cfg


def test_activity_decision_preconditions_fail_closed():
    cfg = _enable(flows.default_flow_config(), flows.ACTIVITY_STYGIAN)
    sty = {
        "name": "「幽境危战」紊乱地脉挑战",
        "startTime": "2026-12-23T10:00:00",
        "endTime": "2027-01-26T03:59:59",
    }
    during_outbreak = datetime(2026, 12, 26, 23, 0, tzinfo=CST)
    d = flows.decide_activity(cfg, _snapshot(sty), during_outbreak)
    assert d["action"] == "run" and d["activityKind"] == flows.ACTIVITY_STYGIAN
    after_burst = datetime(2027, 1, 3, 12, 0, tzinfo=CST)
    d = flows.decide_activity(cfg, _snapshot(sty), after_burst)
    assert d["action"] == "skip" and d["reason"] == "no_active_activity"
    # 流程关闭/宿主关闭/过期/不可用均跳过，不抛异常
    cfg_off = json.loads(json.dumps(cfg))
    cfg_off["activity"]["enabled"] = False
    assert (
        flows.decide_activity(cfg_off, _snapshot(sty), during_outbreak)["reason"]
        == "flow_disabled"
    )
    assert (
        flows.decide_activity(
            cfg,
            {"enabled": False, "status": "ready", "activities": [sty]},
            during_outbreak,
        )["reason"]
        == "calendar_disabled"
    )
    assert (
        flows.decide_activity(cfg, None, during_outbreak)["reason"]
        == "calendar_unavailable"
    )
    stale = _snapshot(sty, expires_at="2026-12-26T22:00:00+08:00")
    assert (
        flows.decide_activity(cfg, stale, during_outbreak)["reason"]
        == "calendar_unavailable"
    )
    # 未启用任务/未配置（虽然日历命中）
    default = flows.default_flow_config()
    assert (
        flows.decide_activity(default, _snapshot(sty), during_outbreak)["reason"]
        == "task_disabled"
    )


def test_activity_decision_examples_and_conflicts():
    now = datetime(2026, 12, 7, 12, 0, tzinfo=CST)
    ley = {
        "name": "「地脉移涌」活动：「藏金之花」「启示之花」双倍掉落",
        "startTime": "2026-12-07T04:00:00",
        "endTime": "2026-12-14T03:59:59",
    }
    cfg = _enable(flows.default_flow_config(), flows.ACTIVITY_LEGEND)
    d = flows.decide_activity(cfg, _snapshot(ley), now)
    assert d["action"] == "run" and d["activityKind"] == flows.ACTIVITY_LEGEND
    # 结束时刻是半开区间：正好等于 end 不再执行
    d = flows.decide_activity(
        cfg, _snapshot(ley), datetime(2026, 12, 14, 3, 59, 59, tzinfo=CST)
    )
    assert d["action"] == "skip"
    # 多活动同时命中不猜
    material = {
        "name": "「盛材移涌」活动",
        "startTime": "2026-12-07T04:00:00",
        "endTime": "2026-12-14T03:59:59",
    }
    cfg2 = _enable(_enable(cfg, flows.ACTIVITY_MATERIAL), flows.ACTIVITY_LEGEND)
    d = flows.decide_activity(cfg2, _snapshot(ley, material), now)
    assert d["action"] == "skip" and d["reason"] == "activity_conflict"
    assert d["candidates"] == sorted([flows.ACTIVITY_LEGEND, flows.ACTIVITY_MATERIAL])
    # 未知活动与不在需求的祝圣移涌不触发
    cfg3 = _enable(flows.default_flow_config(), flows.ACTIVITY_MATERIAL)
    other = {
        "name": "「祝圣移涌」活动",
        "startTime": "2026-12-07T04:00:00",
        "endTime": "2026-12-14T03:59:59",
    }
    assert (
        flows.decide_activity(cfg3, _snapshot(other), now)["reason"]
        == "no_active_activity"
    )
    # 规则漂移不拿整体兜底
    cfg_s = _enable(flows.default_flow_config(), flows.ACTIVITY_STYGIAN)
    d = flows.decide_activity(
        cfg_s,
        _snapshot(
            {
                "name": "幽境危战",
                "startTime": "2026-12-07T09:00:00",
                "endTime": "2027-01-01T03:59:59",
            }
        ),
        now,
    )
    assert d["action"] == "skip" and d["reason"] == "calendar_window_unknown"
    assert "window_rule_drift" in [x["status"] for x in d["diagnostics"]]


def test_activity_execution_requires_strict_native_capability():
    assert flows.activity_execution_capability(None) == (
        False,
        "activity_executor_unavailable",
    )
    assert flows.activity_execution_capability({"activity_only_resin_plan": True}) == (
        False,
        "activity_executor_not_strict",
    )
    assert flows.activity_execution_capability(
        {"activity_only_resin_plan": True, "requires_known_event_claims": True}
    ) == (True, "")


def test_build_run_plan_safe_degrade_and_normal_launch_counts():
    cfg = _enable(flows.default_flow_config(), flows.ACTIVITY_STYGIAN)
    sty = {
        "name": "「幽境危战」紊乱地脉挑战",
        "startTime": "2026-12-23T10:00:00",
        "endTime": "2027-01-26T03:59:59",
    }
    now = datetime(2026, 12, 26, 23, 0, tzinfo=CST)
    # 默认：活动命中但无严格原生能力 -> 只跳过活动；日常跑；自由关
    plan = flows.build_run_plan(cfg, _snapshot(sty), now, None)
    assert plan["flows"]["activity"]["action"] == "skip"
    assert plan["flows"]["activity"]["reason"] == "activity_executor_unavailable"
    assert plan["flows"]["activity"]["plannedActivityKind"] == flows.ACTIVITY_STYGIAN
    assert plan["flows"]["free_before"]["action"] == "skip"
    assert plan["flows"]["free_before"]["reason"] == "flow_disabled"
    assert plan["flows"]["daily"]["action"] == "run"
    assert plan["flows"]["free"]["action"] == "skip"
    assert plan["normalBgiLaunches"] == 1
    assert tuple(plan["flows"]) == flows.FLOW_ORDER
    # 模拟上游严格能力到位后：活动、自由前、日常、自由后各启动一次 = 4
    cfg_full = json.loads(json.dumps(cfg))
    cfg_full["freeBefore"]["enabled"] = True
    cfg_full["freeBefore"]["items"] = [
        {"kind": "scriptgroup", "name": "BeforeA", "enabled": True}
    ]
    cfg_full["free"]["enabled"] = True
    cfg_full["free"]["items"] = [
        {"kind": "scriptgroup", "name": "AfterA", "enabled": True}
    ]
    caps = {"activity_only_resin_plan": True, "requires_known_event_claims": True}
    plan = flows.build_run_plan(cfg_full, _snapshot(sty), now, caps)
    assert [plan["flows"][k]["action"] for k in flows.FLOW_ORDER] == [
        "run",
        "run",
        "run",
        "run",
    ]
    assert plan["normalBgiLaunches"] == 4
    assert [item["name"] for item in plan["flows"]["free_before"]["items"]] == [
        "BeforeA"
    ]
    assert [item["name"] for item in plan["flows"]["free"]["items"]] == ["AfterA"]
    assert plan["flows"]["free_before"]["engine"] == "mas_execution_layer"
    assert plan["flows"]["free"]["engine"] == "mas_execution_layer"
    assert plan["flows"]["daily"]["steps"][-3:] == [
        {"kind": "reward", "reward": "mail"},
        {"kind": "reward", "reward": "serenitea"},
        {"kind": "reward", "reward": "daily"},
    ]
    # 全部关闭时 0 次，不隐式回退旧队列/原生
    cfg_off = json.loads(json.dumps(cfg))
    cfg_off["activity"]["enabled"] = False
    cfg_off["daily"]["enabled"] = False
    plan = flows.build_run_plan(cfg_off, None, now, caps)
    assert plan["normalBgiLaunches"] == 0
    assert all(plan["flows"][k]["action"] == "skip" for k in flows.FLOW_ORDER)
    # 只启用自由前（非空）时只计 1 次启动，且跳过原因区分“关闭”和“空队列”。
    cfg_before_only = json.loads(json.dumps(cfg_off))
    cfg_before_only["freeBefore"] = {
        "enabled": True,
        "items": [{"kind": "js", "name": "OnlyBefore", "enabled": True}],
    }
    plan = flows.build_run_plan(cfg_before_only, None, now, caps)
    assert plan["flows"]["free_before"]["action"] == "run"
    assert plan["flows"]["free"]["action"] == "skip"
    assert plan["normalBgiLaunches"] == 1


def test_flow_result_model_and_account_aggregation():
    skipped = flows.result_from_plan_skip(
        "activity", {"action": "skip", "reason": "activity_executor_unavailable"}
    )
    assert skipped["status"] == "skipped" and skipped["launches"] == 0
    assert skipped["reasons"] == ["activity_executor_unavailable"]
    done = flows.make_flow_result(
        "daily", "completed", engine="native_daily_container", launches=1
    )
    partial = flows.make_flow_result(
        "free",
        "partial",
        engine="mas_execution_layer",
        launches=1,
        resource_possible=True,
    )
    assert flows.aggregate_account_status([skipped]) == "skipped"
    assert flows.aggregate_account_status([skipped, done]) == "completed"
    assert flows.aggregate_account_status([skipped, done, partial]) == "partial"
    assert (
        flows.aggregate_account_status(
            [skipped, flows.make_flow_result("daily", "failed", launches=1)]
        )
        == "failed"
    )
    assert (
        flows.aggregate_account_status(
            [flows.make_flow_result("daily", "cancelled", launches=1)]
        )
        == "cancelled"
    )
    assert flows.total_normal_launches([skipped, done, partial]) == 2
    with pytest.raises(ValueError):
        flows.make_flow_result("activity", "unknown")
    with pytest.raises(ValueError):
        flows.make_flow_result("legacy", "completed")


async def test_execute_flow_plan_order_skips_isolation_and_cancellation():
    cfg = _enable(flows.default_flow_config(), flows.ACTIVITY_STYGIAN)
    cfg["freeBefore"] = {
        "enabled": True,
        "items": [{"kind": "js", "name": "Before", "enabled": True}],
    }
    cfg["free"]["enabled"] = True
    cfg["free"]["items"] = [{"kind": "scriptgroup", "name": "A", "enabled": True}]
    sty = {
        "name": "「幽境危战」紊乱地脉挑战",
        "startTime": "2026-12-23T10:00:00",
        "endTime": "2027-01-26T03:59:59",
    }
    now = datetime(2026, 12, 27, 0, 30, tzinfo=CST)
    # 无原生能力：活动 skip；自由前/日常/自由后按固定顺序各调用一次
    plan = flows.build_run_plan(cfg, _snapshot(sty), now, None)
    calls = []

    async def free_before(entry):
        calls.append("free_before")
        return flows.make_flow_result(
            "free_before", "completed", engine=entry["engine"], launches=1
        )

    async def daily(entry):
        calls.append("daily")
        return flows.make_flow_result(
            "daily", "completed", engine=entry["engine"], launches=1
        )

    async def free(entry):
        calls.append("free")
        return flows.make_flow_result(
            "free",
            "partial",
            engine=entry["engine"],
            launches=1,
            resource_possible=True,
        )

    runners = {"free_before": free_before, "daily": daily, "free": free}
    results = await flows.execute_flow_plan(plan, runners)
    assert calls == ["free_before", "daily", "free"]
    assert [r["flow"] for r in results] == list(flows.FLOW_ORDER)
    assert [r["status"] for r in results] == [
        "skipped",
        "completed",
        "completed",
        "partial",
    ]
    assert [r["launches"] for r in results] == [0, 1, 1, 1]
    assert flows.aggregate_account_status(results) == "partial"

    # 活动有严格能力时才调用 activity runner；日常失败不阻止自由后。
    caps = {"activity_only_resin_plan": True, "requires_known_event_claims": True}
    plan2 = flows.build_run_plan(cfg, _snapshot(sty), now, caps)
    calls.clear()

    async def activity(entry):
        calls.append("activity")
        return flows.make_flow_result(
            "activity", "completed", engine=entry["engine"], launches=1
        )

    async def daily_fail(entry):
        calls.append("daily")
        return flows.make_flow_result(
            "daily",
            "failed",
            engine=entry["engine"],
            launches=1,
            resource_possible=True,
        )

    results = await flows.execute_flow_plan(
        plan2,
        {
            "activity": activity,
            "free_before": free_before,
            "daily": daily_fail,
            "free": free,
        },
    )
    assert calls == ["activity", "free_before", "daily", "free"]
    assert [r["status"] for r in results] == [
        "completed",
        "completed",
        "failed",
        "partial",
    ]
    assert flows.aggregate_account_status(results) == "partial"
    assert flows.total_normal_launches(results) == 4

    # 新增的自由（日常前）同样遵守失败隔离：它失败后日常与自由后继续执行。
    calls.clear()

    async def free_before_fail(entry):
        calls.append("free_before")
        return flows.make_flow_result(
            "free_before",
            "failed",
            engine=entry["engine"],
            launches=1,
            resource_possible=True,
        )

    plan_before_fail = flows.build_run_plan(cfg, None, now, None)
    results = await flows.execute_flow_plan(
        plan_before_fail,
        {"free_before": free_before_fail, "daily": daily, "free": free},
    )
    assert calls == ["free_before", "daily", "free"]
    assert [r["status"] for r in results] == [
        "skipped",
        "failed",
        "completed",
        "partial",
    ]
    assert flows.aggregate_account_status(results) == "partial"

    # 取消/无执行器/runner异常都不会继续后面的流程
    calls.clear()
    plan3 = flows.build_run_plan(cfg, None, now, None)

    async def boom(entry):
        calls.append("daily")
        raise RuntimeError("engine unreachable")

    results = await flows.execute_flow_plan(
        plan3, {"free_before": free_before, "daily": boom, "free": free}
    )
    assert calls == ["free_before", "daily", "free"]
    assert [r["status"] for r in results] == [
        "skipped",
        "completed",
        "failed",
        "partial",
    ]
    assert results[2]["reasons"] == ["runner_exception"]
    assert results[2]["resource_possible"] is True
    # 无 runner 的 runnable 项 -> blocked，后续 blocked
    plan4 = flows.build_run_plan(cfg, None, now, None)
    results = await flows.execute_flow_plan(plan4, {})
    assert [r["status"] for r in results] == [
        "skipped",
        "blocked",
        "blocked",
        "blocked",
    ]
    assert results[1]["reasons"] == ["no_flow_runner"]

    # 自由（日常前）被阻断：当天后续流程全部记 blocked 且不调用 runner。
    calls.clear()

    async def free_before_blocked(entry):
        calls.append("free_before")
        return flows.make_flow_result(
            "free_before", "blocked", reasons=["cleanup_failed"]
        )

    results = await flows.execute_flow_plan(
        plan4,
        {
            "free_before": free_before_blocked,
            "daily": daily,
            "free": free,
        },
    )
    assert calls == ["free_before"]
    assert [r["status"] for r in results] == [
        "skipped",
        "blocked",
        "blocked",
        "blocked",
    ]
    assert results[3]["reasons"] == ["blocked"]

    # 账号开始前已取消：首项记 cancelled，后续全部 blocked 且不调用任何 runner。
    calls.clear()
    results = await flows.execute_flow_plan(plan4, runners, is_cancelled=lambda: True)
    assert calls == []
    assert [r["status"] for r in results] == [
        "cancelled",
        "blocked",
        "blocked",
        "blocked",
    ]
