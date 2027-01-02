"""v2 生产接线（AutoProxy）离线联调：不启动 BGI / 游戏，不触碰真实账号目录。"""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bettergi_adapter.AutoProxy import AutoProxyTask, FailureReplay
from bettergi_adapter.tools import (
    autofight,
    boss_claim,
    flow_runner,
    flow_runtime,
    flows,
    one_dragon,
)
from bettergi_adapter.tools.one_dragon_plan import parse_one_dragon_plan
from bettergi_adapter.tools.run_report import step_warning_messages

SCRIPT = "00000000-0000-0000-0000-000000000001"
USER = "11111111-1111-1111-1111-111111111111"
GROUP = "MAS-11111111-执行层段1"


def _flow_config(with_free: bool = False, with_free_before: bool = False) -> dict:
    cfg = flows.default_flow_config()
    cfg["daily"]["staminaOrder"] = [
        {"uid": "uid-domain", "type": "自动秘境", "enabled": True},
    ]
    cfg["daily"]["resin"] = {"enabled": True, "beforeStaminaEnabled": True}
    cfg["free"] = {
        "enabled": with_free,
        "items": (
            [{"uid": 7, "kind": "scriptgroup", "name": "我的配置组", "enabled": True}]
            if with_free
            else []
        ),
    }
    cfg["freeBefore"] = {
        "enabled": with_free_before,
        "items": (
            [
                {
                    "uid": 8,
                    "kind": "scriptgroup",
                    "name": "日常前配置组",
                    "enabled": True,
                }
            ]
            if with_free_before
            else []
        ),
    }
    return flows.validate_flows(cfg)


def _plan_steps() -> list[dict]:
    return parse_one_dragon_plan(
        json.dumps(
            {
                "version": 1,
                "steps": [
                    {
                        "uid": "uid-domain",
                        "kind": "builtin",
                        "name": "自动秘境",
                        "enabled": True,
                        "settings": {"domainName": "影蚀的遗伤", "partyName": "测试队"},
                    },
                ],
            },
            ensure_ascii=False,
        )
    )


