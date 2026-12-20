"""队伍配置的命名高级策略：真实 AutoFight 字段解析、投影、分批与还原。"""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace

from bettergi_adapter.AutoProxy import AutoProxyTask
from bettergi_adapter.tools import (
    autofight,
    one_dragon,
    one_dragon_bridge,
    team_resolver,
)


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sample_strategies():
    return autofight.parse_advanced_strategies(
        json.dumps(
            [
                {
                    "name": "默认高级策略",
                    "settings": {
                        "general": {"swimmingEnabled": True},
                        "custom": {"timeout": 120},
                    },
                },
                {
                    "name": "速刷方案",
                    "settings": {
                        "general": {
                            "actionSchedulerByCd": "钟离,12;白术",
                            "swimmingEnabled": False,
                            "enableCombatTargeting": True,
                            "lockLostWaitTime": 0.75,
                            "targetingDetectionInterval": 40,
                            "damageNumberRecognitionMode": "Ocr",
                            "drawRecognitionResults": False,
                            "guardianAvatar": "4",
                            "guardianCombatSkip": True,
                            "guardianAvatarHold": True,
                            "burstEnabled": True,
                            "finishDetectConfig.fastCheckEnabled": True,
                            "finishDetectConfig.rotaryFactor": 6,
                        },
                        "leyline": {"LeyLineTimeout": 90},
                        "boss": {
                            "AutoBossReviveRetryCount": 2,
                            "AutoBossReturnToStatueAfterEachRound": True,
                            "AutoBossTimeout": 300,
                        },
                        "custom": {
                            "fightFinishDetectEnabled": True,
                            "timeout": 90,
                            "pickDropsAfterFightEnabled": True,
                            "pickDropsAfterFightSeconds": 20,
                            "kazuhaPickupEnabled": True,
                            "onlyPickEliteDropsMode": "Closed",
                        },
                    },
                },
            ],
            ensure_ascii=False,
        )
    )


def test_advanced_strategy_parser_only_keeps_real_scoped_autofight_fields():
    strategies = autofight.parse_advanced_strategies(
        json.dumps(
            [
                {
                    "name": " 默认高级策略 ",
                    "settings": {
                        "general": {"swimmingEnabled": True},
                        "boss": {"AutoBossTimeout": 360},
                    },
                },
                {
                    "name": " 战斗方案 ",
                    "settings": {
                        "general": {
                            "actionSchedulerByCd": "钟离;白术",
                            "drawRecognitionResults": False,
                            "CraftingBenchCountry": "枫丹",
                        },
                        "domain": {
                            "enableCombatTargeting": "true",
                            "lockLostWaitTime": "0.8",
                            "damageNumberRecognitionMode": "Ocr",
                            "originalResinUseCount": 5,
                            "guardianAvatar": "4",
                        },
                        "leyline": {
                            "guardianAvatar": "4",
                            "burstEnabled": 1,
                            "LeyLineTimeout": "90",
                            "enableCombatTargeting": True,
                        },
                        "boss": {
                            "finishDetectConfig.fastCheckEnabled": "true",
                            "finishDetectConfig.rotaryFactor": "10",
                            "AutoBossReviveRetryCount": "2",
                            "AutoBossReturnToStatueAfterEachRound": 1,
                            "AutoBossTimeout": "300",
                            "AutoBossRunCount": 99,
                            "fightFinishDetectEnabled": False,
                        },
                        "stygian": {"drawRecognitionResults": False},
                        "custom": {
                            "strategyName": "非法写入普通策略",
                            "autoFightEnabled": False,
                            "timeout": "90",
                            "onlyPickEliteDropsMode": "Closed",
                            "battleThresholdForLoot": "",
                            "kazuhaPickupEnabled": True,
                        },
                    },
                },
                {"name": " 战斗方案 ", "settings": {"custom": {"timeout": 999}}},
                {
                    "name": "坏值方案",
                    "settings": {
                        "domain": {"targetingDetectionInterval": 0},
                        "custom": {"timeout": "oops"},
                    },
                },
            ],
            ensure_ascii=False,
        )
    )
    assert [item["name"] for item in strategies] == [
        "默认高级策略",
        "战斗方案",
        "坏值方案",
    ]
    assert strategies[0]["settings"] == {
        "general": {"swimmingEnabled": True},
        "boss": {"AutoBossTimeout": 360},
    }
    parsed = strategies[1]["settings"]
    # drawRecognitionResults 也是多项共用的通用字段，允许保存在 general。
    # 旧存档分散在 domain/leyline/boss 的多项共用字段迁入 general；
    # 各专属页只保留任务专用字段，不再保留重复项。
    assert parsed["general"] == {
        "actionSchedulerByCd": "钟离;白术",
        "drawRecognitionResults": False,
        "enableCombatTargeting": True,
        "lockLostWaitTime": 0.8,
        "damageNumberRecognitionMode": 1,
        "guardianAvatar": "4",
        "burstEnabled": True,
        "finishDetectConfig.fastCheckEnabled": True,
        "finishDetectConfig.rotaryFactor": 10,
    }
    assert set(parsed) == {"general", "leyline", "boss", "custom"}
    assert parsed["leyline"] == {"LeyLineTimeout": 90}
    assert parsed["boss"] == {
        "AutoBossReviveRetryCount": 2,
        "AutoBossReturnToStatueAfterEachRound": True,
        "AutoBossTimeout": 300,
    }
    assert parsed["custom"] == {
        "timeout": 90,
        "onlyPickEliteDropsMode": "Closed",
        "battleThresholdForLoot": None,
        "kazuhaPickupEnabled": True,
    }
    assert strategies[2]["settings"] == {}
    assert (
        autofight.find_advanced_strategy(strategies, "不存在")["name"] == "默认高级策略"
    )
    assert autofight.find_advanced_strategy(strategies, "")["name"] == "默认高级策略"


