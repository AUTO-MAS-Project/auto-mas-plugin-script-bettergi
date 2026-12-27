"""三流程配置 API：旧队列无损迁移、严格保存、shared/independent 隔离。"""

from __future__ import annotations

import copy
import json

import pytest
from app.core import Config
from test_shared_config import _script_with_user

from bettergi_adapter import api_service
from bettergi_adapter.config import BetterGIUserConfig
from bettergi_adapter.tools import config_source


async def test_read_migrates_in_memory_then_save_persists_without_touching_files(
    monkeypatch, tmp_path
):
    script, user = await _script_with_user(monkeypatch, tmp_path)
    sid, uid = str(script.uid), str(user.uid)
    before = api_service.read_flows(sid, uid)
    assert before["needsMigration"] is True
    assert before["flowVersion"] == 0
    assert before["activityExecutorReady"] is False
    # 前端参数面板需要从同一次读取拿到 Plan uid → 实例名映射。
    assert json.loads(before["plan"])["steps"]
    assert [x["type"] for x in before["flows"]["daily"]["staminaOrder"]] == [
        "自动幽境危战",
        "自动地脉花",
        "自动首领讨伐",
        "自动秘境",
    ]
    # 只读不写：仍为旧版本，不直接改 BGI 安装目录
    assert user.one_dragon.flow_version == 0

    incoming = copy.deepcopy(before["flows"])
    incoming["daily"]["staminaOrder"].reverse()
    incoming["daily"]["resin"]["beforeStaminaEnabled"] = True
    incoming["daily"]["rewards"]["serenitea"] = False
    incoming["free"] = {
        "enabled": True,
        "items": [
            {"uid": 77, "kind": "scriptgroup", "name": "我的组", "enabled": True}
        ],
    }
    saved = await api_service.save_flows(sid, uid, incoming)
    assert saved["needsMigration"] is False
    assert saved["needsPolicySync"] is False
    assert saved["flowVersion"] == 2
    assert saved["flows"] == incoming
    assert user.one_dragon.flow_version == 2
    assert user.one_dragon.flows == json.dumps(
        incoming, ensure_ascii=False, separators=(",", ":")
    )
    plan = json.loads(user.one_dragon.plan)
    plan_ids = {s["uid"] for s in plan["steps"]}
    assert {x["uid"] for x in incoming["daily"]["staminaOrder"]} <= plan_ids
    assert {x["stepUid"] for x in incoming["activity"]["tasks"].values()} <= plan_ids
    assert {s["name"] for s in json.loads(saved["plan"])["steps"]} >= {
        "自动地脉花-活动-地脉移涌",
        "自动秘境-活动-盛材移涌",
        "自动幽境危战-活动-幽境危战",
    }
    # 即使旧前端或手工请求改写了活动 Plan 的次数/树脂键，save_flows 也强制归位。
    tampered = json.loads(user.one_dragon.plan)
    for step in tampered["steps"]:
        if step["name"] == "自动地脉花-活动-地脉移涌":
            step["settings"].update(
                {"count": 999, "isResinExhaustionMode": True, "useFragileResin": True}
            )
        if step["name"] == "自动秘境-活动-盛材移涌":
            step["settings"].update(
                {"originalResinUseCount": 99, "specifyResinUse": False}
            )
    user.one_dragon.plan = json.dumps(tampered, ensure_ascii=False)
    resaved = await api_service.save_flows(sid, uid, incoming)
    steps = {s["name"]: s["settings"] for s in json.loads(resaved["plan"])["steps"]}
    assert steps["自动地脉花-活动-地脉移涌"]["count"] == 3
    assert steps["自动地脉花-活动-地脉移涌"]["isResinExhaustionMode"] is False
    assert steps["自动地脉花-活动-地脉移涌"]["useFragileResin"] is False
    assert steps["自动秘境-活动-盛材移涌"]["originalResinUseCount"] == 3
    assert (
        sum(
            steps["自动秘境-活动-盛材移涌"][key]
            for key in (
                "originalResinUseCount",
                "condensedResinUseCount",
                "transientResinUseCount",
                "fragileResinUseCount",
            )
        )
        == 3
    )
    # 保存后再次读取，以持久化值为准
    assert api_service.read_flows(sid, uid)["flows"] == incoming


