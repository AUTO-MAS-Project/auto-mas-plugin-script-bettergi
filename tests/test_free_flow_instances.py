"""同源配置组在日常前/日常后自由流程中的实例键、读写与执行隔离。"""

from __future__ import annotations

import json
from uuid import uuid4

from bettergi_adapter.tools import (
    flow_runner,
    flows,
    one_dragon,
    one_dragon_bridge,
)


def test_validation_assigns_stable_independent_instance_keys_only_for_free_before():
    cfg = flows.default_flow_config()
    cfg["freeBefore"] = {
        "enabled": True,
        "items": [
            {"uid": 1, "kind": "scriptgroup", "name": "同一配置组", "enabled": True},
            {"uid": 2, "kind": "scriptgroup", "name": "同一配置组", "enabled": True},
        ],
    }
    cfg["free"] = {
        "enabled": True,
        "items": [
            {"uid": 1, "kind": "scriptgroup", "name": "同一配置组", "enabled": True},
            {"uid": 2, "kind": "scriptgroup", "name": "同一配置组", "enabled": True},
            {
                "uid": 3,
                "kind": "js",
                "name": "旧实例",
                "step": "旧实例显式键",
                "enabled": True,
            },
        ],
    }
    validated = flows.validate_flows(cfg)
    before = validated["freeBefore"]["items"]
    after = validated["free"]["items"]
    assert [item["step"] for item in before] == [
        "同一配置组-900000001",
        "同一配置组-900000002",
    ]
    # 旧 free 的持久化形状/实例键不改写：无 step 的条目仍按既有“最小 uid 用基名”规则。
    assert "step" not in after[0] and "step" not in after[1]
    assert after[2]["step"] == "旧实例显式键"
    assert flows.free_instance_names(flows.FLOW_FREE, after) == [
        "同一配置组",
        "同一配置组-2",
        "旧实例显式键",
    ]
    # 多次校验/JSON 往返后实例键稳定，不会漂移。
    assert flows.validate_flows(validated) == validated
    assert flows.validate_flows(
        json.loads(json.dumps(validated, ensure_ascii=False))
    ) == (validated)
    # 运行计划与执行层队列使用同一实例键。
    assert [
        item["step"] for item in flows.plan_free(validated, flows.FLOW_FREE_BEFORE)
    ] == [
        "同一配置组-900000001",
        "同一配置组-900000002",
    ]
    assert [item["step"] for item in flows.plan_free(validated)] == [
        "同一配置组",
        "同一配置组-2",
        "旧实例显式键",
    ]
    assert [
        row["step"] for row in flow_runner.free_queue(validated, flows.FLOW_FREE_BEFORE)
    ] == ["同一配置组-900000001", "同一配置组-900000002"]
    assert [row["step"] for row in flow_runner.free_queue(validated)] == [
        "同一配置组",
        "同一配置组-2",
        "旧实例显式键",
    ]