def test_general_merges_into_every_scope_without_leaking_exclusive_fields():
    strategy = _sample_strategies()[1]
    domain = autofight.advanced_strategy_raw_values(strategy, "domain")
    assert domain["actionSchedulerByCd"] == "钟离,12;白术"
    assert domain["swimmingEnabled"] is False
    assert domain["enableCombatTargeting"] is True
    assert "guardianAvatar" not in domain
    assert "AutoBossTimeout" not in domain

    stylgian = autofight.advanced_strategy_raw_values(strategy, "stygian")
    assert stylgian["swimmingEnabled"] is False
    assert stylgian["enableCombatTargeting"] is True
    assert "guardianAvatar" not in stylgian

    custom = autofight.advanced_strategy_raw_values(strategy, "custom")
    assert custom["actionSchedulerByCd"] == "钟离,12;白术"
    assert custom["swimmingEnabled"] is False
    assert custom["timeout"] == 90
    assert custom["pickDropsAfterFightSeconds"] == 20
    assert "AutoBossTimeout" not in custom

    assert autofight.advanced_strategy_task_overrides(strategy, "boss") == {
        "rviveRetryCount": 2,
        "returnToStatueAfterEachRound": True,
        "timeout": 300,
    }
    assert autofight.advanced_strategy_task_overrides(strategy, "leyline") == {
        "timeout": 90
    }
    assert autofight.advanced_strategy_task_overrides(strategy, "domain") == {}
    assert autofight.advanced_strategy_task_overrides(strategy, "custom") == {}


def test_general_shared_fields_follow_applicability_and_drop_legacy_duplicates():
    raw = json.dumps(
        [
            {
                "name": "多项共用方案",
                "settings": {
                    "general": {
                        "actionSchedulerByCd": "通用CD",
                        "swimmingEnabled": True,
                        "enableCombatTargeting": True,
                        "lockLostWaitTime": 0.4,
                        "guardianAvatar": "3",
                        "finishDetectConfig.fastCheckEnabled": True,
                        # 以下字段不适用于通用页：只有个别任务消费，应留在专属页。
                        "timeout": 999,
                        "AutoBossTimeout": 111,
                        "kazuhaPickupEnabled": True,
                        "originalResinUseCount": 5,
                    },
                    "domain": {"lockLostWaitTime": 0.7},
                    "boss": {"guardianAvatar": "2"},
                    "custom": {"guardianAvatar": "4"},
                },
            }
        ],
        ensure_ascii=False,
    )
    strategy = autofight.parse_advanced_strategies(raw)[1]
    parsed = strategy["settings"]
    assert set(parsed) == {"general"}
    assert set(parsed["general"]) == {
        "actionSchedulerByCd",
        "swimmingEnabled",
        "enableCombatTargeting",
        "lockLostWaitTime",
        "guardianAvatar",
        "finishDetectConfig.fastCheckEnabled",
    }
    applicability = autofight.ADVANCED_STRATEGY_GENERAL_APPLICABILITY
    assert applicability["actionSchedulerByCd"] == (
        "domain",
        "leyline",
        "boss",
        "stygian",
        "custom",
    )
    assert applicability["enableCombatTargeting"] == (
        "domain",
        "boss",
        "stygian",
        "custom",
    )
    assert applicability["guardianAvatar"] == ("boss", "leyline", "custom")
    assert applicability["finishDetectConfig.fastCheckEnabled"] == ("boss", "custom")

    domain = autofight.advanced_strategy_raw_values(strategy, "domain")
    assert domain["actionSchedulerByCd"] == "通用CD"
    assert domain["swimmingEnabled"] is True
    assert domain["enableCombatTargeting"] is True
    # 旧存档里专属页的重复项不再保留，也不会覆盖既有通用值。
    assert domain["lockLostWaitTime"] == 0.4
    assert "guardianAvatar" not in domain
    assert "finishDetectConfig.fastCheckEnabled" not in domain
    assert "timeout" not in domain

    leyline = autofight.advanced_strategy_raw_values(strategy, "leyline")
    assert leyline == {
        "actionSchedulerByCd": "通用CD",
        "swimmingEnabled": True,
        "guardianAvatar": "3",
    }
    assert "enableCombatTargeting" not in leyline
    assert "finishDetectConfig.fastCheckEnabled" not in leyline

    boss = autofight.advanced_strategy_raw_values(strategy, "boss")
    assert boss["actionSchedulerByCd"] == "通用CD"
    assert boss["enableCombatTargeting"] is True
    assert boss["lockLostWaitTime"] == 0.4
    assert boss["finishDetectConfig.fastCheckEnabled"] is True
    assert boss["guardianAvatar"] == "3"
    assert "timeout" not in boss
    assert "AutoBossTimeout" not in boss

    stygian = autofight.advanced_strategy_raw_values(strategy, "stygian")
    assert stygian["actionSchedulerByCd"] == "通用CD"
    assert stygian["enableCombatTargeting"] is True
    assert stygian["lockLostWaitTime"] == 0.4
    assert "guardianAvatar" not in stygian
    assert "finishDetectConfig.fastCheckEnabled" not in stygian

    custom = autofight.advanced_strategy_raw_values(strategy, "custom")
    assert custom["actionSchedulerByCd"] == "通用CD"
    assert custom["enableCombatTargeting"] is True
    assert custom["finishDetectConfig.fastCheckEnabled"] is True
    assert custom["guardianAvatar"] == "3"
    assert "timeout" not in custom  # 通用里误填的 timeout 不得泄漏
    assert "kazuhaPickupEnabled" not in custom