async def test_save_rejects_builtin_or_runtime_in_free_and_keeps_old_state(
    monkeypatch, tmp_path
):
    script, user = await _script_with_user(monkeypatch, tmp_path)
    sid, uid = str(script.uid), str(user.uid)
    base = api_service.read_flows(sid, uid)["flows"]
    before_flows = user.one_dragon.flows
    before_plan = user.one_dragon.plan
    for item in (
        {"kind": "builtin", "name": "自动秘境", "enabled": True},
        {"kind": "js", "name": "MASOneDragon"},
        {"kind": "pathing", "name": "MAS-123-执行层段1"},
    ):
        bad = copy.deepcopy(base)
        bad["free"] = {"enabled": True, "items": [item]}
        with pytest.raises(ValueError):
            await api_service.save_flows(sid, uid, bad)
        assert user.one_dragon.flow_version == 0
        assert user.one_dragon.flows == before_flows
        assert user.one_dragon.plan == before_plan

    bad = copy.deepcopy(base)
    bad["daily"]["staminaOrder"][0]["type"] = "合成树脂"
    with pytest.raises(ValueError, match="只能添加四种战斗"):
        await api_service.save_flows(sid, uid, bad)
    # 旧队列左栏“添加/复制”出的新体力实例：保存时补建独立 Plan 步骤。
    extra = copy.deepcopy(base)
    new_item = {
        "uid": "u-extra",
        "type": extra["daily"]["staminaOrder"][0]["type"],
        "enabled": True,
    }
    extra["daily"]["staminaOrder"].append(new_item)
    saved = await api_service.save_flows(sid, uid, extra)
    assert saved["flows"]["daily"]["staminaOrder"][-1] == new_item
    extra_step = next(
        s for s in json.loads(saved["plan"])["steps"] if s["uid"] == "u-extra"
    )
    assert extra_step["name"] == f"{new_item['type']}-u-extra"
    assert extra_step["settings"] == {}
    # 已有 uid 但类型不匹配仍然拒绝（不能把另一份配置伪装成该战斗类型）。
    bad = copy.deepcopy(base)
    bad["daily"]["staminaOrder"][0]["type"] = (
        "自动秘境"
        if bad["daily"]["staminaOrder"][0]["type"] != "自动秘境"
        else "自动地脉花"
    )
    with pytest.raises(ValueError, match="不存在或类型不匹配"):
        await api_service.save_flows(sid, uid, bad)


async def test_shared_account_saves_flows_in_shared_segment_and_native_rejects(
    monkeypatch, tmp_path
):
    script, user = await _script_with_user(monkeypatch, tmp_path)
    sid, uid = str(script.uid), str(user.uid)
    await user.update(BetterGIUserConfig.model_validate({"info": {"mode": "shared"}}))
    data = api_service.read_flows(sid, uid)
    incoming = copy.deepcopy(data["flows"])
    incoming["daily"]["rewards"]["mail"] = False
    saved = await api_service.save_flows(sid, uid, incoming)
    assert saved["flows"]["daily"]["rewards"]["mail"] is False
    assert script.shared.flow_version == 2
    assert json.loads(script.shared.flows) == incoming
    # 账号自己的旧 one_dragon 不被覆盖（切回独立时仍可用）
    assert user.one_dragon.flow_version == 0
    # 第二个共享账号读同一份
    _, other = await Config.add_user(sid)
    await other.update(BetterGIUserConfig.model_validate({"info": {"mode": "shared"}}))
    assert api_service.read_flows(sid, str(other.uid))["flows"] == incoming

    await other.update(BetterGIUserConfig.model_validate({"info": {"mode": "native"}}))
    with pytest.raises(ValueError, match="原生直通"):
        await api_service.save_flows(sid, str(other.uid), incoming)


async def test_flow_migration_appends_plan_to_copy_payload_but_preserves_other_fields(
    monkeypatch, tmp_path
):
    script, user = await _script_with_user(monkeypatch, tmp_path)
    sid, uid = str(script.uid), str(user.uid)
    incoming = api_service.read_flows(sid, uid)["flows"]
    await api_service.save_flows(sid, uid, incoming)
    assert user.one_dragon.party_name == ""
    # 复制到共享时新字段一起走，账号私有计数不复制
    stats = await api_service.copy_task_config(sid, uid)
    assert stats["fields"] == len(config_source.SHARED_TASK_FIELDS) == 16
    assert script.shared.flow_version == 2
    assert json.loads(script.shared.flows) == incoming
    assert not hasattr(script.shared, "boss_claim_counts")
