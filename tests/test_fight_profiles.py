"""完整默认基线模型：原生快照、继承、旧档迁移与全局交付边界。"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

from bettergi_adapter.AutoProxy import AutoProxyTask
from bettergi_adapter.tools import autofight, fight_profiles, one_dragon

# Reuse the isolated v2 worker factory without changing its legacy-model defaults.
sys.path.insert(0, str(Path(__file__).parent))
from test_v2_auto_proxy import _flow_config, _worker  # noqa: E402


def _write_config(
    root: Path,
    *,
    global_fight: dict | None = None,
    leyline: dict | None = None,
    boss: dict | None = None,
    leyline_timeout: int = 150,
):
    path = root / "User" / "config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "autoFightConfig": {
            "lockLostWaitTime": 0.5,
            "burstEnabled": False,
            "swimmingEnabled": True,
            **(global_fight or {}),
        },
        "autoLeyLineOutcropConfig": {
            "timeout": leyline_timeout,
            "fightConfig": {
                "burstEnabled": True,
                "lockLostWaitTime": 1.5,
                **(leyline or {}),
            },
        },
        "autoBossConfig": {
            "reviveRetryCount": 5,
            "returnToStatueAfterEachRound": True,
            "timeout": 300,
            **(boss or {}),
        },
    }
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _resolved_by_name(root: Path, raw, shared="{}"):
    return {
        item["name"]: item
        for item in fight_profiles.resolve_strategies(root, raw, shared)
    }


def test_native_baseline_is_complete_and_keeps_leyline_private_values(tmp_path):
    _write_config(
        tmp_path, global_fight={"burstEnabled": False}, leyline={"burstEnabled": True}
    )
    baseline = fight_profiles.read_native_baseline(tmp_path)
    assert set(baseline["general"]) == set(fight_profiles.GENERAL_KEYS)
    assert baseline["general"]["burstEnabled"] is False
    assert baseline["general"]["lockLostWaitTime"] == 0.5
    assert set(baseline["leyline"]) == set(fight_profiles.LEYLINE_KEYS)
    assert baseline["leyline"]["burstEnabled"] is True

    stored = fight_profiles.seed_from_native(tmp_path)
    assert stored[0]["schema"] == 2
    assert stored[0]["settings"]["general"] == baseline["general"]
    assert stored[0]["authored"] == {}
    assert stored[0]["leylineBase"] == baseline["leyline"]


def test_shared_defaults_seed_default_baseline_and_are_not_a_second_runtime_layer(
    tmp_path,
):
    _write_config(tmp_path)
    shared = json.dumps({"enabled": True, "lockLostWaitTime": 0.9}, ensure_ascii=False)
    baseline = fight_profiles._baseline_layers(tmp_path, shared)
    assert baseline["general"]["lockLostWaitTime"] == 0.9
    # 启用共享默认层会按原语义显式写入它管理的全部字段，包括地脉花六项。
    assert baseline["leyline"]["burstEnabled"] is False
    # 未启用时不改变原生值。
    plain = fight_profiles._baseline_layers(tmp_path, "{}")
    assert plain["general"]["lockLostWaitTime"] == 0.5


def test_schema2_custom_stragy_inherits_complete_default_and_overrides_only_its_delta(
    tmp_path,
):
    _write_config(tmp_path)
    stored = fight_profiles.seed_from_native(tmp_path)
    stored[0]["settings"]["general"]["enableCombatTargeting"] = True
    stored[0]["settings"]["boss"] = {"AutoBossReviveRetryCount": 2}
    stored.append(
        {
            "name": "省资源队",
            "schema": 2,
            "settings": {"general": {"lockLostWaitTime": 0.2}},
        }
    )
    resolved = _resolved_by_name(tmp_path, json.dumps(stored, ensure_ascii=False))
    default = resolved["默认高级策略"]["resolved_raw"]["domain"]
    custom = resolved["省资源队"]["resolved_raw"]["domain"]
    assert default["enableCombatTargeting"] is True
    assert custom["enableCombatTargeting"] is True  # 没写就继承默认策略
    assert custom["lockLostWaitTime"] == 0.2
    assert custom["targetingDetectionInterval"] == default["targetingDetectionInterval"]
    assert (
        autofight.advanced_strategy_task_overrides(resolved["省资源队"], "boss")[
            "rviveRetryCount"
        ]
        == 2
    )
    # 地脉花保留自己复制的原生值，不因全局默认 burst=False 被覆盖。
    assert resolved["默认高级策略"]["resolved_raw"]["leyline"]["burstEnabled"] is True


def test_legacy_migration_preserves_old_custom_not_inheriting_old_default(tmp_path):
    _write_config(tmp_path)
    raw = json.dumps(
        [
            {
                "name": "默认高级策略",
                "settings": {"general": {"enableCombatTargeting": True}},
            },
            {"name": "省资源队", "settings": {"general": {"lockLostWaitTime": 0.2}}},
        ],
        ensure_ascii=False,
    )
    shared = json.dumps({"enabled": True, "lockLostWaitTime": 0.9}, ensure_ascii=False)
    migrated = fight_profiles.prepare_for_editor(tmp_path, raw, shared)
    assert migrated[0]["schema"] == 2
    assert set(migrated[0]["settings"]["general"]) == set(fight_profiles.GENERAL_KEYS)
    assert migrated[0]["authored"] == {"general": {"enableCombatTargeting": True}}
    # 旧自定义自己真正写过的才算作者增量；迁移补的抵消项不算。
    assert migrated[1]["authored"] == {"general": {"lockLostWaitTime": 0.2}}
    # 旧自定义原先不继承旧默认策略的索敌开关，迁移用显式值抵消这一变化。
    custom_general = migrated[1]["settings"]["general"]
    assert custom_general["enableCombatTargeting"] is False
    assert custom_general["lockLostWaitTime"] == 0.2
    resolved = _resolved_by_name(tmp_path, json.dumps(migrated, ensure_ascii=False))
    assert (
        resolved["默认高级策略"]["resolved_raw"]["domain"]["enableCombatTargeting"]
        is True
    )
    assert (
        resolved["省资源队"]["resolved_raw"]["domain"]["enableCombatTargeting"] is False
    )
    assert resolved["省资源队"]["resolved_raw"]["domain"]["lockLostWaitTime"] == 0.2


def test_schema2_custom_leyline_override_does_not_leak_into_general(tmp_path):
    _write_config(tmp_path, global_fight={"burstEnabled": True})
    stored = fight_profiles.seed_from_native(tmp_path)
    stored.append(
        {
            "name": "地花专用",
            "schema": 2,
            "settings": {
                "general": {"lockLostWaitTime": 0.3},
                "leyline": {"burstEnabled": False},
                "custom": {"timeout": 90},
            },
        }
    )
    resolved = _resolved_by_name(tmp_path, json.dumps(stored, ensure_ascii=False))
    custom = resolved["地花专用"]
    assert custom["resolved_raw"]["leyline"]["burstEnabled"] is False
    # 地脉花私有覆盖不写回通用基线；首领仍继承默认/全局的 true。
    assert custom["effective_general"]["burstEnabled"] is True
    assert custom["resolved_raw"]["boss"]["burstEnabled"] is True
    assert (
        "lockLostWaitTime" not in custom["resolved_raw"]["leyline"]
    )  # 地花不消费索敌等待
    assert custom["settings"]["custom"]["timeout"] == 90


def test_migration_cancels_default_task_overrides_with_native_value_not_zero(tmp_path):
    _write_config(tmp_path, boss={"reviveRetryCount": 5})
    raw = json.dumps(
        [
            {
                "name": "默认高级策略",
                "settings": {"boss": {"AutoBossReviveRetryCount": 2}},
            },
            {"name": "无首领覆盖", "settings": {}},
        ],
        ensure_ascii=False,
    )
    migrated = fight_profiles.prepare_for_editor(tmp_path, raw)
    # 旧自定义不继承旧默认的首领重试；迁移必须补回原生实际值 5，而不是 0。
    assert migrated[1]["settings"]["boss"] == {"AutoBossReviveRetryCount": 5}
    resolved = _resolved_by_name(tmp_path, json.dumps(migrated, ensure_ascii=False))
    assert (
        autofight.advanced_strategy_task_overrides(resolved["默认高级策略"], "boss")[
            "rviveRetryCount"
        ]
        == 2
    )
    assert (
        autofight.advanced_strategy_task_overrides(resolved["无首领覆盖"], "boss")[
            "rviveRetryCount"
        ]
        == 5
    )


def test_migration_preserves_custom_global_and_leyline_values_per_scope(tmp_path):
    # 原生公共关闭爆发、地脉花开启；旧默认策略在 general 显式开启。
    _write_config(
        tmp_path, global_fight={"burstEnabled": False}, leyline={"burstEnabled": True}
    )
    raw = json.dumps(
        [
            {"name": "默认高级策略", "settings": {"general": {"burstEnabled": True}}},
            {"name": "未覆盖通用项", "settings": {}},
        ],
        ensure_ascii=False,
    )
    migrated = fight_profiles.prepare_for_editor(tmp_path, raw)
    custom_stored = migrated[1]["settings"]
    # 公共作用域抵消旧默认的 true；地脉花原先仍是自己的原生 true，不能被抵消成 false。
    assert custom_stored["general"]["burstEnabled"] is False
    assert custom_stored["leyline"]["burstEnabled"] is True
    resolved = _resolved_by_name(tmp_path, json.dumps(migrated, ensure_ascii=False))
    assert resolved["默认高级策略"]["resolved_raw"]["boss"]["burstEnabled"] is True
    assert resolved["默认高级策略"]["resolved_raw"]["leyline"]["burstEnabled"] is True
    assert resolved["未覆盖通用项"]["resolved_raw"]["boss"]["burstEnabled"] is False
    assert resolved["未覆盖通用项"]["resolved_raw"]["leyline"]["burstEnabled"] is True


def test_duplicated_default_preserves_effective_leyline_values(tmp_path):
    _write_config(
        tmp_path, global_fight={"burstEnabled": False}, leyline={"burstEnabled": True}
    )
    stored = fight_profiles.seed_from_native(tmp_path)
    source = stored[0]
    # 前端 duplicateAdvancedStrategy：复制完整通用快照，同时把已生效的地脉花
    # 值（leylineBase ⊕ 显式 leyline）写入副本的 leyline 增量。
    copied_settings = json.loads(json.dumps(source["settings"]))
    copied_settings["leyline"] = {
        **source["leylineBase"],
        **copied_settings.get("leyline", {}),
    }
    copied_item = {
        "name": "默认副本",
        "schema": 2,
        "settings": copied_settings,
        "authored": copy.deepcopy(source.get("authored", {})),
    }
    stored.append(copied_item)
    resolved = _resolved_by_name(tmp_path, json.dumps(stored, ensure_ascii=False))
    original = resolved["默认高级策略"]["resolved_raw"]
    copied = resolved["默认副本"]["resolved_raw"]
    assert copied["boss"]["burstEnabled"] == original["boss"]["burstEnabled"] is False
    assert (
        copied["leyline"]["burstEnabled"] == original["leyline"]["burstEnabled"] is True
    )
    explicit = fight_profiles.parse_explicit_strategies(
        json.dumps(stored, ensure_ascii=False)
    )
    assert explicit[1]["settings"] == {}  # 复制出的完整基线不是用户显式覆盖


def _custom_group_worker(stored: list[dict]):
    worker = object.__new__(AutoProxyTask)
    worker.use_teams = False
    worker.od_fields = SimpleNamespace(party_name="")
    worker.one_dragon_teams = []
    worker.advanced_strategies_explicit = fight_profiles.parse_explicit_strategies(
        json.dumps(stored, ensure_ascii=False)
    )
    return worker


def test_seeded_default_snapshot_does_not_override_free_custom_group(tmp_path):
    _write_config(tmp_path, global_fight={"burstEnabled": False})
    stored = fight_profiles.seed_from_native(tmp_path)
    # 原生全局 burst=false，而自由组自带 burst=true 且自动战斗/行走开关关闭。
    original = {
        "pathingConfig": {
            "enabled": False,
            "autoFightEnabled": False,
            "autoFightConfig": {"burstEnabled": True, "legacy": "keep"},
        }
    }
    segments = [{"scope": "custom", "config": copy.deepcopy(original)}]
    _custom_group_worker(stored)._apply_advanced_profiles_to_custom_segments(segments)
    # 默认快照完整 general 里的播种值没有 authored 归因，不构成显式覆盖。
    assert segments[0]["config"] == original
    assert "advancedStrategy" not in segments[0]
    assert (
        segments[0]["config"]["pathingConfig"]["autoFightConfig"]["burstEnabled"]
        is True
    )


def test_explicit_custom_group_override_still_applies_even_if_equal_to_native_baseline(
    tmp_path,
):
    _write_config(tmp_path, global_fight={"burstEnabled": False})
    stored = fight_profiles.seed_from_native(tmp_path)
    # 用户明确把默认策略的爆发设为 false；值恰好等于原生全局默认也不影响归因。
    stored[0]["authored"] = {"general": {"burstEnabled": False}}
    original = {
        "pathingConfig": {
            "enabled": True,
            "autoFightEnabled": False,
            "autoFightConfig": {"burstEnabled": True, "legacy": "keep"},
        }
    }
    source = copy.deepcopy(original)
    segments = [{"scope": "custom", "config": source}]
    _custom_group_worker(stored)._apply_advanced_profiles_to_custom_segments(segments)
    runtime = segments[0]["config"]["pathingConfig"]
    assert runtime["autoFightConfig"]["burstEnabled"] is False
    assert runtime["autoFightConfig"]["legacy"] == "keep"
    assert runtime["enabled"] is True
    assert runtime["autoFightEnabled"] is True
    # 显式覆盖只改运行副本，不反向污染原组配置。
    assert source == original


def _effective_worker(tmp_path: Path, stored: list[dict]):
    worker, root, _ = _worker(tmp_path, _flow_config())
    worker._advanced_inheritance_v2 = True
    worker.advanced_strategies = fight_profiles.resolve_strategies(
        root, json.dumps(stored, ensure_ascii=False)
    )
    steps = [
        {"uid": "u-domain", "name": "自动秘境", "settings": {}},
        {"uid": "u-boss", "name": "自动首领讨伐", "settings": {}},
    ]
    worker.exec_plan_steps = steps
    return worker, root


def test_full_effective_profiles_detect_one_sided_override_and_disjoint_leak(tmp_path):
    worker, root = _effective_worker(
        tmp_path, fight_profiles.seed_from_native(tmp_path)
    )
    stored = fight_profiles.prepare_for_editor(root, "[]")
    stored.append(
        {
            "name": "慢索敌队",
            "schema": 2,
            "settings": {"general": {"lockLostWaitTime": 0.2}},
        }
    )
    worker.advanced_strategies = fight_profiles.resolve_strategies(
        root, json.dumps(stored, ensure_ascii=False)
    )
    worker.advanced_step_profiles = {"u-domain": "慢索敌队", "u-boss": "默认高级策略"}
    _pairs, conflicts = worker._v2_advanced_global_plan()
    assert any(
        "lockLostWaitTime" in item
        and "0.2" in item
        and "慢索敌队/自动秘境" in item
        and "默认高级策略" in item
        for item in conflicts
    )

    # 不同字段各自局部覆盖：完整有效值在双方都不同，不能再以“叶子不重名”放行。
    stored = fight_profiles.prepare_for_editor(root, "[]")
    stored.append(
        {
            "name": "慢索敌",
            "schema": 2,
            "settings": {"general": {"lockLostWaitTime": 0.2}},
        }
    )
    stored.append(
        {
            "name": "开索敌",
            "schema": 2,
            "settings": {"general": {"enableCombatTargeting": True}},
        }
    )
    worker.advanced_strategies = fight_profiles.resolve_strategies(
        root, json.dumps(stored, ensure_ascii=False)
    )
    worker.advanced_step_profiles = {"u-domain": "慢索敌", "u-boss": "开索敌"}
    _pairs, conflicts = worker._v2_advanced_global_plan()
    assert any("lockLostWaitTime" in item for item in conflicts)
    assert any("enableCombatTargeting" in item for item in conflicts)


def test_same_effective_profile_merges_and_leyline_uses_private_carrier(tmp_path):
    stored = fight_profiles.seed_from_native(tmp_path)
    worker, root = _effective_worker(tmp_path, stored)
    worker.exec_plan_steps = [
        {"uid": "u-domain", "name": "自动秘境", "settings": {}},
        {"uid": "u-leyline", "name": "自动地脉花", "settings": {}},
        {"uid": "u-boss", "name": "自动首领讨伐", "settings": {}},
    ]
    worker.advanced_step_profiles = {
        "u-domain": "默认高级策略",
        "u-leyline": "默认高级策略",
        "u-boss": "默认高级策略",
    }
    # 原生全局 burst=false，地脉花自己的值=true；同默认策略也不应因此冲突。
    config = json.loads((root / "User" / "config.json").read_text(encoding="utf-8"))
    config["autoLeyLineOutcropConfig"]["fightConfig"]["burstEnabled"] = True
    (root / "User" / "config.json").write_text(
        json.dumps(config, ensure_ascii=False), encoding="utf-8"
    )
    worker.advanced_strategies = fight_profiles.resolve_strategies(
        root, json.dumps(stored, ensure_ascii=False)
    )
    pairs, conflicts = worker._v2_advanced_global_plan()
    assert conflicts == []
    assert ("默认高级策略", "leyline") in pairs
    strategy = autofight.find_advanced_strategy(
        worker.advanced_strategies, "默认高级策略"
    )
    leaves = autofight.advanced_strategy_global_leaves(
        strategy, "leyline", private_leyline_only=True
    )
    assert leaves
    assert all(
        leaf[:2] == ("autoLeyLineOutcropConfig", "fightConfig") for leaf in leaves
    )


def test_shared_defaults_update_inherited_snapshot_but_preserve_explicit_default_edits(
    tmp_path,
):
    _write_config(tmp_path)
    stored = fight_profiles.seed_from_native(tmp_path)
    stored[0]["settings"]["general"]["enableCombatTargeting"] = True
    old = autofight.normalize_shared_defaults("{}", strict=False)
    new = autofight.normalize_shared_defaults(
        json.dumps({"enabled": True, "lockLostWaitTime": 0.9}, ensure_ascii=False),
        strict=False,
    )
    updated = fight_profiles.sync_shared_defaults(
        tmp_path, json.dumps(stored, ensure_ascii=False), old, new
    )
    assert updated is not None
    general = updated[0]["settings"]["general"]
    assert general["lockLostWaitTime"] == 0.9
    assert general["enableCombatTargeting"] is True  # 默认策略上的显式编辑不被同步覆盖
    assert updated[0]["leylineBase"]["burstEnabled"] is False


def test_v2_private_apply_does_not_touch_public_autofight_leaf(tmp_path):
    _write_config(tmp_path)
    stored = fight_profiles.seed_from_native(tmp_path)
    resolved = fight_profiles.resolve_strategies(
        tmp_path, json.dumps(stored, ensure_ascii=False)
    )[0]
    origin = one_dragon.snapshot_global_battle_config(tmp_path)
    touched = autofight.apply_advanced_strategy_globals(
        tmp_path, resolved, "leyline", origin=origin, private_leyline_only=True
    )
    assert touched
    assert all(
        leaf[:2] == ("autoLeyLineOutcropConfig", "fightConfig") for leaf in touched
    )
    config = json.loads((tmp_path / "User" / "config.json").read_text(encoding="utf-8"))
    # 公共全局值未被地脉花镜像改动。
    assert config["autoFightConfig"]["lockLostWaitTime"] == 0.5