def test_expanded_general_fields_are_projected_to_builtin_and_custom_carriers(tmp_path):
    strategy = autofight.parse_advanced_strategies(
        json.dumps(
            [
                {
                    "name": "多项共用方案",
                    "settings": {
                        "general": {
                            "actionSchedulerByCd": "通用CD",
                            "enableCombatTargeting": True,
                            "lockLostWaitTime": 0.4,
                            "guardianAvatar": "3",
                            "finishDetectConfig.fastCheckEnabled": True,
                        },
                        "custom": {
                            "timeout": 100,
                            "kazuhaPickupEnabled": True,
                        },
                    },
                }
            ],
            ensure_ascii=False,
        )
    )[1]
    config_path = tmp_path / "User" / "config.json"
    original = {
        "autoFightConfig": {
            "strategyName": "原生策略",
            "enableCombatTargeting": False,
            "lockLostWaitTime": 2.0,
            "guardianAvatar": "",
            "finishDetectConfig": {"fastCheckEnabled": False, "legacy": "keep"},
        }
    }
    _write_json(config_path, original)

    # 秘境：得到通用索敌/视觉字段，但不会写入不适用于秘境的盾奶或结束检测。
    origin = one_dragon.snapshot_global_battle_config(tmp_path)
    touched = autofight.apply_advanced_strategy_globals(
        tmp_path, strategy, "domain", origin=origin
    )
    fight = _read_json(config_path)["autoFightConfig"]
    assert fight["actionSchedulerByCd"] == "通用CD"
    assert fight["enableCombatTargeting"] is True
    assert fight["lockLostWaitTime"] == 0.4
    assert fight["guardianAvatar"] == ""
    assert fight["finishDetectConfig"]["fastCheckEnabled"] is False
    assert "timeout" not in fight
    autofight.restore_shared_defaults(
        tmp_path, {leaf: origin[leaf] for leaf in touched}
    )
    assert _read_json(config_path) == original

    # 首领：通用结束调优/盾奶直接生效（专属页不再存重复项）。
    origin = one_dragon.snapshot_global_battle_config(tmp_path)
    touched = autofight.apply_advanced_strategy_globals(
        tmp_path, strategy, "boss", origin=origin
    )
    fight = _read_json(config_path)["autoFightConfig"]
    assert fight["enableCombatTargeting"] is True
    assert fight["lockLostWaitTime"] == 0.4
    assert fight["guardianAvatar"] == "3"
    assert fight["finishDetectConfig"]["fastCheckEnabled"] is True
    assert fight["finishDetectConfig"]["legacy"] == "keep"
    assert "timeout" not in fight
    autofight.restore_shared_defaults(
        tmp_path, {leaf: origin[leaf] for leaf in touched}
    )

    # 自定义组：通用多项共用字段同样归并进来，专属页仅额外写拾取与超时。
    group = {
        "pathingConfig": {
            "enabled": True,
            "autoFightEnabled": False,
            "autoFightConfig": {
                "strategyName": "原生策略",
                "guardianAvatar": "原生",
                "finishDetectConfig": {"fastCheckEnabled": False, "legacy": "keep"},
            },
        }
    }
    updated = autofight.apply_advanced_strategy_to_group(group, strategy)
    auto = updated["pathingConfig"]["autoFightConfig"]
    assert updated["pathingConfig"]["autoFightEnabled"] is True
    assert auto["actionSchedulerByCd"] == "通用CD"
    assert auto["enableCombatTargeting"] is True
    assert auto["lockLostWaitTime"] == 0.4
    assert auto["finishDetectConfig"]["fastCheckEnabled"] is True
    assert auto["finishDetectConfig"]["legacy"] == "keep"
    assert auto["guardianAvatar"] == "3"
    assert auto["timeout"] == 100
    assert auto["kazuhaPickupEnabled"] is True
    assert auto["strategyName"] == "原生策略"


