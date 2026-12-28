"""三流程 v2 运行事务的离线验证：不启动 BGI、不读写真实账号目录。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from bettergi_adapter.tools import flow_runner, flows, one_dragon, one_dragon_bridge
from bettergi_adapter.tools.flow_materializer import build_daily_plan, inject_into_slot
from bettergi_adapter.tools.one_dragon_plan import parse_one_dragon_plan

SCRIPT = "00000000-0000-0000-0000-000000000001"
USER = "11111111-1111-1111-1111-111111111111"
GROUP = "MAS-11111111-执行层段1"


def _flow_config() -> dict:
    cfg = flows.default_flow_config()
    cfg["daily"]["staminaOrder"] = [
        {"uid": "uid-domain", "type": "自动秘境", "enabled": True},
        {"uid": "uid-boss-off", "type": "自动首领讨伐", "enabled": False},
    ]
    cfg["daily"]["resin"] = {"enabled": True, "beforeStaminaEnabled": True}
    cfg["free"] = {
        "enabled": True,
        "items": [
            {"uid": 7, "kind": "scriptgroup", "name": "我的配置组", "enabled": True}
        ],
    }
    return flows.validate_flows(cfg)


def _plan() -> list[dict]:
    return parse_one_dragon_plan(
        json.dumps(
            {
                "version": 1,
                "steps": [
                    {
                        "uid": "uid-domain",
                        "kind": "builtin",
                        "name": "自动秘境",
                        "enabled": False,
                        "settings": {"domainName": "影蚀的遗伤", "partyName": "测试队"},
                    },
                    {
                        "uid": "uid-boss-off",
                        "kind": "builtin",
                        "name": "自动首领讨伐",
                        "enabled": True,
                        "settings": {"bossName": "浪涛锚定者"},
                    },
                ],
            },
            ensure_ascii=False,
        )
    )


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _seed_owner_cache(tmp_path: Path) -> Path:
    path = one_dragon.per_owner_one_dragon_path(
        SCRIPT, USER, one_dragon.launch_slot_name()
    )
    # 故意写成被 BGI 裁剪后的空任务表：运行期不得把它当作任务来源，也不得写回。
    _write_json(
        path,
        {
            "TaskEnabledList": {},
            "TaskOrder": [],
            "TaskDefinitions": {},
            "Name": "MAS独立配置",
            "CraftingBenchCountry": "璃月",
            "MinResinToKeep": 77,
            "DailyRewardPartyName": "每日队",
        },
    )
    return path


def test_select_daily_stamina_steps_uses_v2_order_and_plan_uid(tmp_path):
    cfg = _flow_config()
    steps = flow_runner.select_daily_stamina_steps(cfg, _plan())
    assert [(s["uid"], s["name"]) for s in steps] == [("uid-domain", "自动秘境")]
    # v2 行启用即运行，Plan 里的旧 enabled=False 不能覆盖行开关。
    assert steps[0]["enabled"] is True
    assert steps[0]["settings"]["domainName"] == "影蚀的遗伤"
    queue = flow_runner.daily_stamina_queue(steps)
    assert queue == [
        {
            "kind": "builtin",
            "name": "自动秘境",
            "enabled": True,
            "planUid": "uid-domain",
        }
    ]

    broken = json.loads(json.dumps(cfg))
    broken["daily"]["staminaOrder"][0]["uid"] = "missing-uid"
    with pytest.raises(ValueError, match="不存在"):
        flow_runner.select_daily_stamina_steps(broken, _plan())

    wrong_type = json.loads(json.dumps(cfg))
    wrong_type["daily"]["staminaOrder"][0]["type"] = "自动地脉花"
    with pytest.raises(ValueError, match="类型不匹配"):
        flow_runner.select_daily_stamina_steps(wrong_type, _plan())


def test_daily_orders_follow_fixed_outer_order():
    steps = flow_runner.flows.plan_daily(_flow_config())
    orders = flow_runner.daily_orders_from_steps(steps)
    assert orders["before_resin"] is True
    assert orders["normal_resin"] is True
    assert orders["rewards"] == ["领取邮件", "领取尘歌壶奖励", "领取每日奖励"]
    assert flow_runner.native_task_names_from_orders(orders) == [
        "合成树脂",
        "领取邮件",
        "领取尘歌壶奖励",
        "领取每日奖励",
    ]
    assert [s["kind"] for s in steps] == [
        "resin",
        "stamina",
        "resin",
        "reward",
        "reward",
        "reward",
    ]


def test_prepare_daily_run_is_transactional_and_never_writes_owner(tmp_path):
    root = tmp_path / "bgi"
    root.mkdir()
    owner_cache = _seed_owner_cache(tmp_path)
    owner_digest = hashlib.sha256(owner_cache.read_bytes()).hexdigest()

    # 运行前已有槽位/旁路文件/旧全局设置：清理必须逐字节恢复，而不是一律删除。
    slot_path = one_dragon.one_dragon_slot_path(root)
    _write_json(
        slot_path,
        {
            "TaskOrder": ["old"],
            "TaskDefinitions": {"old": "领取邮件"},
            "TaskEnabledList": {"old": True},
            "Name": "旧槽位",
        },
    )
    paths = one_dragon.runtime_slot_paths(root, SCRIPT)
    paths["owner"].parent.mkdir(parents=True, exist_ok=True)
    paths["owner"].write_text("old-owner-marker", encoding="utf-8")
    paths["backup"].write_text('{"old":"backup"}', encoding="utf-8")
    globals_path = root / "User" / "config.json"
    _write_json(
        globals_path,
        {
            "autoFightConfig": {
                "strategyName": "旧策略",
                "finishDetectConfig": {"check": True},
            },
            "autoLeyLineOutcropConfig": {
                "Team": "旧花队",
                "fightConfig": {"strategyName": "旧花策略"},
            },
            "autoStygianOnslaughtConfig": {
                "fightTeamName": "旧幽队",
                "strategyName": "旧幽策略",
            },
            "autoBossConfig": {"strategyName": "旧首领策略"},
            "autoDomainConfig": {"partyName": "旧队"},
            "otherKey": {"mustStay": True},
        },
    )
    globals_before = json.loads(globals_path.read_text(encoding="utf-8"))
    slot_before = slot_path.read_bytes()
    marker_before = paths["owner"].read_bytes()
    backup_before = paths["backup"].read_bytes()

    cfg = _flow_config()
    settings = one_dragon.read_user_one_dragon_settings(
        root, SCRIPT, USER, one_dragon.launch_slot_name(), owner=USER
    )
    assert settings["CraftingBenchCountry"] == "璃月"
    run = flow_runner.prepare_daily_run(
        root,
        script_id=SCRIPT,
        user_id=USER,
        owner=USER,
        daily_steps=flows.plan_daily(cfg),
        stamina_segments=[
            {
                "projects": [
                    {"name": "体力验证", "type": "JS", "folderName": "MASOneDragon"}
                ]
            }
        ],
        native_settings=settings,
        party_name="通用队",
        daily_reward_party_name="每日队",
        auto_boss_strategy_name="通用策略",
        drop_statistics_enabled=True,
    )
    try:
        group = GROUP
        assert run.slot == one_dragon.launch_slot_name()
        assert run.tasks == [
            "合成树脂",
            group,
            "合成树脂",
            "领取邮件",
            "领取尘歌壶奖励",
            "领取每日奖励",
        ]
        assert [item["kind"] for item in run.task_descriptors] == [
            "native",
            "embedded_group",
            "native",
            "native",
            "native",
            "native",
        ]
        assert run.task_descriptors[1]["display_name"] == "日常体力作战"
        assert [p.name for p in run.created_groups] == [f"{group}.json"]
        assert (root / "User" / "ScriptGroup" / f"{group}.json").is_file()
        assert (root / "User" / "JsScript" / "MASOneDragon" / "main.js").is_file()

        slot = one_dragon.load_one_dragon(root, one_dragon.launch_slot_name())
        names = [slot["TaskDefinitions"][uid] for uid in slot["TaskOrder"]]
        assert names == run.tasks
        assert slot["NextTaskId"] == ""
        assert slot["CompletionAction"] == "无"
        resin_uids = [
            uid
            for uid in slot["TaskOrder"]
            if slot["TaskDefinitions"][uid] == "合成树脂"
        ]
        assert len(resin_uids) == 2 and len(set(resin_uids)) == 2
        assert all(slot["TaskEnabledList"][uid] is True for uid in slot["TaskOrder"])
        # 原生右栏设置从只读 owner 副本带入，而不是用模板默认值覆盖掉。
        assert slot["CraftingBenchCountry"] == "璃月"
        assert slot["MinResinToKeep"] == 77
        assert slot["CompletionAction"] == "无"

        assert hashlib.sha256(owner_cache.read_bytes()).hexdigest() == owner_digest
        assert run.receipt.owner_cache_unchanged()
        # 全局叶子已按 MAS 账号配置物化（供容器内嵌体力组读取）。
        globals_now = json.loads(globals_path.read_text(encoding="utf-8-sig"))
        assert globals_now["autoFightConfig"]["strategyName"] == "通用策略"
        assert globals_now["autoLeyLineOutcropConfig"]["Team"] == "通用队"
        assert globals_now["autoStygianOnslaughtConfig"]["fightTeamName"] == "通用队"
        assert globals_now["autoBossConfig"]["strategyName"] == "通用策略"
        # 奖励识别只在本次日常物化事务内强制打开；返回前随回执恢复。
        assert globals_now["autoDomainConfig"]["rewardRecognitionEnabled"] is True
        # 原生一条龙自己的 autoDomainConfig.partyName 不由通用队覆盖。
        assert globals_now["autoDomainConfig"]["partyName"] == "旧队"
    finally:
        assert run.cleanup() == []

    assert slot_path.read_bytes() == slot_before
    assert paths["owner"].read_bytes() == marker_before
    assert paths["backup"].read_bytes() == backup_before
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()
    assert json.loads(globals_path.read_text(encoding="utf-8-sig")) == globals_before
    assert hashlib.sha256(owner_cache.read_bytes()).hexdigest() == owner_digest
    # 幂等：第二次清理不报错、不重复改写。
    assert run.cleanup() == []
    assert slot_path.read_bytes() == slot_before


def test_prepare_daily_run_failure_restores_files_and_globals(tmp_path, monkeypatch):
    root = tmp_path / "bgi"
    root.mkdir()
    owner_cache = _seed_owner_cache(tmp_path)
    owner_digest = hashlib.sha256(owner_cache.read_bytes()).hexdigest()
    slot_path = one_dragon.one_dragon_slot_path(root)
    _write_json(
        slot_path, {"TaskOrder": [], "TaskDefinitions": {}, "TaskEnabledList": {}}
    )
    slot_before = slot_path.read_bytes()
    globals_path = root / "User" / "config.json"
    globals_payload = {"autoFightConfig": {"strategyName": "旧策略"}}
    _write_json(globals_path, globals_payload)

    monkeypatch.setattr(
        flow_runner,
        "materialize_daily_slot",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("模拟物化失败")),
    )
    with pytest.raises(RuntimeError, match="模拟物化失败"):
        flow_runner.prepare_daily_run(
            root,
            script_id=SCRIPT,
            user_id=USER,
            owner=USER,
            daily_steps=flows.plan_daily(_flow_config()),
            stamina_segments=[{"projects": [{"name": "体力验证"}]}],
            party_name="通用队",
        )
    assert slot_path.read_bytes() == slot_before
    assert json.loads(globals_path.read_text(encoding="utf-8-sig")) == globals_payload
    assert hashlib.sha256(owner_cache.read_bytes()).hexdigest() == owner_digest
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()


def test_cleanup_never_overwrites_concurrent_owner_edit(tmp_path):
    """owner 缓存是用户/编辑器权威源：回执只监测摘要，绝不回写覆盖运行期编辑。"""

    root = tmp_path / "bgi"
    root.mkdir()
    owner_cache = _seed_owner_cache(tmp_path)
    settings = one_dragon.read_user_one_dragon_settings(
        root, SCRIPT, USER, one_dragon.launch_slot_name(), owner=USER
    )
    run = flow_runner.prepare_daily_run(
        root,
        script_id=SCRIPT,
        user_id=USER,
        owner=USER,
        daily_steps=flows.plan_daily(_flow_config()),
        stamina_segments=[],
        native_settings=settings,
    )
    edited = owner_cache.read_bytes() + b"\n"
    owner_cache.write_bytes(edited)
    assert run.cleanup() == []
    assert owner_cache.read_bytes() == edited
    assert not one_dragon.one_dragon_slot_path(root).exists()


def test_write_free_run_restores_existing_files_and_cleans_new_files(tmp_path):
    root = tmp_path / "bgi"
    root.mkdir()
    paths = one_dragon_bridge.execution_group_paths(root, USER, 2)
    paths[0].parent.mkdir(parents=True, exist_ok=True)
    paths[0].write_bytes(b"previous-sentinel")
    segments = [
        {"projects": [{"name": "自定义一", "type": "JS", "folderName": "x"}]},
        {"projects": [{"name": "自定义二", "type": "JS", "folderName": "y"}]},
    ]
    run = flow_runner.write_free_run(root, USER, segments)
    try:
        assert run.group_names == [p.stem for p in paths]
        assert all(p.is_file() for p in paths)
    finally:
        assert run.cleanup() == []
    assert paths[0].read_bytes() == b"previous-sentinel"
    assert not paths[1].exists()


def test_write_free_run_failure_restores_sentinel(tmp_path, monkeypatch):
    root = tmp_path / "bgi"
    root.mkdir()
    paths = one_dragon_bridge.execution_group_paths(root, USER, 1)
    paths[0].parent.mkdir(parents=True, exist_ok=True)
    paths[0].write_bytes(b"previous-sentinel")
    real_write = one_dragon_bridge.write_execution_groups

    def broken_write(root_path, user_id, segments):
        paths[0].write_bytes(b"partial-write")
        raise RuntimeError("模拟写入失败")

    monkeypatch.setattr(one_dragon_bridge, "write_execution_groups", broken_write)
    with pytest.raises(RuntimeError, match="模拟写入失败"):
        flow_runner.write_free_run(root, USER, [{"projects": []}])
    monkeypatch.setattr(one_dragon_bridge, "write_execution_groups", real_write)
    assert paths[0].read_bytes() == b"previous-sentinel"


def test_inject_forces_next_task_empty_and_never_closes_game():
    plan = build_daily_plan(
        {
            "before_resin": True,
            "stamina_groups": ["MAS-x-执行层段1"],
            "normal_resin": True,
            "rewards": ["领取邮件"],
        }
    )
    slot = {
        "TaskOrder": ["r"],
        "TaskEnabledList": {"r": True},
        "TaskDefinitions": {"r": "合成树脂"},
        "NextTaskId": "some-other-task",
        "CompletionAction": "关闭游戏",
        "Name": "MAS独立配置",
    }
    out = inject_into_slot(slot, plan)
    assert out["NextTaskId"] == ""
    assert out["CompletionAction"] == "无"
    names = [out["TaskDefinitions"][uid] for uid in out["TaskOrder"]]
    assert names == ["合成树脂", "MAS-x-执行层段1", "合成树脂", "领取邮件"]
    assert out["TaskOrder"][0] != out["TaskOrder"][2]
    # 输入副本不被修改。
    assert slot["NextTaskId"] == "some-other-task"
    assert slot["CompletionAction"] == "关闭游戏"