def _owner_cache(tmp_path: Path) -> Path:
    path = one_dragon.per_owner_one_dragon_path(
        SCRIPT, USER, one_dragon.launch_slot_name()
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "TaskEnabledList": {},
                "TaskOrder": [],
                "TaskDefinitions": {},
                "CraftingBenchCountry": "璃月",
                "MinResinToKeep": 88,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


def _globals_doc() -> dict:
    return {
        "autoFightConfig": {"strategyName": "旧策略"},
        "autoLeyLineOutcropConfig": {
            "Team": "旧花队",
            "fightConfig": {"strategyName": "旧花策略"},
        },
        "autoStygianOnslaughtConfig": {
            "fightTeamName": "旧幽队",
            "strategyName": "旧幽策略",
        },
        "autoBossConfig": {"strategyName": "旧首领策略"},
        "otherKey": {"keep": True},
    }


def _worker(tmp_path: Path, cfg: dict) -> tuple[AutoProxyTask, Path, Path]:
    root = tmp_path / "bgi"
    root.mkdir(exist_ok=True)
    owner_cache = _owner_cache(tmp_path)
    globals_path = root / "User" / "config.json"
    globals_path.parent.mkdir(parents=True, exist_ok=True)
    globals_path.write_text(
        json.dumps(_globals_doc(), ensure_ascii=False), encoding="utf-8"
    )
    steps = flow_runner.select_daily_stamina_steps(cfg, _plan_steps())
    worker = object.__new__(AutoProxyTask)
    worker._flow_v2 = True
    worker.flow_config = cfg
    worker.script_root_path = root
    worker.script_info = SimpleNamespace(script_id=SCRIPT, set_log=AsyncMock())
    worker.cur_user_item = SimpleNamespace(
        user_id=USER, name="测试账号", set_state=AsyncMock()
    )
    worker.config_owner = USER
    worker.od_fields = SimpleNamespace(
        party_name="",
        daily_reward_party_name="",
        auto_boss_strategy_name="",
        auto_fight_defaults="{}",
    )
    worker.use_mas_config = True
    worker.use_teams = False
    worker.advanced_strategies = []
    worker.advanced_step_profiles = {"uid-domain": "默认高级策略"}
    worker.exec_plan_steps = steps
    worker.daily_stamina_queue = flow_runner.daily_stamina_queue(steps)
    worker.default_strategy_path = ""
    worker.drop_statistics_enabled = False
    worker._v2_launch_started = False
    worker._exec_launch_started = False
    worker._exec_stop_confirmed = False
    worker._v2_pending_receipts = []
    worker._reseed_global_config = None
    worker._replay = FailureReplay()
    worker.cancelled = False
    worker.script_config = SimpleNamespace(
        run=SimpleNamespace(failure_replay_enabled=False)
    )
    worker.execution_failure_summary = ""
    worker.partial_failed_steps = 0
    worker.run_complete = False
    worker._record_boss_claims = AsyncMock()
    worker.kill_managed_process = AsyncMock(return_value=True)
    worker._push_dispatch_log = AsyncMock()
    worker.cur_user_log = SimpleNamespace(content=[], status="Success!")
    return worker, root, owner_cache


async def test_daily_runner_embeds_stamina_group_then_cleans_everything(tmp_path):
    cfg = _flow_config()
    worker, root, owner_cache = _worker(tmp_path, cfg)
    owner_digest = hashlib.sha256(owner_cache.read_bytes()).hexdigest()
    globals_path = root / "User" / "config.json"
    globals_before = json.loads(globals_path.read_text(encoding="utf-8"))
    observed: dict = {}

    async def fake_launch(phase: str):
        assert phase == "一条龙"
        slot = one_dragon.load_one_dragon(root, one_dragon.launch_slot_name())
        observed["names"] = [slot["TaskDefinitions"][uid] for uid in slot["TaskOrder"]]
        observed["next"] = slot["NextTaskId"]
        observed["completion"] = slot["CompletionAction"]
        observed["country"] = slot["CraftingBenchCountry"]
        observed["min_keep"] = slot["MinResinToKeep"]
        resin_uids = [
            uid
            for uid in slot["TaskOrder"]
            if slot["TaskDefinitions"][uid] == "合成树脂"
        ]
        observed["resin_uids"] = resin_uids
        observed["group_exists"] = (
            root / "User" / "ScriptGroup" / f"{GROUP}.json"
        ).is_file()
        worker._v2_launch_started = True
        worker.cur_user_log = SimpleNamespace(
            content=["MAS_STEP_DONE: uid-domain 自动秘境-测试"], status="Success!"
        )
        return True, True

    worker._launch_v2_native_once = fake_launch
    proxy_module = importlib.import_module("bettergi_adapter.AutoProxy")
    log_lines: list[str] = []
    sink = proxy_module.logger.add(
        lambda message: log_lines.append(str(message)), level="INFO"
    )
    try:
        result = await worker._run_daily_flow_v2(
            {
                "action": "run",
                "engine": "native_daily_container",
                "steps": flows.plan_daily(cfg),
            }
        )
    finally:
        proxy_module.logger.remove(sink)
    task_order_line = next(
        (line for line in log_lines if "三流程日常容器 TaskOrder:" in line), ""
    )
    assert "%s" not in task_order_line
    assert f"合成树脂 → {GROUP} → 合成树脂 → 领取邮件" in task_order_line
    assert result["flow"] == "daily"
    assert result["status"] == "completed"
    assert result["engine"] == "native_daily_container"
    assert result["launches"] == 1
    assert result["resource_possible"] is True
    assert result["warnings"] == []
    assert observed["names"] == [
        "合成树脂",
        GROUP,
        "合成树脂",
        "领取邮件",
        "领取尘歌壶奖励",
        "领取每日奖励",
    ]
    assert len(observed["resin_uids"]) == 2
    assert len(set(observed["resin_uids"])) == 2
    assert observed["next"] == ""
    assert observed["completion"] == "无"
    assert observed["country"] == "璃月"
    assert observed["min_keep"] == 88
    assert observed["group_exists"] is True

    # 流程返回时，槽位/执行层组/全局叶子已经按回执恢复；owner 缓存始终未改。
    assert not one_dragon.one_dragon_slot_path(root).exists()
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()
    assert json.loads(globals_path.read_text(encoding="utf-8-sig")) == globals_before
    assert hashlib.sha256(owner_cache.read_bytes()).hexdigest() == owner_digest
    assert worker._v2_daily_task_names == [
        "合成树脂",
        "合成树脂",
        "领取邮件",
        "领取尘歌壶奖励",
        "领取每日奖励",
    ]
    assert worker._reseed_global_config is None
    worker._record_boss_claims.assert_awaited_once()


@pytest.mark.parametrize("mode", ["failed", "raises"])
async def test_daily_runner_failure_still_cleans_and_reports_resource_possible(
    tmp_path, mode
):
    cfg = _flow_config()
    worker, root, owner_cache = _worker(tmp_path, cfg)
    owner_digest = hashlib.sha256(owner_cache.read_bytes()).hexdigest()
    globals_before = json.loads(
        (root / "User" / "config.json").read_text(encoding="utf-8")
    )

    async def fake_launch(phase: str):
        slot = one_dragon.load_one_dragon(root, one_dragon.launch_slot_name())
        assert slot  # 已在运行期物化
        worker._v2_launch_started = True
        worker.cur_user_log = SimpleNamespace(content=[], status="模拟失败")
        if mode == "raises":
            raise RuntimeError("模拟监控异常")
        return True, False

    worker._launch_v2_native_once = fake_launch
    result = await worker._run_daily_flow_v2(
        {
            "action": "run",
            "engine": "native_daily_container",
            "steps": flows.plan_daily(cfg),
        }
    )
    assert result["status"] == "failed"
    assert result["launches"] == 1
    assert result["resource_possible"] is True
    assert "engine_failed" in result["reasons"]
    if mode == "raises":
        assert any(
            "RuntimeError: 模拟监控异常" in w for w in result["operational_issues"]
        )
    assert result["warnings"] == []
    assert not one_dragon.one_dragon_slot_path(root).exists()
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()
    assert (
        json.loads((root / "User" / "config.json").read_text(encoding="utf-8-sig"))
        == globals_before
    )
    assert hashlib.sha256(owner_cache.read_bytes()).hexdigest() == owner_digest


async def test_daily_runner_refuses_conflicting_advanced_globals_before_launch(
    tmp_path,
):
    cfg = _flow_config()
    worker, root, _owner = _worker(tmp_path, cfg)
    worker._v2_advanced_global_plan = lambda: (
        [],
        ["autoFightConfig.lockLostWaitTime: 队A/自动秘境=5 与 队B/自动秘境=9 不一致"],
    )
    worker._launch_v2_native_once = AsyncMock()
    result = await worker._run_daily_flow_v2(
        {
            "action": "run",
            "engine": "native_daily_container",
            "steps": flows.plan_daily(cfg),
        }
    )
    assert result["status"] == "failed"
    assert result["launches"] == 0
    assert result["resource_possible"] is False
    assert result["reasons"] == ["advanced_strategy_global_conflict"]
    assert result["warnings"] == []
    assert any("lockLostWaitTime" in w for w in result["operational_issues"])
    worker._launch_v2_native_once.assert_not_awaited()
    assert not one_dragon.one_dragon_slot_path(root).exists()


def test_v2_advanced_global_plan_merges_same_profile_and_detects_conflict(tmp_path):
    cfg = _flow_config()
    worker, _root, _owner = _worker(tmp_path, cfg)
    strategies = autofight.parse_advanced_strategies(
        json.dumps(
            [
                {
                    "name": "队A",
                    "settings": {
                        "general": {"lockLostWaitTime": 5, "swimmingEnabled": True}
                    },
                },
                {
                    "name": "队B",
                    "settings": {
                        "general": {"lockLostWaitTime": 9, "swimmingEnabled": True}
                    },
                },
            ],
            ensure_ascii=False,
        )
    )

    def steps_for(mapping):
        worker.exec_plan_steps = [
            {"uid": uid, "name": name, "settings": {}}
            for uid, name in (
                ("u-domain", "自动秘境"),
                ("u-leyline", "自动地脉花"),
                ("u-boss", "自动首领讨伐"),
            )
        ]
        worker.advanced_step_profiles = dict(mapping)

    worker.advanced_strategies = strategies
    # 同一策略用于不同作用域：可合并；共享叶子值相同不构成冲突。
    steps_for({"u-domain": "队A", "u-leyline": "队A", "u-boss": "队A"})
    pairs, conflicts = worker._v2_advanced_global_plan()
    assert conflicts == []
    assert pairs == [("队A", "domain"), ("队A", "leyline"), ("队A", "boss")]
    # 两个策略对同一 autoFightConfig 叶子要求不同值：必须报冲突。
    steps_for({"u-domain": "队A", "u-leyline": "队A", "u-boss": "队B"})
    _pairs, conflicts = worker._v2_advanced_global_plan()
    assert conflicts
    assert any("lockLostWaitTime" in c for c in conflicts)
    # 只有任务级覆盖/空策略时不产生全局写入需求。
    empty = autofight.parse_advanced_strategies("[]")
    worker.advanced_strategies = empty
    steps_for(
        {
            "u-domain": "默认高级策略",
            "u-leyline": "默认高级策略",
            "u-boss": "默认高级策略",
        }
    )
    assert worker._v2_advanced_global_plan() == ([], [])


async def test_daily_runner_applies_merged_advanced_globals_and_restores(tmp_path):
    cfg = _flow_config()
    worker, root, _owner = _worker(tmp_path, cfg)
    globals_path = root / "User" / "config.json"
    original = json.loads(globals_path.read_text(encoding="utf-8"))
    original["autoFightConfig"]["swimmingEnabled"] = False
    globals_path.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
    worker.advanced_strategies = autofight.parse_advanced_strategies(
        json.dumps(
            [
                {
                    "name": "默认高级策略",
                    "settings": {"general": {"swimmingEnabled": True}},
                },
            ]
        )
    )
    worker.advanced_step_profiles = {"uid-domain": "默认高级策略"}
    seen: dict = {}

    async def fake_launch(phase: str):
        seen.update(json.loads(globals_path.read_text(encoding="utf-8-sig")))
        worker._v2_launch_started = True
        worker.cur_user_log = SimpleNamespace(content=[], status="Success!")
        return True, True

    worker._launch_v2_native_once = fake_launch
    result = await worker._run_daily_flow_v2(
        {
            "action": "run",
            "engine": "native_daily_container",
            "steps": flows.plan_daily(cfg),
        }
    )
    assert result["status"] == "completed"
    assert seen["autoFightConfig"]["swimmingEnabled"] is True
    assert "strategyName" in seen["autoFightConfig"]
    assert json.loads(globals_path.read_text(encoding="utf-8-sig")) == original


def _seed_group_copy(
    tmp_path: Path,
    name: str,
    project_name: str,
    *,
    project_type: str = "JS",
    folder_name: str = "x",
) -> None:
    path = one_dragon.per_owner_script_group_path(SCRIPT, USER, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "name": name,
                "index": 1,
                "config": {},
                "projects": [
                    {
                        "name": project_name,
                        "type": project_type,
                        "folderName": folder_name,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _seed_free_group_copy(tmp_path: Path) -> None:
    _seed_group_copy(tmp_path, "我的配置组", "自定义验证")


async def test_free_runner_runs_after_daily_only_passes_custom_group_and_cleans(
    tmp_path,
):
    cfg = _flow_config(with_free=True)
    worker, root, _owner = _worker(tmp_path, cfg)
    _seed_free_group_copy(tmp_path)
    observed: dict = {}

    async def fake_exec(groups, *, phase="执行层"):
        observed["groups"] = list(groups)
        observed["phase"] = phase
        group_path = root / "User" / "ScriptGroup" / f"{groups[0]}.json"
        observed["exists"] = group_path.is_file()
        observed["group"] = json.loads(group_path.read_text(encoding="utf-8-sig"))
        worker._exec_launch_started = True
        worker._exec_stop_confirmed = True
        worker.cur_user_log = SimpleNamespace(status="Success!", content=[])
        return True

    worker._run_execution_layer = fake_exec
    result = await worker._run_free_flow_v2(
        {"action": "run", "engine": "mas_execution_layer"}
    )
    assert result["flow"] == "free"
    assert result["status"] == "completed"
    assert result["launches"] == 1
    assert observed["groups"] == [GROUP]
    assert observed["phase"] == "执行层"
    assert observed["exists"] is True
    assert [p["name"] for p in observed["group"]["projects"]] == ["自定义验证"]
    # 自由流程只物化自定义段；结束立即清理，不触碰日常槽位。
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()
    assert not one_dragon.one_dragon_slot_path(root).exists()


@pytest.mark.parametrize("weekdays", [[1], []])
async def test_free_runner_unchecked_day_skips_without_materializing_or_launching(
    tmp_path, monkeypatch, weekdays
):
    cfg = _flow_config(with_free=True)
    cfg["free"]["items"][0]["runWeekdays"] = weekdays
    cfg = flows.validate_flows(cfg)
    worker, root, _owner = _worker(tmp_path, cfg)
    _seed_free_group_copy(tmp_path)
    monkeypatch.setattr(flow_runtime, "game_weekday", lambda now=None: 2)
    worker._run_execution_layer = AsyncMock()

    result = await worker._run_free_flow_v2(
        {"action": "run", "engine": "mas_execution_layer"}
    )

    assert result["status"] == "skipped"
    assert result["reasons"] == ["free_schedule_off_day"]
    assert result["launches"] == 0
    assert result["resource_possible"] is False
    assert result["warnings"] == []
    worker._run_execution_layer.assert_not_awaited()
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()


async def test_free_runner_materializes_only_groups_checked_for_today(
    tmp_path, monkeypatch
):
    cfg = _flow_config(with_free=True)
    cfg["free"]["items"] = [
        {
            "uid": 7,
            "kind": "scriptgroup",
            "name": "仅周一配置组",
            "enabled": True,
            "runWeekdays": [1],
        },
        {
            "uid": 8,
            "kind": "custom",
            "name": "周二配置组",
            "enabled": True,
            "runWeekdays": [2],
        },
    ]
    cfg = flows.validate_flows(cfg)
    worker, root, _owner = _worker(tmp_path, cfg)
    _seed_group_copy(tmp_path, "仅周一配置组", "周一项目")
    _seed_group_copy(tmp_path, "周二配置组", "周二项目")
    monkeypatch.setattr(flow_runtime, "game_weekday", lambda now=None: 2)
    observed: dict = {}

    async def fake_exec(groups, *, phase="执行层"):
        observed["groups"] = list(groups)
        group_path = root / "User" / "ScriptGroup" / f"{groups[0]}.json"
        observed["group"] = json.loads(group_path.read_text(encoding="utf-8-sig"))
        worker._exec_launch_started = True
        worker._exec_stop_confirmed = True
        worker.cur_user_log = SimpleNamespace(status="Success!", content=[])
        return True

    worker._run_execution_layer = fake_exec
    result = await worker._run_free_flow_v2(
        {"action": "run", "engine": "mas_execution_layer"}
    )

    assert result["status"] == "completed"
    assert result["reasons"] == ["free_schedule_off_day"]
    assert result["launches"] == 1
    assert result["warnings"] == []
    assert observed["groups"] == [GROUP]
    assert [p["name"] for p in observed["group"]["projects"]] == ["周二项目"]
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()


async def test_free_runner_failed_execution_reports_failure_and_cleans(tmp_path):
    cfg = _flow_config(with_free=True)
    worker, root, _owner = _worker(tmp_path, cfg)
    _seed_free_group_copy(tmp_path)

    async def fake_exec(groups, *, phase="执行层"):
        worker._exec_launch_started = True
        worker._exec_stop_confirmed = True
        worker.cur_user_log = SimpleNamespace(status="执行层失败", content=[])
        return False

    worker._run_execution_layer = fake_exec
    result = await worker._run_free_flow_v2(
        {"action": "run", "engine": "mas_execution_layer"}
    )
    assert result["status"] == "failed"
    assert result["reasons"] == ["engine_failed"]
    assert result["launches"] == 1
    assert result["resource_possible"] is True
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()


async def test_free_before_runner_uses_only_own_queue_and_cleans(tmp_path):
    cfg = _flow_config(with_free=True, with_free_before=True)
    worker, root, _owner = _worker(tmp_path, cfg)
    _seed_free_group_copy(tmp_path)
    _seed_group_copy(tmp_path, "日常前配置组", "日常前验证")
    observed: dict = {}

    async def fake_exec(groups, *, phase="执行层"):
        observed["groups"] = list(groups)
        observed["phase"] = phase
        group_path = root / "User" / "ScriptGroup" / f"{groups[0]}.json"
        observed["exists"] = group_path.is_file()
        observed["group"] = json.loads(group_path.read_text(encoding="utf-8-sig"))
        worker._exec_launch_started = True
        worker._exec_stop_confirmed = True
        worker.cur_user_log = SimpleNamespace(status="Success!", content=[])
        return True

    worker._run_execution_layer = fake_exec
    result = await worker._run_free_before_flow_v2(
        {"action": "run", "engine": "mas_execution_layer"}
    )
    assert result["flow"] == "free_before"
    assert result["attempt_id"] == "free_before:1"
    assert result["status"] == "completed"
    assert result["launches"] == 1
    assert observed["groups"] == [GROUP]
    assert observed["phase"] == "执行层"
    assert observed["exists"] is True
    # 只取 freeBefore 自己的队列，不会混入日常后的自由项。
    assert [p["name"] for p in observed["group"]["projects"]] == ["日常前验证"]
    assert worker._v2_attempt_counts == {"free_before": 1}
    # 执行结束立即清理临时执行层组，不留下日常容器槽位。
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()
    assert not one_dragon.one_dragon_slot_path(root).exists()


async def test_free_before_v2_captures_own_attempt_evidence(tmp_path):
    cfg = _flow_config(with_free=True, with_free_before=True)
    worker, root, _owner = _worker(tmp_path, cfg)
    _seed_group_copy(
        tmp_path,
        "日常前配置组",
        "月落银.json",
        project_type="Pathing",
        folder_name="地方特产/挪德卡莱/月落银",
    )
    worker._reset_v2_report_context()
    observed: dict = {}

    async def fake_exec(groups, *, phase="执行层"):
        group_file = root / "User" / "ScriptGroup" / f"{groups[0]}.json"
        observed["group"] = json.loads(group_file.read_text(encoding="utf-8-sig"))
        report_log = SimpleNamespace(
            content=["地图追踪项目日志"], status="Success!", phase="执行层"
        )
        worker._last_execution_report = {
            "log": report_log,
            "steps": [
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
        }
        worker._exec_launch_started = True
        worker._exec_stop_confirmed = True
        worker.cur_user_log = report_log
        return True

    worker._run_execution_layer = fake_exec
    result = await worker._run_free_before_flow_v2(
        {"action": "run", "engine": "mas_execution_layer"}
    )
    assert result["flow"] == "free_before"
    assert result["attempt_id"] == "free_before:1"
    assert result["status"] == "completed"
    assert result["steps"][0]["flow_id"] == "free_before"
    assert result["steps"][0]["category_label"] == "月落银"
    evidence = worker._v2_attempt_evidence["free_before"][0]
    assert evidence["attempt_id"] == "free_before:1"
    assert evidence["steps"][0]["flow_id"] == "free_before"
    assert evidence["routes"][0]["flow_id"] == "free_before"
    # 日常后的证据表不混入日常前的步骤。
    assert worker._v2_attempt_evidence["free"] == []
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()


async def test_free_before_failure_does_not_block_daily_and_free_after(tmp_path):
    cfg = _flow_config(with_free=True, with_free_before=True)
    worker, _root, _owner = _worker(tmp_path, cfg)
    worker.script_config = SimpleNamespace(uid=SCRIPT)
    worker.cur_user_config = SimpleNamespace(uid=USER)
    worker.cancelled = False
    calls: list[str] = []

    async def free_before_fail(entry):
        calls.append("free_before")
        return flows.make_flow_result(
            "free_before",
            "failed",
            attempt_id="free_before:1",
            engine="mas_execution_layer",
            launches=1,
            reasons=["engine_failed"],
            resource_possible=True,
        )

    async def daily(entry):
        calls.append("daily")
        return flows.make_flow_result(
            "daily", "completed", engine="native_daily_container", launches=1
        )

    async def free(entry):
        calls.append("free")
        return flows.make_flow_result(
            "free", "completed", engine="mas_execution_layer", launches=1
        )

    worker._run_free_before_flow_v2 = free_before_fail
    worker._run_daily_flow_v2 = daily
    worker._run_free_flow_v2 = free
    await worker._run_account_v2()
    # 沿用现有失败隔离：日常前自由流程失败后，日常与日常后自由流程继续执行。
    assert calls == ["free_before", "daily", "free"]
    summary = worker._flow_summary
    assert [r["status"] for r in summary["results"]] == [
        "skipped",
        "failed",
        "completed",
        "completed",
    ]
    assert summary["status"] == "partial"
    assert summary["normalBgiLaunches"] == 3
    assert worker.run_complete is True
    assert worker.execution_failure_summary.startswith("自由流程（日常前）：失败")
    assert "日常流程" not in worker.execution_failure_summary
    assert "自由流程（日常后）" not in worker.execution_failure_summary
    pushed = [c.args[0] for c in worker._push_dispatch_log.await_args_list]
    assert any(line.startswith("自由流程（日常前）：失败") for line in pushed)
    assert any(line.startswith("日常流程：完成") for line in pushed)
    assert any(line.startswith("自由流程（日常后）：完成") for line in pushed)


async def test_account_v2_uses_fixed_flow_order_and_keeps_activity_skipped(tmp_path):
    cfg = _flow_config(with_free=True)
    cfg["freeBefore"] = {
        "enabled": True,
        "items": [
            {"uid": 8, "kind": "scriptgroup", "name": "日常前配置组", "enabled": True}
        ],
    }
    cfg = flows.validate_flows(cfg)
    worker, root, _owner = _worker(tmp_path, cfg)
    calls: list[str] = []

    async def free_before(entry):
        calls.append("free_before")
        return flows.make_flow_result(
            "free_before", "completed", engine="mas_execution_layer", launches=1
        )

    async def daily(entry):
        calls.append("daily")
        return flows.make_flow_result(
            "daily",
            "completed",
            engine="native_daily_container",
            launches=1,
            resource_possible=True,
        )

    async def free(entry):
        calls.append("free")
        return flows.make_flow_result(
            "free", "completed", engine="mas_execution_layer", launches=1
        )

    worker.script_config = SimpleNamespace(uid=SCRIPT)
    worker.cur_user_config = SimpleNamespace(uid=USER)
    worker.cancelled = False
    worker._run_free_before_flow_v2 = free_before
    worker._run_daily_flow_v2 = daily
    worker._run_free_flow_v2 = free
    await worker._run_account_v2()
    assert calls == ["free_before", "daily", "free"]
    assert worker.run_complete is True
    assert worker.execution_failure_summary == ""
    summary = worker._flow_summary
    assert summary["status"] == "completed"
    assert summary["normalBgiLaunches"] == 3
    activity = summary["plan"]["flows"]["activity"]
    assert activity["action"] == "skip"
    # 未提供宿主日历/严格原生活动执行器时，活动不会调用任何引擎。
    assert "activity" not in calls
    pushed = [c.args[0] for c in worker._push_dispatch_log.await_args_list]
    assert any(line.startswith("活动流程：跳过") for line in pushed)
    assert any(line.startswith("自由流程（日常前）：完成") for line in pushed)
    assert any(line.startswith("日常流程：完成") for line in pushed)
    assert any(line.startswith("自由流程（日常后）：完成") for line in pushed)
    # 报告顺序：活动→自由（日常前）→日常→自由（日常后）。
    assert [line.split("：", 1)[0] for line in pushed[-4:]] == [
        "活动流程",
        "自由流程（日常前）",
        "日常流程",
        "自由流程（日常后）",
    ]


async def test_account_v2_partial_failure_marks_proxy_partial(tmp_path):
    cfg = _flow_config(with_free=True)
    worker, _root, _owner = _worker(tmp_path, cfg)
    worker.script_config = SimpleNamespace(uid=SCRIPT)
    worker.cur_user_config = SimpleNamespace(uid=USER)
    worker.cancelled = False

    async def daily(entry):
        return flows.make_flow_result(
            "daily",
            "failed",
            engine="native_daily_container",
            launches=1,
            reasons=["engine_failed"],
            resource_possible=True,
        )

    async def free(entry):
        return flows.make_flow_result(
            "free", "completed", engine="mas_execution_layer", launches=1
        )

    worker._run_daily_flow_v2 = daily
    worker._run_free_flow_v2 = free
    await worker._run_account_v2()
    assert worker._flow_summary["status"] == "partial"
    assert worker.run_complete is True
    assert "日常流程：失败" in worker.execution_failure_summary
    assert "自由流程" not in worker.execution_failure_summary


async def test_daily_runner_settles_boss_claims_even_when_container_fails(tmp_path):
    """首领已实际领奖后，容器整体失败/取消也必须累计，下一轮额度才正确。"""

    cfg = _flow_config()
    worker, _root, _owner = _worker(tmp_path, cfg)
    del worker._record_boss_claims  # 使用真实落账方法
    worker._boss_claims_recorded = False
    worker._boss_claim_limited_uids = {"uid-boss"}
    worker._boss_claim_counts = {}
    worker.cur_user_config = SimpleNamespace(
        one_dragon=SimpleNamespace(boss_claim_counts=""), commit=AsyncMock()
    )

    async def fake_launch(phase: str):
        worker._v2_launch_started = True
        worker.cur_user_log = SimpleNamespace(
            content=[
                "MAS_STEP_BEGIN: uid-boss 自动首领讨伐-测试\n",
                '"自动首领讨伐"：本轮奖励识别结果 "摩拉 x100"\n',
                "MAS_STEP_DONE: uid-boss 自动首领讨伐-测试\n",
            ],
            status="首领领奖后容器后续步骤失败",
        )
        return True, False

    worker._launch_v2_native_once = fake_launch
    result = await worker._run_daily_flow_v2(
        {
            "action": "run",
            "engine": "native_daily_container",
            "steps": flows.plan_daily(cfg),
        }
    )
    assert result["status"] == "failed"
    assert worker._boss_claims_recorded is True
    counts = boss_claim.decode_claim_counts(
        worker.cur_user_config.one_dragon.boss_claim_counts
    )
    assert counts == {"uid-boss": 1}
    worker.cur_user_config.commit.assert_awaited_once()
    # 重复结算不重复计数。
    await worker._record_boss_claims("".join(worker.cur_user_log.content))
    assert boss_claim.decode_claim_counts(
        worker.cur_user_config.one_dragon.boss_claim_counts
    ) == {"uid-boss": 1}

    # 下一轮按已累计次数重算剩余额度：上限 1 已用完，该步应被跳过。
    worker.plan_combat_steps = [
        {
            "uid": "uid-boss",
            "name": "自动首领讨伐",
            "settings": {
                "specifyRunCount": True,
                "totalRunCountLimit": 1,
                "runCount": 1,
            },
        }
    ]
    worker.use_execution_layer = True
    await worker._apply_boss_claim_limits()
    assert worker.plan_combat_steps[0]["settings"].get("bossClaimLimitReached") is True
    assert worker._boss_limit_skipped


async def test_daily_confirms_bgi_exit_before_restoring_receipt(tmp_path):
    """结束日志先到、进程仍活且仍可能写盘时：先确认退出，再恢复槽位/全局叶子。"""

    cfg = _flow_config()
    worker, root, _owner = _worker(tmp_path, cfg)
    globals_path = root / "User" / "config.json"
    globals_before = json.loads(globals_path.read_text(encoding="utf-8"))
    observed: dict[str, bool] = {}

    async def fake_kill():
        observed["slot_alive_during_stop"] = one_dragon.one_dragon_slot_path(
            root
        ).exists()
        current = json.loads(globals_path.read_text(encoding="utf-8-sig"))
        observed["globals_applied_during_stop"] = (
            current["autoFightConfig"]["strategyName"] != "旧策略"
        )
        # 模拟旧 BGI 进程在结束日志之后、真正退出之前的延迟保存（ConfigService）：
        # 若回执在确认退出前就恢复，这两个迟到写入会把原值再次覆盖。
        current["autoFightConfig"]["strategyName"] = "BGI延迟保存覆盖"
        globals_path.write_text(
            json.dumps(current, ensure_ascii=False), encoding="utf-8"
        )
        one_dragon.write_file(
            one_dragon.one_dragon_slot_path(root), {"Name": "BGI延迟保存槽位"}
        )
        return True

    worker.kill_managed_process = fake_kill

    async def fake_launch(phase: str):
        worker._v2_launch_started = True
        worker.cur_user_log = SimpleNamespace(content=["日志"], status="Success!")
        return True, True

    worker._launch_v2_native_once = fake_launch
    result = await worker._run_daily_flow_v2(
        {
            "action": "run",
            "engine": "native_daily_container",
            "steps": flows.plan_daily(cfg),
        }
    )
    assert result["status"] == "completed"
    assert observed == {
        "slot_alive_during_stop": True,
        "globals_applied_during_stop": True,
    }
    assert not one_dragon.one_dragon_slot_path(root).exists()
    assert json.loads(globals_path.read_text(encoding="utf-8-sig")) == globals_before


async def test_daily_stop_unconfirmed_blocks_and_keeps_receipt_for_finish(tmp_path):
    cfg = _flow_config()
    worker, root, _owner = _worker(tmp_path, cfg)
    globals_path = root / "User" / "config.json"
    globals_before = json.loads(globals_path.read_text(encoding="utf-8"))
    worker.kill_managed_process = AsyncMock(return_value=False)

    async def fake_launch(phase: str):
        worker._v2_launch_started = True
        worker.cur_user_log = SimpleNamespace(content=["日志"], status="Success!")
        return True, True

    worker._launch_v2_native_once = fake_launch
    result = await worker._run_daily_flow_v2(
        {
            "action": "run",
            "engine": "native_daily_container",
            "steps": flows.plan_daily(cfg),
        }
    )
    assert result["status"] == "blocked"
    assert result["reasons"] == ["bgi_stop_unconfirmed"]
    assert result["launches"] == 1
    assert one_dragon.one_dragon_slot_path(root).exists()
    assert len(worker._v2_pending_receipts) == 1

    # 收尾时确认停止后重试回执恢复。
    worker.kill_managed_process = AsyncMock(return_value=True)
    assert await worker._flush_v2_pending_receipts() == []
    assert worker._v2_pending_receipts == []
    assert not one_dragon.one_dragon_slot_path(root).exists()
    assert json.loads(globals_path.read_text(encoding="utf-8-sig")) == globals_before


async def test_daily_cleanup_failure_blocks_until_retry(tmp_path, monkeypatch):
    cfg = _flow_config()
    worker, root, _owner = _worker(tmp_path, cfg)
    globals_path = root / "User" / "config.json"
    globals_before = json.loads(globals_path.read_text(encoding="utf-8"))
    real_cleanup = flow_runner.RuntimeReceipt.cleanup
    calls = {"n": 0}

    def flaky_cleanup(self):
        calls["n"] += 1
        if calls["n"] == 1:
            return ["模拟回执恢复失败"]
        return real_cleanup(self)

    monkeypatch.setattr(flow_runner.RuntimeReceipt, "cleanup", flaky_cleanup)

    async def fake_launch(phase: str):
        worker._v2_launch_started = True
        worker.cur_user_log = SimpleNamespace(content=["日志"], status="Success!")
        return True, True

    worker._launch_v2_native_once = fake_launch
    result = await worker._run_daily_flow_v2(
        {
            "action": "run",
            "engine": "native_daily_container",
            "steps": flows.plan_daily(cfg),
        }
    )
    assert result["status"] == "blocked"
    assert result["reasons"] == ["cleanup_failed"]
    assert result["warnings"] == []
    assert result["operational_issues"]
    assert one_dragon.one_dragon_slot_path(root).exists()
    assert len(worker._v2_pending_receipts) == 1

    assert await worker._flush_v2_pending_receipts() == []
    assert worker._v2_pending_receipts == []
    assert not one_dragon.one_dragon_slot_path(root).exists()
    assert json.loads(globals_path.read_text(encoding="utf-8-sig")) == globals_before


async def test_free_runner_blocks_before_materializing_when_stop_unconfirmed(tmp_path):
    cfg = _flow_config(with_free=True)
    worker, root, _owner = _worker(tmp_path, cfg)
    worker.kill_managed_process = AsyncMock(return_value=False)
    result = await worker._run_free_flow_v2(
        {"action": "run", "engine": "mas_execution_layer"}
    )
    assert result["status"] == "blocked"
    assert result["reasons"] == ["bgi_stop_unconfirmed"]
    assert result["launches"] == 0
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()


async def test_free_runner_stop_unconfirmed_defers_receipt_until_retry(tmp_path):
    cfg = _flow_config(with_free=True)
    worker, root, _owner = _worker(tmp_path, cfg)
    _seed_free_group_copy(tmp_path)
    # 第一次是物化前确认旧进程已退出（成功），第二次是执行后的停止确认（失败）。
    worker.kill_managed_process = AsyncMock(side_effect=[True, False])

    async def fake_exec(groups, *, phase="执行层"):
        worker._exec_launch_started = True
        worker._exec_stop_confirmed = False
        worker.cur_user_log = SimpleNamespace(status="Success!", content=[])
        return True

    worker._run_execution_layer = fake_exec
    result = await worker._run_free_flow_v2(
        {"action": "run", "engine": "mas_execution_layer"}
    )
    assert result["status"] == "blocked"
    assert result["reasons"] == ["bgi_stop_unconfirmed"]
    assert (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()
    assert len(worker._v2_pending_receipts) == 1

    worker.kill_managed_process = AsyncMock(return_value=True)
    assert await worker._flush_v2_pending_receipts() == []
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()


async def test_daily_runner_settles_boss_claims_when_cancelled(tmp_path):
    cfg = _flow_config()
    worker, root, _owner = _worker(tmp_path, cfg)
    del worker._record_boss_claims
    worker._boss_claims_recorded = False
    worker._boss_claim_limited_uids = {"uid-boss"}
    worker._boss_claim_counts = {}
    worker.cur_user_config = SimpleNamespace(
        one_dragon=SimpleNamespace(boss_claim_counts=""), commit=AsyncMock()
    )

    async def fake_launch(phase: str):
        worker._v2_launch_started = True
        worker.cur_user_log = SimpleNamespace(
            content=[
                "MAS_STEP_BEGIN: uid-boss 自动首领讨伐-测试\n",
                '"自动首领讨伐"：本轮奖励识别结果 "摩拉 x100"\n',
                "MAS_STEP_DONE: uid-boss 自动首领讨伐-测试\n",
            ],
            status="监控中被外层取消",
        )
        raise asyncio.CancelledError()

    worker._launch_v2_native_once = fake_launch
    with pytest.raises(asyncio.CancelledError):
        await worker._run_daily_flow_v2(
            {
                "action": "run",
                "engine": "native_daily_container",
                "steps": flows.plan_daily(cfg),
            }
        )
    counts = boss_claim.decode_claim_counts(
        worker.cur_user_config.one_dragon.boss_claim_counts
    )
    assert counts == {"uid-boss": 1}
    assert worker._boss_claims_recorded is True
    worker.kill_managed_process.assert_awaited_once()
    assert worker._v2_pending_receipts == []
    assert not one_dragon.one_dragon_slot_path(root).exists()


async def test_account_v2_hard_cancel_records_completed_daily_before_raising(tmp_path):
    cfg = _flow_config(with_free=True)
    worker, _root, _owner = _worker(tmp_path, cfg)
    worker.script_config = SimpleNamespace(uid=SCRIPT)
    worker.cur_user_config = SimpleNamespace(uid=USER)
    worker.cancelled = False
    started = asyncio.Event()

    async def daily(entry):
        return flows.make_flow_result(
            "daily",
            "completed",
            engine="native_daily_container",
            launches=1,
            resource_possible=True,
        )

    async def slow_free(entry):
        started.set()
        await asyncio.sleep(60)

    worker._run_daily_flow_v2 = daily
    worker._run_free_flow_v2 = slow_free
    task = asyncio.create_task(worker._run_account_v2())
    await asyncio.wait_for(started.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    summary = worker._flow_summary
    assert summary is not None
    statuses = {item["flow"]: item["status"] for item in summary["results"]}
    assert statuses["daily"] == "completed"
    assert statuses["free"] == "cancelled"
    pushed = [call.args[0] for call in worker._push_dispatch_log.await_args_list]
    assert any(line.startswith("日常流程：完成") for line in pushed)


async def test_daily_v2_captures_named_steps_warning_and_drops_before_cleanup(tmp_path):
    """运行器收口证据：正确任务名、奖励识别警告与归属事件都在返回前生成。"""

    cfg = _flow_config()
    worker, root, _owner = _worker(tmp_path, cfg)
    worker.drop_statistics_enabled = True
    worker._reset_v2_report_context()

    def header(time: str, logger: str = "OneDragonTask") -> str:
        return f"[{time}] [INF] [inst] BetterGenshinImpact.GameTask.{logger}"

    lines: list[str] = [
        header("12:00:01.000"),
        "一条龙任务执行: 1/6",
        header("12:00:02.000"),
        '→ "任务结束"',
        header("12:00:03.000", "ScriptService"),
        "MAS_STEP_BEGIN: uid-domain 自动秘境-测试",
        '自动秘境：本轮奖励识别结果 "摩拉 x1000, 大英雄的经验 x5"',
        header("12:00:04.000", "TaskControl"),
        "奖励结果页未检测到退出按钮，已跳过本轮奖励识别",
        "MAS_STEP_DONE: uid-domain 自动秘境-测试",
    ]
    for x in range(2, 6):
        lines.extend(
            [
                header(f"12:00:{x + 3:02d}.000"),
                f"一条龙任务执行: {x}/6",
                header(f"12:00:{x + 3:02d}.500"),
                '→ "任务结束"',
            ]
        )

    async def fake_launch(phase: str):
        worker._v2_launch_started = True
        worker.cur_user_log = SimpleNamespace(
            content=[f"{line}\n" for line in lines], status="Success!"
        )
        return True, True

    worker._launch_v2_native_once = fake_launch
    result = await worker._run_daily_flow_v2(
        {
            "action": "run",
            "engine": "native_daily_container",
            "steps": flows.plan_daily(cfg),
        }
    )
    assert result["status"] == "completed"
    assert result["attempt_id"] == "daily:1"
    assert len(result["steps"]) == 6
    names = [step["task"] for step in result["steps"]]
    assert names[:2] == ["合成树脂", "自动秘境-测试"]
    assert names[2:] == ["合成树脂", "领取邮件", "领取尘歌壶奖励", "领取每日奖励"]
    assert all(step["flow_id"] == "daily" for step in result["steps"])
    assert any("跳过本轮奖励识别" in w for w in result["warnings"])
    automatic = next(
        step for step in result["steps"] if step["task"] == "自动秘境-测试"
    )
    assert automatic["reward_recognition_skipped"] is True
    assert all(
        step["name_provenance"] == "config"
        for step in result["steps"]
        if step["report_source"] == "native_container"
    )
    evidence = worker._v2_attempt_evidence["daily"][0]
    assert evidence["attempt_id"] == "daily:1"
    assert len(evidence["drop_events"]) == 1
    assert evidence["drop_events"][0]["flow_id"] == "daily"
    assert evidence["drop_events"][0]["step_key"] == automatic["step_key"]
    assert evidence["drop_events"][0]["items"] == [
        {"name": "摩拉", "count": 1000},
        {"name": "大英雄的经验", "count": 5},
    ]
    # 返回时临时组/槽位已清理，证据仍完整；后续收尾不能依赖这些文件。
    assert not one_dragon.one_dragon_slot_path(root).exists()
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()


async def test_finish_account_v2_projects_once_and_keeps_legacy_drop_counter(
    tmp_path, monkeypatch
):
    from bettergi_adapter import AutoProxy as proxy_module
    from bettergi_adapter.tools import drop_statistics
    from bettergi_adapter.tools.run_report import canonicalize_steps

    cfg = _flow_config(with_free=True)
    worker, _root, _owner = _worker(tmp_path, cfg)
    steps = canonicalize_steps(
        "daily",
        "daily:1",
        [
            {
                "task": "自动秘境",
                "ok": True,
                "index": 1,
                "total": 1,
                "start": "12:00:00.000",
                "end": "12:01:00.000",
                "log_line": 0,
            }
        ],
    )
    log = SimpleNamespace(
        content=["这段文本故意不再是报告的数据源"],
        status="Success!",
        phase="一条龙",
        set_state=AsyncMock(),
    )
    events, diagnostic = drop_statistics.parse_drop_events(
        ['自动秘境：本轮奖励识别结果 "摩拉 x100"'],
        flow_id="daily",
        log_ref="daily:1:log",
        steps=steps,
    )
    worker._v2_attempt_evidence = {
        "daily": [
            {
                "attempt_id": "daily:1",
                "log_ref": "daily:1:log",
                "steps": steps,
                "routes": [],
                "drop_events": events,
                "drop_diagnostics": diagnostic,
                "_log_obj": log,
            }
        ]
    }
    worker._flow_summary = {
        "status": "completed",
        "results": [
            flows.make_flow_result("activity", "skipped", reasons=["flow_disabled"]),
            flows.make_flow_result(
                "daily",
                "completed",
                attempt_id="daily:1",
                engine="native_daily_container",
                launches=1,
                steps=steps,
            ),
            flows.make_flow_result(
                "free",
                "completed",
                attempt_id="free:1",
                engine="mas_execution_layer",
                launches=1,
            ),
        ],
    }
    worker.cur_user_item = SimpleNamespace(
        name="测试账号",
        result="代理任务全部完成",
        iter_history_logs=lambda: [(datetime.now(timezone.utc), log)],
    )
    worker.script_info = SimpleNamespace(name="托管")
    worker.drop_statistics_enabled = True
    worker.push_log_mode = "关闭"
    worker.route_report_mode = "跟随通用"
    worker._replay = SimpleNamespace(attach=lambda records, **kwargs: None)
    worker.user_start_time = datetime.now().astimezone()
    worker.cancelled = False
    worker.run_complete = True
    worker.execution_failure_summary = ""
    worker.task_info = SimpleNamespace()
    worker.cur_user_config = SimpleNamespace()
    worker._persist_user_run_result = AsyncMock()
    worker._restore_one_dragon_config = lambda: None
    worker._push_dispatch_log = AsyncMock()
    save = AsyncMock()
    push = AsyncMock(return_value=SimpleNamespace(attempted=1))
    monkeypatch.setattr(proxy_module, "save_history", save)
    monkeypatch.setattr(proxy_module.Notify, "push_statistics_report", push)

    await worker._finish_account_v2()

    records = save.await_args.args[0]
    assert len(records) == 1
    record = records[0]
    assert record.data["drop_statistics"].value == {"摩拉": 100}
    snapshot = record.data["bettergi_run_report_v1"].value
    assert snapshot["version"] == 1
    assert snapshot["status"] == "completed"
    assert [flow["flow_id"] for flow in snapshot["flows"]] == [
        "activity",
        "daily",
        "free",
    ]
    assert snapshot["drop_summary"]["by_flow"]["daily"] == {"摩拉": 100}
    assert snapshot["flows"][1]["attempts"][0]["steps"][0]["task"] == "自动秘境"
    from auto_mas_core.host.core_history import aggregate_data
    from auto_mas_core.host.models_schema import HistoryAggregationItem

    aggregate = aggregate_data(
        [HistoryAggregationItem(time=record.time, data=record.data)]
    )
    assert aggregate.errors == []
    assert aggregate.data["drop_statistics"].value == {"摩拉": 100}
    assert aggregate.data["bettergi_run_report_v1"].value["status"] == "completed"
    # 即便原始日志文本已不可解析，收尾仍使用运行期证据，没有第二次猜测。
    assert "这段文本故意不再是" not in str(record.data.keys())
    payload = push.await_args.kwargs["payload"]
    assert "日常流程：完成" in payload.summary.text
    assert "摩拉: 100" in payload.summary.text
    assert "日常流程" in payload.text
    assert "【日常流程】" in payload.text
    worker._persist_user_run_result.assert_awaited_once()


async def test_daily_partial_requests_replay_before_free_and_attaches_to_daily(
    tmp_path, monkeypatch
):
    from auto_mas_core.host.models_schema import HistoryAttachmentInput

    import bettergi_adapter.history as history_module
    from bettergi_adapter import AutoProxy as proxy_module

    cfg = _flow_config(with_free=True)
    worker, _root, _owner = _worker(tmp_path, cfg)
    events: list[str] = []
    attachment = HistoryAttachmentInput(
        path=tmp_path / "replay.mkv",
        kind="video",
        role="failure_replay",
        display_name="失败回放",
        archive_mode="copy",
    )

    async def fake_failure_replay():
        events.append("obs_request")
        return attachment

    monkeypatch.setattr(history_module, "_failure_replay", fake_failure_replay)
    monkeypatch.setattr(history_module, "is_worker", lambda: False)
    worker._replay = FailureReplay()
    worker.script_config = SimpleNamespace(
        uid=SCRIPT, run=SimpleNamespace(failure_replay_enabled=True)
    )
    worker.cur_user_config = SimpleNamespace(uid=USER)
    worker.cancelled = False
    log = SimpleNamespace(
        content=[
            "MAS_STEP_BEGIN: uid-domain 自动秘境-测试\n",
            "MAS_STEP_FAIL: uid-domain 自动秘境-测试 测试失败\n",
            "MAS_PLAN_DONE_WITH_FAILURES 1\n",
        ],
        status="Success!",
        phase="daily",
        set_state=AsyncMock(),
    )

    async def fake_launch(phase: str):
        events.append("daily_launch")
        worker._v2_launch_started = True
        worker._replay.started = True
        worker.cur_user_log = log
        return True, True

    worker._launch_v2_native_once = fake_launch
    original_kill = worker.kill_managed_process

    async def kill():
        events.append("stop_bgi")
        return await original_kill()

    worker.kill_managed_process = kill

    async def free(entry):
        events.append("free_start")
        # 日常的失败回放必须在自由流程启动前已请求，且只请求一次。
        assert worker._replay.requested is True
        assert events.count("obs_request") == 1
        return flows.make_flow_result(
            "free", "completed", engine="mas_execution_layer", launches=1
        )

    worker._run_free_flow_v2 = free

    await worker._run_account_v2()

    daily = next(
        flow for flow in worker._flow_summary["results"] if flow["flow"] == "daily"
    )
    assert daily["status"] == "partial"
    assert events.index("obs_request") < events.index("free_start")
    assert events.count("obs_request") == 1
    assert worker._replay.requested is True

    worker.cur_user_item.iter_history_logs = lambda: [(datetime.now(timezone.utc), log)]
    worker.cur_user_item.result = "部分失败"
    worker.script_info.name = "托管"
    worker.push_log_mode = "关闭"
    worker.route_report_mode = "跟随通用"
    worker.user_start_time = datetime.now().astimezone()
    worker.task_info = SimpleNamespace()
    worker._persist_user_run_result = AsyncMock()
    worker._restore_one_dragon_config = lambda: None
    worker._push_dispatch_log = AsyncMock()
    save = AsyncMock()
    push = AsyncMock(return_value=SimpleNamespace(attempted=1))
    monkeypatch.setattr(proxy_module, "save_history", save)
    monkeypatch.setattr(proxy_module.Notify, "push_statistics_report", push)

    await worker._finish_account_v2()

    records = save.await_args.args[0]
    assert len(records) == 1
    assert records[0].status == "error"
    assert [item.role for item in records[0].attachments] == ["failure_replay"]
    assert events.count("obs_request") == 1


@pytest.mark.parametrize("mode", ["failed", "warning"])
async def test_finish_account_v2_history_and_replay_follow_real_outcome(
    tmp_path, monkeypatch, mode
):
    from auto_mas_core.host.models_schema import HistoryAttachmentInput

    from bettergi_adapter import AutoProxy as proxy_module
    from bettergi_adapter.tools.run_report import canonicalize_steps

    cfg = _flow_config()
    worker, _root, _owner = _worker(tmp_path, cfg)
    raw_step = {
        "task": "自动秘境-测试",
        "ok": mode == "warning",
        "index": 1,
        "total": 1,
        "start": "12:00:00.000",
        "end": "12:01:00.000",
        "log_line": 0,
    }
    if mode == "failed":
        raw_step.update({"outcome": "failed", "issue_text": "测试失败"})
    else:
        raw_step["warning_text"] = "汇总通知：大地图原粹树脂识别失败"
    steps = canonicalize_steps("daily", "daily:1", [raw_step])
    log = SimpleNamespace(
        content=["本段文本不再用于解析"],
        status="Success!",
        phase="daily",
        set_state=AsyncMock(),
    )
    worker._v2_attempt_evidence = {
        "daily": [
            {
                "attempt_id": "daily:1",
                "log_ref": "daily:1:log",
                "steps": steps,
                "routes": [],
                "drop_events": [],
                "drop_diagnostics": {},
                "_log_obj": log,
            }
        ]
    }
    warning_texts = step_warning_messages(steps)
    worker._flow_summary = {
        "status": "partial" if mode == "failed" else "completed",
        "results": [
            flows.make_flow_result("activity", "skipped", reasons=["flow_disabled"]),
            flows.make_flow_result(
                "daily",
                "partial" if mode == "failed" else "completed",
                attempt_id="daily:1",
                engine="native_daily_container",
                launches=1,
                steps=steps,
                warnings=warning_texts,
            ),
            flows.make_flow_result("free", "skipped", reasons=["flow_disabled"]),
        ],
    }
    worker.cur_user_item = SimpleNamespace(
        name="测试账号",
        result="代理流程部分完成",
        iter_history_logs=lambda: [(datetime.now(timezone.utc), log)],
    )
    worker.script_info = SimpleNamespace(name="托管")
    worker.drop_statistics_enabled = False
    worker.push_log_mode = "关闭"
    worker.route_report_mode = "跟随通用"
    attachment = HistoryAttachmentInput(
        path=tmp_path / "replay.mkv",
        kind="video",
        role="failure_replay",
        display_name="失败回放",
        archive_mode="copy",
    )
    worker._replay = FailureReplay(attachment=attachment)
    worker.user_start_time = datetime.now().astimezone()
    worker.cancelled = False
    worker.run_complete = True
    worker.execution_failure_summary = "日常流程：部分完成" if mode == "failed" else ""
    worker.partial_failed_steps = 1 if mode == "failed" else 0
    worker.warning_steps = 1 if mode == "warning" else 0
    worker.task_info = SimpleNamespace()
    worker.cur_user_config = SimpleNamespace()
    worker._persist_user_run_result = AsyncMock()
    worker._restore_one_dragon_config = lambda: None
    worker._push_dispatch_log = AsyncMock()
    save = AsyncMock()
    push = AsyncMock(return_value=SimpleNamespace(attempted=1))
    monkeypatch.setattr(proxy_module, "save_history", save)
    monkeypatch.setattr(proxy_module.Notify, "push_statistics_report", push)

    await worker._finish_account_v2()

    record = save.await_args.args[0][0]
    snapshot = record.data["bettergi_run_report_v1"].value
    if mode == "failed":
        assert record.status == "error"
        assert "1 个步骤失败" in record.message
        assert [item.role for item in record.attachments] == ["failure_replay"]
        assert snapshot["status"] == "partial"
        assert snapshot["failed_steps_count"] == 1
        assert snapshot["attention_steps_count"] == 0
        assert "bettergi_attention_summary_v1" not in record.data
    else:
        # 仅需关注的 completed 报告：历史按成功归档、保留明细，不冒充失败也不挂失败回放。
        assert record.status == "success"
        assert "1 项需关注" in record.message
        assert record.attachments == []
        assert worker._replay.attachment is attachment
        assert snapshot["status"] == "completed"
        assert snapshot["failed_steps_count"] == 0
        assert snapshot["warning_steps_count"] == 1
        assert snapshot["attention_steps_count"] == 1
        assert snapshot["warnings_count"] == 1
        summary = record.data["bettergi_attention_summary_v1"].value
        assert summary["attention_steps_count"] == 1
        assert summary["attention_steps"] == [
            {
                "index": 1,
                "task": "自动秘境-测试",
                "flow_id": "daily",
                "reasons": ["汇总通知：大地图原粹树脂识别失败"],
            }
        ]


async def test_account_level_failure_without_new_log_keeps_daily_success_and_replay_unused(
    tmp_path, monkeypatch
):
    """#62 基线：账号汇总失败仍可触发回放，但只能挂到历史 error 记录。"""

    from auto_mas_core.host.models_schema import HistoryAttachmentInput

    import bettergi_adapter.history as history_module
    from bettergi_adapter import AutoProxy as proxy_module
    from bettergi_adapter.tools import one_dragon_bridge

    cfg = _flow_config(with_free=True)
    worker, _root, _owner = _worker(tmp_path, cfg)
    attachment = HistoryAttachmentInput(
        path=tmp_path / "replay.mkv",
        kind="video",
        role="failure_replay",
        display_name="失败回放",
        archive_mode="copy",
    )
    capture_calls: list[str] = []

    async def fake_failure_replay():
        capture_calls.append("obs_request")
        return attachment

    monkeypatch.setattr(history_module, "_failure_replay", fake_failure_replay)
    monkeypatch.setattr(history_module, "is_worker", lambda: False)
    worker._replay = FailureReplay()
    worker.script_config = SimpleNamespace(
        uid=SCRIPT, run=SimpleNamespace(failure_replay_enabled=True)
    )
    worker.cur_user_config = SimpleNamespace(uid=USER)
    worker.cancelled = False
    daily_log = SimpleNamespace(
        content=["daily completed\n"],
        status="Success!",
        phase="daily",
        set_state=AsyncMock(),
    )

    async def fake_launch(phase: str):
        worker._v2_launch_started = True
        worker._replay.started = True
        worker.cur_user_log = daily_log
        return True, True

    worker._launch_v2_native_once = fake_launch
    original_free = worker._run_free_flow_v2
    real_build = one_dragon_bridge.build_execution_segments

    async def free_materialize_failure(entry):
        def fail(**kwargs):
            raise RuntimeError("模拟自由流程物化失败")

        monkeypatch.setattr(one_dragon_bridge, "build_execution_segments", fail)
        try:
            return await original_free(entry)
        finally:
            monkeypatch.setattr(
                one_dragon_bridge, "build_execution_segments", real_build
            )

    worker._run_free_flow_v2 = free_materialize_failure

    await worker._run_account_v2()

    free_result = next(
        flow for flow in worker._flow_summary["results"] if flow["flow"] == "free"
    )
    assert free_result["status"] == "failed"
    assert free_result["reasons"] == ["materialize_failed"]
    assert free_result["launches"] == 0
    assert worker._replay.started is True
    assert worker._replay.requested is False
    assert capture_calls == []

    worker.log_monitor = None
    worker._flush_v2_pending_receipts = AsyncMock(return_value=[])
    worker._close_game = AsyncMock()
    worker.run_user_scripts_after = AsyncMock()
    worker.script_info.name = "托管"
    worker.cur_user_item.result = "代理流程未全部完成"
    worker.cur_user_item.iter_history_logs = lambda: [
        (datetime.now(timezone.utc), daily_log)
    ]
    worker.push_log_mode = "关闭"
    worker.route_report_mode = "跟随通用"
    worker.user_start_time = datetime.now().astimezone()
    worker._persist_user_run_result = AsyncMock()
    worker._restore_one_dragon_config = lambda: None
    worker._push_dispatch_log = AsyncMock()
    worker.task_info = SimpleNamespace()
    save = AsyncMock()
    push = AsyncMock(return_value=SimpleNamespace(attempted=1))
    monkeypatch.setattr(proxy_module, "save_history", save)
    monkeypatch.setattr(proxy_module.Notify, "push_statistics_report", push)

    await worker.finish_account()

    records = save.await_args.args[0]
    assert len(records) == 1
    assert records[0].status == "success"
    assert records[0].attachments == []
    # #62 在账号收尾按 run_complete=False 仍请求一份回放；但没有 error 历史，
    # 附件保持未使用，不会改挂到成功的日常记录。
    assert capture_calls == ["obs_request"]
    assert worker._replay.requested is True
    assert worker._replay.attachment is attachment


async def test_free_v2_captures_route_identity_from_snapshot_before_cleanup(tmp_path):
    cfg = _flow_config(with_free=True)
    worker, root, _owner = _worker(tmp_path, cfg)
    _seed_free_group_copy(tmp_path)
    worker._reset_v2_report_context()
    owner_group = one_dragon.per_owner_script_group_path(SCRIPT, USER, "我的配置组")
    owner_group.write_text(
        json.dumps(
            {
                "name": "我的配置组",
                "index": 1,
                "config": {},
                "projects": [
                    {
                        "type": "Pathing",
                        "name": "月落银.json",
                        "folderName": "地方特产/挪德卡莱/月落银",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    observed: dict = {}

    async def fake_exec(groups, *, phase="执行层"):
        # 真实 _run_execution_layer 在同一次解析后保存这份报告；这里只模拟其结果。
        group_file = root / "User" / "ScriptGroup" / f"{groups[0]}.json"
        observed["groups_before_cleanup"] = json.loads(
            group_file.read_text(encoding="utf-8-sig")
        )
        report_log = SimpleNamespace(
            content=["地图追踪项目日志"],
            status="部分失败：1 个步骤未完成（已跳过继续）",
        )
        worker._last_execution_report = {
            "log": report_log,
            "steps": [
                {
                    "index": 1,
                    "total": 1,
                    "task": "月落银.json",
                    "project_kind": "pathing",
                    "ok": False,
                    "issue_text": "此追踪脚本未正常走完！",
                    "start": "12:00:00.000",
                    "end": "12:00:10.000",
                    "log_line": 0,
                }
            ],
        }
        worker._exec_launch_started = True
        worker._exec_stop_confirmed = True
        worker.cur_user_log = report_log
        return True

    worker._run_execution_layer = fake_exec
    result = await worker._run_free_flow_v2(
        {"action": "run", "engine": "mas_execution_layer"}
    )
    assert result["status"] == "partial"
    assert result["attempt_id"] == "free:1"
    assert result["steps"][0]["flow_id"] == "free"
    assert result["steps"][0]["outcome"] == "failed"
    assert result["steps"][0]["category_label"] == "月落银"
    assert result["steps"][0]["category_source"] == "layout"
    evidence = worker._v2_attempt_evidence["free"][0]
    assert evidence["routes"][0]["category_label"] == "月落银"
    assert evidence["routes"][0]["flow_id"] == "free"
    # 运行器返回时物化组已经删除，分类/身份仍保留在已冻结证据中。
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()
    assert not one_dragon.one_dragon_slot_path(root).exists()


async def test_daily_v2_resin_exhaustion_completes_with_neutral_annotation(tmp_path):
    cfg = _flow_config()
    worker, root, _owner = _worker(tmp_path, cfg)
    worker.drop_statistics_enabled = True
    worker._reset_v2_report_context()
    lines = [
        "MAS_STEP_BEGIN: uid-domain 自动秘境-测试\n",
        "MAS_STEP_RESIN_END: uid-domain 自动秘境-测试 树脂耗尽，任务结束\n",
        "MAS_PLAN_RESIN_END\n",
        "MAS_PLAN_DONE\n",
    ]

    async def fake_launch(phase: str):
        worker._v2_launch_started = True
        worker.cur_user_log = SimpleNamespace(content=lines, status="Success!")
        return True, True

    worker._launch_v2_native_once = fake_launch
    result = await worker._run_daily_flow_v2(
        {
            "action": "run",
            "engine": "native_daily_container",
            "steps": flows.plan_daily(cfg),
        }
    )
    assert result["status"] == "completed"
    assert result["warnings"] == []
    assert len(result["steps"]) == 1
    step = result["steps"][0]
    assert step["ok"] is True
    assert step["outcome"] == "success"
    assert step["issue_count"] == 0
    assert step["completion_note"] == "树脂耗尽，任务结束"
    assert step["completion_reason"] == "resin_exhausted"
    assert not step.get("warning_text")

    from bettergi_adapter.report import build_statistics_payload
    from bettergi_adapter.tools.run_report import build_run_report

    report = build_run_report(
        [result],
        evidence=worker._v2_attempt_evidence,
        drop_statistics_enabled=True,
    )
    assert report["status"] == "completed"
    assert report["warnings_count"] == 0
    assert report["drop_summary"]["applicable"] is False
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "测试账号",
            "start_time": "",
            "end_time": "",
            "user_result": "代理任务全部完成",
            "one_dragon_steps": result["steps"],
            "run_report": report,
        },
    )
    assert "日常流程：完成" in payload.summary.text
    assert "自动秘境-测试 完成（附注：树脂耗尽，任务结束）" in payload.summary.text
    assert "需关注" not in payload.summary.text
    assert "未获取到奖励识别结果" not in payload.text
    assert "✓ 完成" in payload.html
    assert not one_dragon.one_dragon_slot_path(root).exists()


async def test_execution_layer_cancellation_snapshots_partial_v2_evidence(
    tmp_path, monkeypatch
):
    """生产执行层在 CancelledError 绕过尾部汇总时仍保存已捕获日志。"""

    cfg = _flow_config(with_free=True)
    worker, _root, _owner = _worker(tmp_path, cfg)
    worker._flow_v2 = True
    worker.script_exe_path = "BetterGI.exe"
    worker.script_target_process_info = None
    worker.log_time_range = None
    worker.log_time_format = None
    worker.bettergi_process_manager = SimpleNamespace(open_process=AsyncMock())
    worker._bgi_alive = AsyncMock(return_value=True)
    log = SimpleNamespace(content=[], status="")

    async def set_state(**kwargs):
        if "content" in kwargs:
            log.content = list(kwargs["content"])
        if "status" in kwargs:
            log.status = kwargs["status"]

    log.set_state = AsyncMock(side_effect=set_state)
    worker.cur_user_item.add_log_record = AsyncMock(return_value=log)
    captured = [
        "MAS_STEP_BEGIN: uid-one 自动秘境-测试\n",
        '自动秘境：本轮奖励识别结果 "摩拉 x100"\n',
        "MAS_STEP_DONE: uid-one 自动秘境-测试\n",
        "MAS_STEP_BEGIN: uid-two 后续步骤\n",
    ]
    log_time = datetime.now(timezone.utc)

    class CancellingMonitor:
        def __init__(self, _time_range, _time_format, callback):
            self.callback = callback

        async def start_monitor_file(self, _path, _start):
            await self.callback(captured, log_time)
            raise asyncio.CancelledError

        async def stop(self):
            pass

    mod = importlib.import_module("bettergi_adapter.AutoProxy")
    monkeypatch.setattr(mod, "LogMonitor", CancellingMonitor)
    monkeypatch.setattr(mod, "point", lambda *args, **kwargs: None)

    with pytest.raises(asyncio.CancelledError):
        await worker._run_execution_layer(["group"])

    snapshot = worker._last_execution_report
    assert snapshot["log"] is log
    assert [step["task"] for step in snapshot["steps"]] == [
        "自动秘境-测试",
        "后续步骤",
    ]
    assert snapshot["steps"][0]["ok"] is True
    assert snapshot["steps"][1]["ok"] is False
    assert any("本轮奖励识别结果" in line for line in log.content)


async def test_cancelled_free_flow_keeps_completed_steps_rewards_and_snapshot(
    tmp_path, monkeypatch
):
    cfg = _flow_config(with_free=True)
    worker, _root, _owner = _worker(tmp_path, cfg)
    worker._reset_v2_report_context()
    worker.drop_statistics_enabled = True
    log = SimpleNamespace(
        content=[
            "MAS_STEP_BEGIN: uid-one 自动秘境-测试\n",
            '自动秘境：本轮奖励识别结果 "摩拉 x100"\n',
            "MAS_STEP_DONE: uid-one 自动秘境-测试\n",
            "MAS_STEP_BEGIN: uid-two 后续步骤\n",
        ],
        status="任务被用户手动中止",
        phase="执行层",
        set_state=AsyncMock(),
    )
    from bettergi_adapter.tools.one_dragon_report import parse_execution_layer_report

    raw_steps = parse_execution_layer_report("".join(log.content)) or []
    steps, events = worker._capture_v2_attempt("free", "free:1", log, raw_steps)
    assert events
    worker._flow_summary = {
        "status": "cancelled",
        "results": [
            flows.make_flow_result("activity", "skipped", reasons=["flow_disabled"]),
            flows.make_flow_result("daily", "skipped", reasons=["flow_disabled"]),
            flows.make_flow_result(
                "free",
                "cancelled",
                attempt_id="free:1",
                engine="mas_execution_layer",
                launches=1,
                reasons=["cancelled"],
                resource_possible=True,
            ),
        ],
    }
    worker.cur_user_item = SimpleNamespace(
        name="测试账号",
        result="任务被用户手动中止",
        iter_history_logs=lambda: [(datetime.now(timezone.utc), log)],
    )
    worker.script_info = SimpleNamespace(name="托管")
    worker.push_log_mode = "关闭"
    worker.route_report_mode = "跟随通用"
    worker._replay = SimpleNamespace(attach=lambda records, **kwargs: None)
    worker.user_start_time = datetime.now().astimezone()
    worker.cancelled = True
    worker.run_complete = False
    worker.execution_failure_summary = ""
    worker.task_info = SimpleNamespace()
    worker.cur_user_config = SimpleNamespace()
    worker.cur_user_log = log
    worker._persist_user_run_result = AsyncMock()
    worker._restore_one_dragon_config = lambda: None
    worker._push_dispatch_log = AsyncMock()
    save = AsyncMock()
    push = AsyncMock(return_value=SimpleNamespace(attempted=1))
    mod = importlib.import_module("bettergi_adapter.AutoProxy")
    monkeypatch.setattr(mod, "save_history", save)
    monkeypatch.setattr(mod.Notify, "push_statistics_report", push)

    await worker._finish_account_v2()

    records = save.await_args.args[0]
    assert len(records) == 1
    record = records[0]
    assert record.status == "cancelled"
    assert record.data["drop_statistics"].value == {"摩拉": 100}
    snapshot = record.data["bettergi_run_report_v1"].value
    assert snapshot["status"] == "cancelled"
    free = next(flow for flow in snapshot["flows"] if flow["flow_id"] == "free")
    assert free["status"] == "cancelled"
    assert free["attempts"][0]["steps"][0]["task"] == "自动秘境-测试"
    assert free["attempts"][0]["steps"][0]["ok"] is True
    assert free["attempts"][0]["drop_events"][0]["items"] == [
        {"name": "摩拉", "count": 100}
    ]
    payload = push.await_args.kwargs["payload"]
    assert "自由流程（日常后）：已取消" in payload.summary.text
    assert "摩拉: 100" in payload.summary.text


async def test_account_deadline_before_flows_is_timeout_not_skipped():
    worker = object.__new__(AutoProxyTask)
    worker._flow_v2 = True
    worker._reset_v2_report_context()
    worker.script_config = SimpleNamespace(run=SimpleNamespace(hard_time_limit=0.0001))
    record = SimpleNamespace(set_state=AsyncMock(), append_content=AsyncMock())
    worker.cur_user_log = None
    worker.cur_user_item = SimpleNamespace(
        name="测试账号",
        set_state=AsyncMock(),
        add_log_record=AsyncMock(return_value=record),
    )
    worker.script_info = SimpleNamespace(set_log=AsyncMock())

    async def slow_pre_flow():
        await asyncio.sleep(5)

    worker.run_account = slow_pre_flow
    await worker.main_logic()

    report = worker._build_v2_run_report()
    assert report["status"] == "timeout"
    assert report["terminal"]["kind"] == "timeout"
    assert report["terminal"]["reason"] == "account_time_limit"
    assert [flow["flow_id"] for flow in report["flows"]] == [
        "activity",
        "free_before",
        "daily",
        "free",
    ]
    assert all(flow["status"] == "blocked" for flow in report["flows"])
    assert all("account_time_limit" in flow["reasons"] for flow in report["flows"])
    from bettergi_adapter.tools.run_report import render_account_result

    text, symbol, _ = render_account_result(report)
    assert text.startswith("代理任务超时：")
    assert "本次未执行任何流程" not in text
    assert symbol == "✗"
    message = "运行超过 0.0001 分钟，已终止"
    record.set_state.assert_awaited_once_with(status=message)
    record.append_content.assert_awaited_once_with(message)


async def test_account_deadline_during_flow_preserves_completed_and_marks_timeout(
    tmp_path,
):
    cfg = _flow_config(with_free=True)
    worker, _root, _owner = _worker(tmp_path, cfg)
    worker._reset_v2_report_context()
    worker.script_config = SimpleNamespace(
        run=SimpleNamespace(hard_time_limit=0.003), uid=SCRIPT
    )
    worker.cur_user_config = SimpleNamespace(uid=USER)
    record = SimpleNamespace(set_state=AsyncMock(), append_content=AsyncMock())
    worker.cur_user_log = None
    worker.cur_user_item.add_log_record = AsyncMock(return_value=record)
    started = asyncio.Event()

    async def daily(entry):
        return flows.make_flow_result(
            "daily",
            "completed",
            engine="native_daily_container",
            launches=1,
            resource_possible=True,
        )

    async def slow_free(entry):
        started.set()
        await asyncio.sleep(60)

    worker._run_daily_flow_v2 = daily
    worker._run_free_flow_v2 = slow_free
    # 绕过 prepare/切号等其他账号边界，只把真实三流程状态机放进总时限内。
    worker.run_account = worker._run_account_v2
    await worker.main_logic()

    assert started.is_set()
    assert worker._flow_summary["results"][-1]["status"] == "cancelled"
    report = worker._build_v2_run_report()
    assert report["status"] == "timeout"
    statuses = {flow["flow_id"]: flow for flow in report["flows"]}
    assert statuses["daily"]["status"] == "completed"
    assert statuses["free"]["status"] == "blocked"
    assert "account_time_limit" in statuses["free"]["reasons"]
    assert "cancelled" not in statuses["free"]["reasons"]
    from bettergi_adapter.tools.run_report import render_account_result

    text, symbol, _ = render_account_result(report)
    assert text.startswith("代理任务超时：")
    assert symbol == "✗"
    assert statuses["daily"]["launches"] == 1
    record.set_state.assert_awaited_with(status="运行超过 0.003 分钟，已终止")


async def test_deadline_during_execution_cleanup_keeps_rewards_in_timeout_history(
    tmp_path, monkeypatch
):
    """监看已正常收到奖励，kill 等待进程退出时才到总时限：证据仍进入历史。"""

    cfg = _flow_config(with_free=True)
    worker, root, _owner = _worker(tmp_path, cfg)
    _seed_free_group_copy(tmp_path)
    worker._reset_v2_report_context()
    # 模拟复用 Worker：入口必须在首个 await 前丢掉上一轮引用。
    stale = SimpleNamespace(content=["旧轮不应被收口"])
    worker._last_execution_report = {"log": stale, "steps": [{"task": "旧步骤"}]}
    worker.drop_statistics_enabled = True
    worker.script_config = SimpleNamespace(
        run=SimpleNamespace(hard_time_limit=0.03, use_admin=False), uid=SCRIPT
    )
    worker.cur_user_config = SimpleNamespace(uid=USER)
    log = SimpleNamespace(content=[], status="")

    async def set_state(**kwargs):
        if "content" in kwargs:
            log.content = list(kwargs["content"])
        if "status" in kwargs:
            log.status = kwargs["status"]

    log.set_state = AsyncMock(side_effect=set_state)
    log.append_content = AsyncMock()
    log.phase = "执行层"
    worker.cur_user_item.add_log_record = AsyncMock(return_value=log)
    worker.cur_user_log = None
    worker.script_exe_path = "BetterGI.exe"
    worker.script_target_process_info = None
    worker.log_time_range = None
    worker.log_time_format = None
    worker.bettergi_process_manager = SimpleNamespace(open_process=AsyncMock())
    kill_calls = 0

    async def kill_at_cleanup():
        nonlocal kill_calls
        kill_calls += 1
        if kill_calls <= 2:
            return True  # 自由流程入口、执行层入口各确认一次旧进程
        if kill_calls == 3:
            assert worker._last_execution_report is not None
            await asyncio.sleep(60)  # 执行层收尾等待退出时到达总时限
        return True  # 取消已捕获后，外层第四次确认可以正常停止

    worker.kill_managed_process = AsyncMock(side_effect=kill_at_cleanup)
    captured = [
        "MAS_STEP_BEGIN: uid-one 自动秘境-测试\n",
        '自动秘境：本轮奖励识别结果 "摩拉 x100"\n',
        "MAS_STEP_DONE: uid-one 自动秘境-测试\n",
        f'配置组 "{GROUP}" 执行结束\n',
    ]
    log_time = datetime.now(timezone.utc)

    class NormalFinishingMonitor:
        def __init__(self, _time_range, _time_format, callback):
            self.callback = callback

        async def start_monitor_file(self, _path, _start):
            await self.callback(captured, log_time)

        async def stop(self):
            pass

    mod = importlib.import_module("bettergi_adapter.AutoProxy")
    monkeypatch.setattr(mod, "LogMonitor", NormalFinishingMonitor)
    monkeypatch.setattr(mod, "point", lambda *args, **kwargs: None)
    worker._run_daily_flow_v2 = AsyncMock(
        return_value=flows.make_flow_result(
            "daily",
            "completed",
            engine="native_daily_container",
            launches=1,
            resource_possible=True,
        )
    )
    worker.run_account = worker._run_account_v2

    await worker.main_logic()

    assert kill_calls >= 4
    assert worker._flow_summary["status"] == "cancelled"
    assert worker._last_execution_report["log"] is log
    assert [step["task"] for step in worker._last_execution_report["steps"]] == [
        "自动秘境-测试"
    ]

    worker.cur_user_item.iter_history_logs = lambda: [(datetime.now(timezone.utc), log)]
    worker.cur_user_item.result = "旧结果"
    worker.script_info.name = "托管"
    worker.push_log_mode = "关闭"
    worker.route_report_mode = "跟随通用"
    worker._replay = SimpleNamespace(attach=lambda records, **kwargs: None)
    worker.user_start_time = datetime.now().astimezone()
    worker.cancelled = False
    worker.run_complete = False
    worker.execution_failure_summary = ""
    worker.task_info = SimpleNamespace()
    worker._persist_user_run_result = AsyncMock()
    worker._restore_one_dragon_config = lambda: None
    save = AsyncMock()
    push = AsyncMock(return_value=SimpleNamespace(attempted=1))
    monkeypatch.setattr(mod, "save_history", save)
    monkeypatch.setattr(mod.Notify, "push_statistics_report", push)

    await worker._finish_account_v2()

    records = save.await_args.args[0]
    assert len(records) == 1
    record = records[0]
    assert record.status == "error"
    assert "运行超过 0.03 分钟，已终止" in record.message
    assert record.data["drop_statistics"].value == {"摩拉": 100}
    snapshot = record.data["bettergi_run_report_v1"].value
    assert snapshot["status"] == "timeout"
    assert snapshot["terminal"]["kind"] == "timeout"
    by_flow = {flow["flow_id"]: flow for flow in snapshot["flows"]}
    assert by_flow["daily"]["status"] == "completed"
    assert by_flow["free"]["status"] == "blocked"
    assert by_flow["free"]["reasons"] == ["account_time_limit"]
    free_steps = by_flow["free"]["attempts"][0]["steps"]
    assert free_steps[0]["task"] == "自动秘境-测试"
    assert free_steps[0]["ok"] is True
    assert by_flow["free"]["attempts"][0]["drop_events"][0]["items"] == [
        {"name": "摩拉", "count": 100}
    ]
    payload = push.await_args.kwargs["payload"]
    assert "代理任务超时：" in payload.summary.text
    assert "日常流程：完成" in payload.summary.text
    assert "自由流程（日常后）：被阻断" in payload.summary.text
    assert "账号运行达到总时限，已终止" in payload.summary.text
    assert "用户取消" not in payload.summary.text
    assert "摩拉: 100" in payload.summary.text
    assert not (root / "User" / "ScriptGroup" / f"{GROUP}.json").exists()