def test_advanced_globals_write_only_explicit_fields_and_restore_exactly(tmp_path):
    config_path = tmp_path / "User" / "config.json"
    original = {
        "autoFightConfig": {
            "strategyName": "原生策略",
            "enableCombatTargeting": False,
            "lockLostWaitTime": 2.0,
            "actionSchedulerByCd": "原生CD",
            "swimmingEnabled": True,
            "finishDetectConfig": {
                "rotaryFactor": 7,
                "battleEndProgressBarColor": "#legacy",
            },
            "unknownNativeKey": "keep",
        },
        "autoLeyLineOutcropConfig": {
            "fightConfig": {
                "strategyName": "原生策略",
                "swimmingEnabled": True,
                "guardianAvatar": "",
                "teamNames": "原生角色",
            }
        },
        "unrelated": {"keep": True},
    }
    _write_json(config_path, original)
    strategy = _sample_strategies()[1]

    origin = one_dragon.snapshot_global_battle_config(tmp_path)
    touched = autofight.apply_advanced_strategy_globals(
        tmp_path, strategy, "domain", origin=origin
    )
    assert touched
    fight = _read_json(config_path)["autoFightConfig"]
    assert fight["enableCombatTargeting"] is True
    assert fight["lockLostWaitTime"] == 0.75
    assert fight["targetingDetectionInterval"] == 40
    assert fight["damageNumberRecognitionMode"] == 1
    assert fight["drawRecognitionResults"] is False
    assert fight["actionSchedulerByCd"] == "钟离,12;白术"
    assert fight["swimmingEnabled"] is False
    # 专属字段不会串入秘境战斗：没有首领/盾奶/任务字段。
    assert "guardianAvatar" not in fight
    assert "burstEnabled" not in fight
    assert "AutoBossTimeout" not in fight
    assert "timeout" not in fight
    assert fight["strategyName"] == "原生策略"
    assert (
        fight["finishDetectConfig"] == original["autoFightConfig"]["finishDetectConfig"]
    )
    assert fight["unknownNativeKey"] == "keep"
    untouched_leyline = _read_json(config_path)["autoLeyLineOutcropConfig"]
    assert untouched_leyline == original["autoLeyLineOutcropConfig"]
    receipt = {leaf: origin[leaf] for leaf in touched}
    autofight.restore_shared_defaults(tmp_path, receipt)
    assert _read_json(config_path) == original

    # 地脉花专属：同时写自身 fightConfig；全局也得到其适用的通用/盾奶项。
    origin = one_dragon.snapshot_global_battle_config(tmp_path)
    touched = autofight.apply_advanced_strategy_globals(
        tmp_path, strategy, "leyline", origin=origin
    )
    written = _read_json(config_path)
    fight = written["autoFightConfig"]
    assert fight["actionSchedulerByCd"] == "钟离,12;白术"
    assert fight["swimmingEnabled"] is False
    assert fight["guardianAvatar"] == "4"
    assert fight["guardianCombatSkip"] is True
    assert fight["guardianAvatarHold"] is True
    assert fight["burstEnabled"] is True
    # 通用项不会把其他作用域的专属字段带进来。
    assert (
        "enableCombatTargeting" not in fight
        or fight["enableCombatTargeting"]
        is original["autoFightConfig"]["enableCombatTargeting"]
    )
    assert (
        fight["finishDetectConfig"] == original["autoFightConfig"]["finishDetectConfig"]
    )
    assert "AutoBossTimeout" not in fight
    leyline = written["autoLeyLineOutcropConfig"]["fightConfig"]
    assert leyline["actionSchedulerByCd"] == "钟离,12;白术"
    assert leyline["swimmingEnabled"] is False
    assert leyline["guardianAvatar"] == "4"
    assert leyline["guardianCombatSkip"] is True
    assert leyline["guardianAvatarHold"] is True
    assert leyline["burstEnabled"] is True
    assert leyline["strategyName"] == "原生策略"
    assert leyline["teamNames"] == "原生角色"
    assert "timeout" not in leyline  # LeyLineTimeout 是任务字段，不写 AutoFight 全局
    assert "enableCombatTargeting" not in leyline
    autofight.restore_shared_defaults(
        tmp_path, {leaf: origin[leaf] for leaf in touched}
    )
    assert _read_json(config_path) == original

    # 首领适用的通用项：结束检测调优 + 盾奶进入底稿；任务字段不写入全局配置。
    origin = one_dragon.snapshot_global_battle_config(tmp_path)
    touched = autofight.apply_advanced_strategy_globals(
        tmp_path, strategy, "boss", origin=origin
    )
    fight = _read_json(config_path)["autoFightConfig"]
    assert fight["finishDetectConfig"]["fastCheckEnabled"] is True
    assert fight["finishDetectConfig"]["rotaryFactor"] == 6
    assert fight["finishDetectConfig"]["battleEndProgressBarColor"] == "#legacy"
    assert fight["guardianAvatar"] == "4"
    assert fight["enableCombatTargeting"] is True
    assert "AutoBossReviveRetryCount" not in fight
    assert "AutoBossTimeout" not in fight
    assert "timeout" not in fight
    autofight.restore_shared_defaults(
        tmp_path, {leaf: origin[leaf] for leaf in touched}
    )
    assert _read_json(config_path) == original


def test_advanced_custom_profile_writes_group_runtime_copy_without_mutating_source():
    strategy = _sample_strategies()[1]
    original = {
        "pathingConfig": {
            "enabled": False,
            "autoFightEnabled": False,
            "partyName": "原生队",
            "autoFightConfig": {
                "strategyName": "原生策略",
                "timeout": 120,
                "finishDetectConfig": {"rotaryFactor": 12, "legacy": "keep"},
                "unknownNativeKey": "keep",
            },
        },
        "other": {"keep": True},
    }
    source_before = copy.deepcopy(original)
    updated = autofight.apply_advanced_strategy_to_group(original, strategy)
    assert original == source_before
    assert updated is not original
    pathing = updated["pathingConfig"]
    assert pathing["enabled"] is True
    assert pathing["autoFightEnabled"] is True
    assert pathing["partyName"] == "原生队"
    assert updated["other"] == {"keep": True}
    auto = pathing["autoFightConfig"]
    # 通用归并字段 + 自定义组专属字段写入组级 AutoFight。
    assert auto["actionSchedulerByCd"] == "钟离,12;白术"
    assert auto["swimmingEnabled"] is False
    assert auto["fightFinishDetectEnabled"] is True
    assert auto["timeout"] == 90
    assert auto["enableCombatTargeting"] is True
    assert auto["guardianAvatar"] == "4"
    assert auto["pickDropsAfterFightEnabled"] is True
    assert auto["pickDropsAfterFightSeconds"] == 20
    assert auto["kazuhaPickupEnabled"] is True
    assert auto["onlyPickEliteDropsMode"] == "Closed"
    assert auto["finishDetectConfig"]["rotaryFactor"] == 6
    assert auto["finishDetectConfig"]["legacy"] == "keep"
    # 策略选择与普通任务专属字段不进入组级 AutoFight。
    assert auto["strategyName"] == "原生策略"
    assert "AutoBossTimeout" not in auto
    assert "LeyLineTimeout" not in auto
    assert auto["unknownNativeKey"] == "keep"

    empty_profile = {"name": "空", "settings": {}}
    unchanged = {"pathingConfig": {"enabled": False, "autoFightEnabled": False}}
    assert (
        autofight.apply_advanced_strategy_to_group(unchanged, empty_profile)
        is unchanged
    )


