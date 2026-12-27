"""生产运行投影：v2 是唯一输入，旧队列中的诱饵任务不得进入本次运行。"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from bettergi_adapter.tools import flows
from bettergi_adapter.tools.flow_projection import project_runtime_fields


def _fields():
    cfg = flows.default_flow_config()
    cfg["activity"]["enabled"] = True
    cfg["activity"]["tasks"][flows.ACTIVITY_STYGIAN]["enabled"] = True
    cfg["daily"]["staminaOrder"] = [
        {"uid": "daily-domain", "type": "自动秘境", "enabled": True},
        {"uid": "daily-leyline-off", "type": "自动地脉花", "enabled": False},
    ]
    cfg["daily"]["resin"] = {"enabled": True, "beforeStaminaEnabled": True}
    cfg["free"] = {"enabled": True, "items": [
        {"uid": 1, "kind": "scriptgroup", "name": "我的配置组", "enabled": True},
        {"uid": 2, "kind": "js", "name": "停用脚本", "enabled": False},
    ]}
    plan = {"version": 1, "steps": [
        {"uid": "daily-domain", "kind": "builtin", "name": "自动秘境", "enabled": False,
         "settings": {"domainName": "影蚀的遗伤"}},
        {"uid": "daily-leyline-off", "kind": "builtin", "name": "自动地脉花", "enabled": True, "settings": {}},
        {"uid": "old-poison", "kind": "builtin", "name": "自动幽境危战", "enabled": True, "settings": {}},
    ]}
    return SimpleNamespace(
        flow_version=2, flows=json.dumps(cfg, ensure_ascii=False), plan=json.dumps(plan),
        queue=json.dumps([{"kind": "builtin", "name": "自动幽境危战", "uid": 9}]),
        groups=["自动幽境危战", "自动首领讨伐", "合成树脂"],
        if_use_custom_groups=True, custom_groups="[]", use_execution_layer=True,
        party_name="", daily_reward_party_name="", auto_boss_strategy_name="",
    )


def test_v2_projection_ignores_poisoned_legacy_queue_and_plan():
    proj = project_runtime_fields(_fields())
    assert proj is not None
    queue = json.loads(proj.fields.queue)
    assert [(r["name"], r.get("planUid")) for r in queue] == [
        ("自动秘境", "daily-domain"), ("合成树脂", None), ("领取邮件", None),
        ("领取尘歌壶奖励", None), ("领取每日奖励", None), ("我的配置组", None),
    ]
    plan = json.loads(proj.fields.plan)
    assert [(s["uid"], s["enabled"]) for s in plan["steps"]] == [
        ("daily-domain", True), ("daily-leyline-off", False),
    ]
    assert "自动幽境危战" not in proj.fields.groups
    assert proj.fields.groups == ["自动秘境", "合成树脂", "领取邮件", "领取尘歌壶奖励", "领取每日奖励"]
    assert proj.pre_resin_enabled is True
    assert any("活动流程" in x for x in proj.warnings)


def test_disabled_daily_and_free_emit_no_old_work_and_invalid_aborts():
    fields = _fields()
    cfg = json.loads(fields.flows)
    cfg["daily"]["enabled"] = False
    cfg["free"]["enabled"] = False
    fields.flows = json.dumps(cfg)
    proj = project_runtime_fields(fields)
    assert json.loads(proj.fields.queue) == []
    fields.flows = "{broken"
    with pytest.raises(ValueError, match="三流程配置无效"):
        project_runtime_fields(fields)


def test_native_container_places_resin_before_and_normal_after_stamina_group():
    from bettergi_adapter.tools.flow_projection import embed_daily_container
    native = {
        "TaskOrder": ["resin", "mail", "teapot", "daily"],
        "TaskDefinitions": {"resin": "合成树脂", "mail": "领取邮件", "teapot": "领取尘歌壶奖励", "daily": "领取每日奖励"},
        "TaskEnabledList": {"resin": True, "mail": True, "teapot": True, "daily": True},
        "NextTaskId": 10,
    }
    built = embed_daily_container(native, ["MAS-x-执行层段1"], before_resin=True)
    names = [built["TaskDefinitions"][uid] for uid in built["TaskOrder"]]
    assert names == ["合成树脂", "MAS-x-执行层段1", "合成树脂", "领取邮件", "领取尘歌壶奖励", "领取每日奖励"]
    assert built["TaskOrder"][0] != built["TaskOrder"][2]
    assert all(built["TaskEnabledList"][uid] for uid in built["TaskOrder"])
    assert built["NextTaskId"] == 12
    plain = embed_daily_container(native, ["MAS-x-执行层段1"], before_resin=False)
    assert [plain["TaskDefinitions"][uid] for uid in plain["TaskOrder"]][:2] == ["MAS-x-执行层段1", "合成树脂"]