def test_free_before_keys_avoid_legacy_free_keys_and_reassign_duplicate_steps():
    cfg = flows.default_flow_config()
    # 旧 free 已占用基名与一个偶发同值的长数字实例键；日常前必须避开两者。
    cfg["free"]["items"] = [
        {"uid": 1, "kind": "scriptgroup", "name": "同源", "enabled": True},
        {
            "uid": 2,
            "kind": "scriptgroup",
            "name": "同源",
            "step": "同源-900000001",
            "enabled": True,
        },
    ]
    cfg["freeBefore"]["items"] = [
        {"uid": 1, "kind": "scriptgroup", "name": "同源", "enabled": True},
        # 手工误填相同实例键：校验为第二个条目改配新的唯一键。
        {
            "uid": 2,
            "kind": "scriptgroup",
            "name": "同源",
            "step": "同源-900000001",
            "enabled": True,
        },
    ]
    validated = flows.validate_flows(cfg)
    before_keys = [item["step"] for item in validated["freeBefore"]["items"]]
    assert before_keys == ["同源-900000002", "同源-900000003"]
    assert "同源-900000001" not in before_keys
    assert all(key not in {"同源", "同源-2"} for key in before_keys)
    # 再次校验保持修正后的稳定键，不反复改号。
    assert (
        flows.validate_flows(validated)["freeBefore"]["items"]
        == validated["freeBefore"]["items"]
    )


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_same_source_group_edits_reads_and_runs_with_independent_settings(
    tmp_path, monkeypatch
):
    from bettergi_adapter import api_service

    sid, uid = str(uuid4()), str(uuid4())
    monkeypatch.setattr(api_service, "_bettergi_script_config", lambda script: None)
    monkeypatch.setattr(api_service, "_bettergi_user_id", lambda *args: uid)
    monkeypatch.setattr(api_service, "_bettergi_root", lambda config: tmp_path)
    monkeypatch.setattr(api_service, "_config_owner", lambda *args: uid)

    source_name = "同一来源组"
    source_group = {
        "name": source_name,
        "index": 1,
        "config": {
            "pathingConfig": {
                "enabled": True,
                "autoFightConfig": {"timeout": 100, "strategyName": "源策略"},
            }
        },
        "projects": [
            {
                "name": "项目A",
                "type": "Javascript",
                "folderName": "Demo",
                "runNum": 1,
                "status": "Enabled",
                "schedule": "Daily",
                "jsScriptSettingsObject": {"mode": "source"},
            }
        ],
        "upstreamExtension": {"keep": True},
    }
    native_path = tmp_path / "User" / "ScriptGroup" / f"{source_name}.json"
    _write_json(native_path, source_group)

    cfg = flows.default_flow_config()
    cfg["freeBefore"]["items"] = [
        {"uid": 1, "kind": "scriptgroup", "name": source_name, "enabled": True}
    ]
    cfg["free"]["items"] = [
        {"uid": 1, "kind": "scriptgroup", "name": source_name, "enabled": True}
    ]
    cfg["freeBefore"]["enabled"] = True
    cfg["free"]["enabled"] = True
    validated = flows.validate_flows(cfg)
    before_queue = flow_runner.free_queue(validated, flows.FLOW_FREE_BEFORE)
    after_queue = flow_runner.free_queue(validated, flows.FLOW_FREE)
    before_key = before_queue[0]["step"]
    after_key = after_queue[0]["step"]
    assert before_key == f"{source_name}-900000001"
    assert after_key == source_name
    assert before_key != after_key

    # 两段右栏最初都从同一原生来源组继承内容（各自 owner 副本尚不存在）。
    before_data = api_service.read_script_group(sid, uid, name=before_key)
    after_data = api_service.read_script_group(sid, uid, name=after_key)
    assert before_data["projects"][0]["runNum"] == 1
    assert after_data["projects"][0]["runNum"] == 1

    # 先改日常前，再基于日常后的独立初始快照改另一套参数。
    before_data["projects"][0]["runNum"] = 7
    before_data["projects"][0]["jsScriptSettingsObject"] = {"mode": "before"}
    before_data["config"]["pathingConfig"]["autoFightConfig"]["timeout"] = 180
    before_saved, _ = api_service.save_script_group(
        sid, uid, name=before_key, data=before_data
    )
    after_data["projects"][0]["runNum"] = 3
    after_data["projects"][0]["jsScriptSettingsObject"] = {"mode": "after"}
    after_data["config"]["pathingConfig"]["autoFightConfig"]["timeout"] = 240
    after_saved, _ = api_service.save_script_group(
        sid, uid, name=after_key, data=after_data
    )
    assert before_saved == one_dragon.per_owner_script_group_path(sid, uid, before_key)
    assert after_saved == one_dragon.per_owner_script_group_path(sid, uid, after_key)

    # 分别回读：日常前不因日常后副本的保存而被覆盖，反之亦然。
    before_read = api_service.read_script_group(sid, uid, name=before_key)
    after_read = api_service.read_script_group(sid, uid, name=after_key)
    assert before_read["projects"][0]["runNum"] == 7
    assert before_read["projects"][0]["jsScriptSettingsObject"] == {"mode": "before"}
    assert before_read["config"]["pathingConfig"]["autoFightConfig"]["timeout"] == 180
    assert after_read["projects"][0]["runNum"] == 3
    assert after_read["projects"][0]["jsScriptSettingsObject"] == {"mode": "after"}
    assert after_read["config"]["pathingConfig"]["autoFightConfig"]["timeout"] == 240
    # 原生来源组零改动；自动生成的日常前实例副本不混入可选配置组列表。
    assert json.loads(native_path.read_text(encoding="utf-8")) == source_group
    assert one_dragon.list_user_script_group_names(sid, uid, owner=uid) == [source_name]

    # 实际执行物化各取自己的参数：同一来源组在前后两段跑出两套配置。
    before_segments = one_dragon_bridge.build_execution_segments(
        root_path=tmp_path,
        script_id=sid,
        user_id=uid,
        queue=before_queue,
        plan_steps=[],
        custom_kinds=flow_runner.FREE_EXEC_KINDS,
        owner=uid,
    )
    after_segments = one_dragon_bridge.build_execution_segments(
        root_path=tmp_path,
        script_id=sid,
        user_id=uid,
        queue=after_queue,
        plan_steps=[],
        custom_kinds=flow_runner.FREE_EXEC_KINDS,
        owner=uid,
    )
    assert len(before_segments) == len(after_segments) == 1
    before_project = before_segments[0]["projects"][0]
    after_project = after_segments[0]["projects"][0]
    assert before_project["runNum"] == 7
    assert before_project["jsScriptSettingsObject"] == {"mode": "before"}
    assert (
        before_segments[0]["config"]["pathingConfig"]["autoFightConfig"]["timeout"]
        == 180
    )
    assert after_project["runNum"] == 3
    assert after_project["jsScriptSettingsObject"] == {"mode": "after"}
    assert (
        after_segments[0]["config"]["pathingConfig"]["autoFightConfig"]["timeout"]
        == 240
    )