def _advanced_worker(tmp_path):
    teams = [
        {
            "name": "主队",
            "strategy": "策略A",
            "advancedStrategy": "速刷方案",
            "enabled": True,
            "scenes": {"domain": [{"region": "璃月", "domain": "华池岩岫"}]},
        },
        {
            "name": "首领队",
            "strategy": "",
            "advancedStrategy": "首领方案",
            "enabled": True,
            "scenes": {"boss": [{"region": "璃月", "boss": "纯水精灵"}]},
        },
    ]
    advanced = _sample_strategies()
    advanced.append(
        {
            "name": "首领方案",
            "settings": {
                "leyline": {"LeyLineTimeout": 75, "guardianAvatar": "3"},
                "boss": {
                    "AutoBossReviveRetryCount": 5,
                    "AutoBossReturnToStatueAfterEachRound": True,
                    "AutoBossTimeout": 360,
                },
                "custom": {"timeout": 180},
            },
        }
    )
    worker = object.__new__(AutoProxyTask)
    worker.od_fields = SimpleNamespace(
        PartyName="通用队",
        AdvancedStrategies=json.dumps(advanced, ensure_ascii=False),
        AutoFightDefaults='{"enabled":true,"lockLostWaitTime":0.9,"swimmingEnabled":true}',
    )
    worker.use_mas_config = True
    worker.use_teams = True
    worker.cur_user_item = SimpleNamespace(name="scope")
    worker.script_info = SimpleNamespace(script_id="script")
    worker.one_dragon_teams = team_resolver.parse_teams(
        json.dumps(teams, ensure_ascii=False)
    )
    worker.advanced_strategies = autofight.parse_advanced_strategies(
        worker.od_fields.AdvancedStrategies
    )
    worker.advanced_step_profiles = {}
    worker.script_root_path = tmp_path
    return worker, advanced


def test_team_strategy_resolution_covers_builtin_tasks_and_batch_split(tmp_path):
    worker, _ = _advanced_worker(tmp_path)
    steps = [
        {
            "uid": "d1",
            "name": "自动秘境",
            "enabled": True,
            "settings": {
                "domainName": "华池岩岫",
                "weeklyDomainEnabled": False,
                "partyName": "通用队",
            },
        },
        {
            "uid": "d2",
            "name": "自动秘境",
            "enabled": True,
            "settings": {
                "domainName": "华池岩岫",
                "weeklyDomainEnabled": False,
                "partyName": "通用队",
            },
        },
        {
            "uid": "b1",
            "name": "自动首领讨伐",
            "enabled": True,
            "settings": {"bossName": "纯水精灵", "teamName": "通用队"},
        },
        {
            "uid": "s1",
            "name": "自动幽境危战",
            "enabled": True,
            "settings": {"fightTeamName": "主队"},
        },
        {
            "uid": "d3",
            "name": "自动秘境",
            "enabled": True,
            "settings": {
                "domainName": "无妄引咎密宫",
                "weeklyDomainEnabled": False,
                "partyName": "通用队",
            },
        },
        {
            "uid": "l1",
            "name": "自动地脉花",
            "enabled": True,
            "settings": {
                "leyLineDailyEnabled": True,
                "country": "蒙德",
                "leyLineOutcropType": "启示之花",
                "team": "首领队",
                "timeout": 1,
            },
        },
    ]
    assert (
        team_resolver.apply_teams_to_steps(
            steps, worker.one_dragon_teams, day_key="Monday"
        )
        == 3
    )
    assert steps[0]["settings"]["masTeamOverride"] == "主队"
    assert steps[2]["settings"]["masTeamOverride"] == "首领队"
    assert worker.one_dragon_teams[0]["advancedStrategy"] == "速刷方案"

    worker.plan_combat_steps = steps
    worker._apply_advanced_strategies_to_steps()
    assert worker.advanced_step_profiles == {
        "d1": "速刷方案",
        "d2": "速刷方案",
        "b1": "首领方案",
        "s1": "速刷方案",
        "d3": "默认高级策略",
        "l1": "首领方案",
    }
    # 首领任务字段仅覆盖被场景命中的首领步骤；原有步骤值被队伍高级策略压过。
    assert steps[2]["settings"]["rviveRetryCount"] == 5
    assert steps[2]["settings"]["returnToStatueAfterEachRound"] is True
    assert steps[2]["settings"]["timeout"] == 360
    # 地脉花按自身选队“首领队”的高级策略覆盖任务超时；不串用首领步骤值。
    assert steps[5]["settings"]["timeout"] == 75
    assert steps[5]["settings"]["team"] == "首领队"
    # 常规秘境步骤不获得任何任务专属字段。
    assert "timeout" not in steps[0]["settings"]
    assert "AutoBossTimeout" not in steps[2]["settings"]

    worker.exec_plan_steps = copy.deepcopy(steps)
    batches = worker._build_advanced_combat_batches()
    assert batches is not None
    assert [(key, [step["uid"] for step in batch]) for key, batch in batches] == [
        ("速刷方案\x1fdomain", ["d1", "d2"]),
        ("首领方案\x1fboss", ["b1"]),
        ("速刷方案\x1fstygian", ["s1"]),
        ("默认高级策略\x1fdomain", ["d3"]),
        ("首领方案\x1fleyline", ["l1"]),
    ]

    # 执行层相邻同作用域仅在同高级策略批次可合并；自定义段不受此限。
    worker._exec_group_scopes = [
        ("builtin-1", "builtin"),
        ("builtin-2", "builtin"),
        ("builtin-3", "builtin"),
        ("custom-1", "custom"),
        ("custom-2", "custom"),
        ("builtin-4", "builtin"),
    ]
    worker._exec_group_profiles = [
        "速刷方案\x1fdomain",
        "速刷方案\x1fdomain",
        "速刷方案\x1fboss",
        "",
        "",
        "速刷方案\x1fdomain",
    ]
    assert worker._execution_batches() == [
        (["builtin-1", "builtin-2"], "builtin"),
        (["builtin-3"], "builtin"),
        (["custom-1", "custom-2"], "custom"),
        (["builtin-4"], "builtin"),
    ]


def test_bridge_materializes_one_plan_project_per_advanced_batch(tmp_path):
    first = {"uid": "d1", "name": "自动秘境", "enabled": True, "settings": {}}
    second = {"uid": "b1", "name": "自动首领讨伐", "enabled": True, "settings": {}}
    arguments = dict(
        root_path=tmp_path,
        script_id="script",
        user_id=str(__import__("uuid").uuid4()),
        queue=[
            {"kind": "builtin", "name": "自动秘境", "enabled": True},
            {"kind": "builtin", "name": "自动首领讨伐", "enabled": True},
        ],
        plan_steps=[first, second],
        custom_kinds=frozenset({"js", "pathing", "keygroup", "keymouse"}),
    )
    plain = one_dragon_bridge.build_execution_segments(**arguments)
    assert len(plain) == 1
    assert "advancedStrategy" not in plain[0]
    batches = [("速刷方案\x1fdomain", [first]), ("首领方案\x1fboss", [second])]
    split = one_dragon_bridge.build_execution_segments(
        **arguments, combat_batches=batches
    )
    assert len(split) == 2
    assert [segment["scope"] for segment in split] == ["builtin", "builtin"]
    assert [segment["advancedStrategy"] for segment in split] == [
        "速刷方案\x1fdomain",
        "首领方案\x1fboss",
    ]
    uids = []
    for segment in split:
        project = segment["projects"][0]
        payload = json.loads(project["jsScriptSettingsObject"]["plan"])
        uids.append([step["uid"] for step in payload["steps"]])
    assert uids == [["d1"], ["b1"]]


def test_empty_advanced_strategies_keep_the_original_single_combat_batch(tmp_path):
    worker, _ = _advanced_worker(tmp_path)
    worker.advanced_strategies = autofight.parse_advanced_strategies("[]")
    worker.exec_plan_steps = [
        {"uid": "d1", "name": "自动秘境", "enabled": True, "settings": {}},
        {"uid": "b1", "name": "自动首领讨伐", "enabled": True, "settings": {}},
        {"uid": "s1", "name": "自动幽境危战", "enabled": True, "settings": {}},
        {"uid": "l1", "name": "自动地脉花", "enabled": True, "settings": {}},
    ]
    worker.advanced_step_profiles = {
        "d1": "默认高级策略",
        "b1": "已不存在的策略名",
        "s1": "默认高级策略",
        "l1": "默认高级策略",
    }
    batches = worker._build_advanced_combat_batches()
    assert len(batches) == 1
    key, steps = batches[0]
    assert key == "__none__"
    assert [step["uid"] for step in steps] == ["d1", "b1", "s1", "l1"]
    worker._exec_group_scopes = [("builtin-1", "builtin"), ("builtin-2", "builtin")]
    worker._exec_group_profiles = ["__none__", "__none__"]
    assert worker._execution_batches() == [(["builtin-1", "builtin-2"], "builtin")]


def test_materializer_writes_separate_builtin_groups_per_effective_strategy_batch(
    tmp_path,
):
    import uuid

    worker, _ = _advanced_worker(tmp_path)
    sid, uid = str(uuid.uuid4()), str(uuid.uuid4())
    worker.script_info = SimpleNamespace(script_id=sid)
    worker.cur_user_item = SimpleNamespace(user_id=uid, name="scope")
    worker.od_fields.PartyName = ""
    worker.od_fields.DailyRewardPartyName = ""
    worker.od_fields.AutoBossStrategyName = ""
    worker.od_fields.AutoFightDefaults = "{}"
    worker.config_owner = uid
    worker.use_execution_layer = True
    worker.use_custom_groups = False
    worker.one_dragon_custom_groups = []
    worker.custom_exec_enabled = False
    worker.one_dragon_groups = ["自动秘境", "自动首领讨伐"]
    worker.one_dragon_queue = [
        {"kind": "builtin", "name": "自动秘境", "enabled": True},
        {"kind": "builtin", "name": "自动首领讨伐", "enabled": True},
    ]
    worker.plan_mode = True
    worker.plan_combat_bases = {"自动秘境", "自动首领讨伐"}
    steps = [
        {
            "uid": "d1",
            "name": "自动秘境",
            "enabled": True,
            "settings": {"domainName": "华池岩岫", "weeklyDomainEnabled": False},
        },
        {
            "uid": "d2",
            "name": "自动秘境",
            "enabled": True,
            "settings": {"domainName": "华池岩岫", "weeklyDomainEnabled": False},
        },
        {
            "uid": "b1",
            "name": "自动首领讨伐",
            "enabled": True,
            "settings": {
                "bossName": "纯水精灵",
                # 队伍高级策略的首领任务字段应覆盖这个持久化步骤值。
                "timeout": 11,
            },
        },
    ]
    worker.plan_combat_steps = steps
    worker.advanced_step_profiles = {}
    assert (
        team_resolver.apply_teams_to_steps(
            steps, worker.one_dragon_teams, day_key="Monday"
        )
        == 3
    )
    worker._apply_advanced_strategies_to_steps()
    # 主队（速刷方案）由场景命中前两步；首领队（首领方案）命中第三步。
    assert steps[0]["settings"]["masTeamOverride"] == "主队"
    assert steps[1]["settings"]["masTeamOverride"] == "主队"
    assert steps[2]["settings"]["masTeamOverride"] == "首领队"
    assert steps[2]["settings"]["timeout"] == 360
    assert steps[2]["settings"]["rviveRetryCount"] == 5
    worker.exec_plan_steps = copy.deepcopy(steps)
    worker.default_strategy_path = ""
    worker.drop_statistics_enabled = False
    worker._materialized_script_groups = []
    worker._materialized_exec_groups = []
    worker.exec_group_names = []
    worker._native_runs_builtin_combat = False
    worker._native_runs_custom_groups = False

    worker._write_one_dragon_config()
    assert len(worker._materialized_exec_groups) == 2
    assert len(worker.exec_group_names) == 2
    assert worker._exec_group_scopes == [
        (worker.exec_group_names[0], "builtin"),
        (worker.exec_group_names[1], "builtin"),
    ]
    assert worker._exec_group_profiles == [
        "速刷方案\x1fdomain",
        "首领方案\x1fboss",
    ]
    assert worker._execution_batches() == [
        ([worker.exec_group_names[0]], "builtin"),
        ([worker.exec_group_names[1]], "builtin"),
    ]
    materialized = []
    for path in worker._materialized_exec_groups:
        group = _read_json(path)
        project = group["projects"][0]
        plan = json.loads(project["jsScriptSettingsObject"]["plan"])
        materialized.append([item["uid"] for item in plan["steps"]])
    assert materialized == [["d1", "d2"], ["b1"]]


def test_team_strategy_overrides_shared_defaults_and_restores_original(tmp_path):
    worker, _ = _advanced_worker(tmp_path)
    config_path = tmp_path / "User" / "config.json"
    original = {
        "autoFightConfig": {
            "strategyName": "原生策略",
            "enableCombatTargeting": False,
            "lockLostWaitTime": 2.0,
            "swimmingEnabled": True,
            "actionSchedulerByCd": "原生CD",
            "unknownNativeKey": "keep",
        },
        "autoLeyLineOutcropConfig": {
            "fightConfig": {"strategyName": "原生策略", "swimmingEnabled": True}
        },
        "unrelated": {"keep": True},
    }
    _write_json(config_path, original)
    worker._reseed_global_config = one_dragon.snapshot_global_battle_config(tmp_path)
    receipt = worker._apply_team_advanced_stage("速刷方案\x1fdomain")
    assert receipt
    fight = _read_json(config_path)["autoFightConfig"]
    # 共享默认提供 lockLostWaitTime=0.9，但队伍高级策略的显式 0.75 优先。
    assert fight["lockLostWaitTime"] == 0.75
    assert fight["enableCombatTargeting"] is True
    assert fight["targetingDetectionInterval"] == 40
    assert fight["damageNumberRecognitionMode"] == 1
    assert fight["drawRecognitionResults"] is False
    assert fight["actionSchedulerByCd"] == "钟离,12;白术"
    assert fight["swimmingEnabled"] is False
    # 共享默认自身会写完整默认值；这里确认队伍给 domain 的专属值没有串入。
    assert fight["guardianAvatar"] == ""
    assert fight["finishDetectConfig"]["rotaryFactor"] == 12
    assert fight["strategyName"] == "原生策略"
    assert fight["unknownNativeKey"] == "keep"
    worker._restore_shared_autofight_stage(receipt)
    assert _read_json(config_path) == original
    assert not any(leaf in worker._reseed_global_config for leaf in receipt)


def test_custom_segment_uses_its_selected_team_strategy_and_default_fallback(tmp_path):
    worker, _ = _advanced_worker(tmp_path)
    original_config = {
        "pathingConfig": {
            "enabled": True,
            "autoFightEnabled": False,
            "partyName": "主队",
            "autoFightConfig": {"strategyName": "原生策略", "timeout": 120},
        }
    }
    config_copy = copy.deepcopy(original_config)
    segments = [
        {
            "scope": "custom",
            "name": "主队路径组",
            "config": config_copy,
            "projects": [],
        },
        {
            "scope": "custom",
            "name": "首领队路径组",
            "config": {
                "pathingConfig": {
                    "enabled": True,
                    "autoFightEnabled": False,
                    "partyName": "首领队",
                    "autoFightConfig": {"timeout": 120},
                }
            },
            "projects": [],
        },
        {
            "scope": "custom",
            "name": "未指定队伍组",
            "config": {
                "pathingConfig": {
                    "enabled": False,
                    "autoFightEnabled": False,
                    "partyName": "",
                }
            },
            "projects": [],
        },
    ]
    worker._apply_advanced_profiles_to_custom_segments(segments)
    assert config_copy == original_config  # 源对象不被就地修改
    main_config = segments[0]["config"]["pathingConfig"]
    assert main_config["autoFightEnabled"] is True
    assert main_config["autoFightConfig"]["actionSchedulerByCd"] == "钟离,12;白术"
    assert main_config["autoFightConfig"]["timeout"] == 90
    assert main_config["autoFightConfig"]["pickDropsAfterFightSeconds"] == 20
    assert main_config["autoFightConfig"]["strategyName"] == "原生策略"
    assert segments[0]["advancedStrategy"] == "速刷方案"

    boss_config = segments[1]["config"]["pathingConfig"]
    assert boss_config["autoFightEnabled"] is True
    assert boss_config["autoFightConfig"]["timeout"] == 180
    # 首领方案：旧存档 leyline.guardianAvatar 已迁入通用，因此自定义组也继承该通用值；
    # 首领任务字段仍不会写入组级。
    assert "AutoBossTimeout" not in boss_config["autoFightConfig"]
    assert boss_config["autoFightConfig"]["guardianAvatar"] == "3"

    # 默认高级策略（无匹配队伍名时回落）有 custom.timeout=120，覆盖未指定队伍组的空值。
    fallback = segments[2]["config"]["pathingConfig"]
    assert fallback["autoFightEnabled"] is True
    assert fallback["autoFightConfig"]["timeout"] == 120


def test_task_advanced_mapping_resolves_by_task_and_weekday_without_leaking():
    raw = json.dumps(
        {
            "domain:default": "D0",
            "domain:Monday": "D1",
            "leyline:daily": "LD",
            "leyline:default": "L0",
            "leyline:Monday": "L1",
            "boss:default": "B",
            "stygian:default": "S",
            "custom:主队路径组": "C",
            "bad-number": 123,
            " ": "empty-key",
        },
        ensure_ascii=False,
    )
    mapping = autofight.parse_task_advanced_assignments(raw)
    assert mapping == {
        "domain:default": "D0",
        "domain:Monday": "D1",
        "leyline:daily": "LD",
        "leyline:default": "L0",
        "leyline:Monday": "L1",
        "boss:default": "B",
        "stygian:default": "S",
        "custom:主队路径组": "C",
    }
    resolve = autofight.task_advanced_strategy_for_step
    assert (
        resolve(mapping, "自动秘境", {"weeklyDomainEnabled": False}, "Monday") == "D0"
    )
    assert resolve(mapping, "自动秘境", {"weeklyDomainEnabled": True}, "Monday") == "D1"
    assert (
        resolve(mapping, "自动秘境", {"weeklyDomainEnabled": True}, "Tuesday") == "D0"
    )
    assert (
        resolve(mapping, "自动地脉花", {"leyLineDailyEnabled": True}, "Monday") == "LD"
    )
    weekly = {
        "leyLineDailyEnabled": False,
        "weeklyLeyLine": {
            "Monday": {"run": True},
            "Tuesday": {"run": True},
            "Wednesday": {"run": False},
        },
    }
    assert resolve(mapping, "自动地脉花", weekly, "Monday") == "L1"
    assert resolve(mapping, "自动地脉花", weekly, "Tuesday") == "L0"
    assert resolve(mapping, "自动地脉花", weekly, "Wednesday") == ""
    assert resolve(mapping, "自动首领讨伐", {}, "Monday") == "B"
    assert resolve(mapping, "自动幽境危战", {}, "Monday") == "S"
    assert resolve({}, "自动秘境", {}, "Monday") == ""
    assert mapping.get("custom:主队路径组") == "C"
    assert autofight.custom_task_advanced_strategy(mapping, "主队路径组") == "C"
    assert autofight.custom_task_advanced_strategy(mapping, "不存在") == ""
    assert autofight.parse_task_advanced_assignments("not-json") == {}
    assert autofight.parse_task_advanced_assignments(["bad"]) == {}


def test_explicit_task_strategy_overrides_matched_team_and_falls_back_to_default(
    tmp_path,
):
    worker, _ = _advanced_worker(tmp_path)

    def run(use_teams: bool, selected: str) -> dict:
        worker.use_teams = use_teams
        worker.task_advanced_strategies = {"boss:default": selected} if selected else {}
        steps = [
            {
                "uid": "boss-1",
                "name": "自动首领讨伐",
                "enabled": True,
                "settings": {
                    "bossName": "纯水精灵",
                    "masTeamOverride": "首领队",
                    "timeout": 11,
                },
            }
        ]
        worker.plan_combat_steps = steps
        worker._apply_advanced_strategies_to_steps()
        return {"profile": worker.advanced_step_profiles["boss-1"], "step": steps[0]}

    # 命中队伍「首领队」原本选的是 `首领方案`；任务栏显式选择必须压过它。
    explicit = run(True, "速刷方案")
    assert explicit["profile"] == "速刷方案"
    assert explicit["step"]["settings"]["rviveRetryCount"] == 2
    assert explicit["step"]["settings"]["timeout"] == 300
    assert explicit["step"]["settings"]["returnToStatueAfterEachRound"] is True

    # 即使队伍配置总开关关闭，任务栏自己的显式选择仍独立生效。
    assert run(False, "速刷方案")["profile"] == "速刷方案"
    # 策略已删除/引用失效：显式仍然压过队伍解析，并回落到默认高级策略。
    stale = run(True, "已删除的策略")
    assert stale["profile"] == "默认高级策略"
    assert "rviveRetryCount" not in stale["step"]["settings"]
    assert stale["step"]["settings"]["timeout"] == 11  # 不再套用首领方案的超时

    # 没有任务级选择时保持原行为：按命中的队伍配置解析。
    team = run(True, "")
    assert team["profile"] == "首领方案"
    assert team["step"]["settings"]["rviveRetryCount"] == 5
    assert team["step"]["settings"]["timeout"] == 360


def test_explicit_custom_group_strategy_overrides_team_profile(tmp_path):
    worker, _ = _advanced_worker(tmp_path)
    worker.task_advanced_strategies = {"custom:主队路径组": "默认高级策略"}
    segments = [
        {
            "scope": "custom",
            "name": "主队路径组",
            "config": {
                "pathingConfig": {
                    "enabled": True,
                    "autoFightEnabled": False,
                    "partyName": "主队",
                    "autoFightConfig": {"timeout": 120},
                }
            },
            "projects": [],
        }
    ]
    worker._apply_advanced_profiles_to_custom_segments(segments)
    assert segments[0]["advancedStrategy"] == "默认高级策略"
    auto = segments[0]["config"]["pathingConfig"]["autoFightConfig"]
    # 主队队伍行配置的是速刷方案（timeout 90 / 拾取20秒）；显式默认方案覆盖为 timeout120。
    assert auto["timeout"] == 120
    assert auto["swimmingEnabled"] is True
    assert "pickDropsAfterFightSeconds" not in auto
