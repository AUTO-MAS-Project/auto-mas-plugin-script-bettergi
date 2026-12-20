#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team
#
#   This file is part of AUTO-MAS.
#
#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of
#   the License, or (at your option) any later version.

"""BetterGI AutoFight 高级配置：共享默认值与自定义配置组组级配置。

共享默认值是适配层自有的可选覆盖层，不是原生配置镜像：

- ``AutoFightDefaults`` 只是一个 JSON 字符串字段，存在 ``Shared`` / ``OneDragon``；
- 字段仅服务四个内置战斗组，且每个字段只写到该任务真正会消费的原生位置；
- ``enabled=False`` 时完全不写原生；运行时由 AutoProxy 快照对应叶子并在结束后还原；
- 自定义 ``ScriptGroup`` 的组级 ``pathingConfig.autoFightConfig`` 独立读写，不混入共享层。

原生行为基线为 BetterGI 0.68.0。字段范围见 docs/bettergi-autofight-shared-defaults-draft.md。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable

from auto_mas_core.host.utils import get_logger

logger = get_logger("BetterGI 自动战斗高级配置")


def _as_bool() -> Callable[[Any], bool]:
    def convert(value: Any) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            text = value.strip().lower()
            if text in ("true", "1", "yes", "on"):
                return True
            if text in ("false", "0", "no", "off"):
                return False
        raise ValueError(f"需要布尔值，收到 {value!r}")

    return convert


def _as_int(lo: int | None = None, hi: int | None = None) -> Callable[[Any], int]:
    def convert(value: Any) -> int:
        if isinstance(value, bool):
            raise ValueError("布尔值不能作为整数设置")
        if isinstance(value, float) and not value.is_integer():
            raise ValueError("需要整数")
        number = int(str(value).strip()) if isinstance(value, str) else int(value)
        if lo is not None and number < lo:
            raise ValueError(f"不能小于 {lo}")
        if hi is not None and number > hi:
            raise ValueError(f"不能大于 {hi}")
        return number

    return convert


def _as_float(
    lo: float | None = None, hi: float | None = None
) -> Callable[[Any], float]:
    def convert(value: Any) -> float:
        if isinstance(value, bool):
            raise ValueError("布尔值不能作为数值设置")
        number = float(value)
        if number != number or number in (float("inf"), float("-inf")):
            raise ValueError("需要有限数值")
        if lo is not None and number < lo:
            raise ValueError(f"不能小于 {lo}")
        if hi is not None and number > hi:
            raise ValueError(f"不能大于 {hi}")
        return number

    return convert


def _as_text(max_length: int = 4096) -> Callable[[Any], str]:
    def convert(value: Any) -> str:
        if isinstance(value, (dict, list)) or value is None:
            raise ValueError("需要字符串")
        text = str(value)
        if len(text) > max_length:
            raise ValueError(f"字符串不能超过 {max_length} 个字符")
        return text

    return convert


_DAMAGE_MODES = {"disabled": 0, "ocr": 1, "color": 2, "0": 0, "1": 1, "2": 2}


def _as_damage_mode(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("伤害数字识别模式无效")
    if isinstance(value, int) and value in (0, 1, 2):
        return value
    key = str(value).strip().lower()
    if key not in _DAMAGE_MODES:
        raise ValueError("伤害数字识别模式必须是 Disabled/Ocr/Color")
    return _DAMAGE_MODES[key]


def _as_avatar_index(value: Any) -> str:
    text = "" if value is None else str(value).strip()
    if text and text not in ("1", "2", "3", "4"):
        raise ValueError("盾奶位只能是空值或队伍位置 1–4")
    return text


_ONLY_ELITE_MODES = (
    "Closed",
    "AllowAutoPickupForNonElite",
    "DisableAutoPickupForNonElite",
)


def _as_only_elite(value: Any) -> str:
    text = str(value or "Closed").strip()
    if text not in _ONLY_ELITE_MODES:
        raise ValueError("只拾取精英掉落模式无效")
    return text


def _as_optional_int(value: Any) -> int | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    number = _as_int()(value)
    if number < 0:
        raise ValueError("不能为负数")
    return number


# 共享默认值名使用与原生 JSON 一致的 camelCase；嵌套 finishDetectConfig 用点路径展平。
# 值类型 -> converter。只包含草案的 A/B 档以及首领专用结束检测调优。
_FINISH_CONVERTERS: dict[str, Callable[[Any], Any]] = {
    "fastCheckEnabled": _as_bool(),
    "fastCheckParams": _as_text(256),
    "checkAfterSwitchAvatar": _as_bool(),
    "checkEndDelay": _as_text(256),
    "beforeDetectDelay": _as_text(64),
    "rotateFindEnemyEnabled": _as_bool(),
    "rotaryFactor": _as_int(1, 13),
    "isFirstCheck": _as_bool(),
    "checkBeforeBurst": _as_bool(),
    "skipFightEndCheckWhenEnemyVisible": _as_bool(),
    "blockCheckBeforeBattleSeconds": _as_float(0, 10),
    "paimonEndCheckEnabled": _as_bool(),
    "paimonEndCheckDelay": _as_float(0.05, 0.4),
}

_SHARED_CONVERTERS: dict[str, Callable[[Any], Any]] = {
    "enabled": _as_bool(),
    # A 档：统一引擎通用默认
    "enableCombatTargeting": _as_bool(),
    "lockLostWaitTime": _as_float(0),
    "targetingDetectionInterval": _as_int(1, 200),
    "damageNumberRecognitionMode": _as_damage_mode,
    "drawRecognitionResults": _as_bool(),
    "swimmingEnabled": _as_bool(),
    # B 档：TXT 条件增强
    "actionSchedulerByCd": _as_text(1024),
    "guardianAvatar": _as_avatar_index,
    "guardianCombatSkip": _as_bool(),
    "guardianAvatarHold": _as_bool(),
    "burstEnabled": _as_bool(),
    **{f"finishDetectConfig.{key}": value for key, value in _FINISH_CONVERTERS.items()},
}

AUTOFIGHT_DEFAULTS_DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "enableCombatTargeting": False,
    "lockLostWaitTime": 0.5,
    "targetingDetectionInterval": 50,
    "damageNumberRecognitionMode": 2,
    "drawRecognitionResults": True,
    "swimmingEnabled": True,
    "actionSchedulerByCd": "",
    "guardianAvatar": "",
    "guardianCombatSkip": False,
    "guardianAvatarHold": False,
    "burstEnabled": False,
    "finishDetectConfig.fastCheckEnabled": False,
    "finishDetectConfig.fastCheckParams": "",
    "finishDetectConfig.checkAfterSwitchAvatar": False,
    "finishDetectConfig.checkEndDelay": "0.4;钟离,1.4;",
    "finishDetectConfig.beforeDetectDelay": "0.4",
    "finishDetectConfig.rotateFindEnemyEnabled": False,
    "finishDetectConfig.rotaryFactor": 12,
    "finishDetectConfig.isFirstCheck": False,
    "finishDetectConfig.checkBeforeBurst": False,
    "finishDetectConfig.skipFightEndCheckWhenEnemyVisible": False,
    "finishDetectConfig.blockCheckBeforeBattleSeconds": 0.0,
    "finishDetectConfig.paimonEndCheckEnabled": False,
    "finishDetectConfig.paimonEndCheckDelay": 0.2,
}

# 共享默认值在原生中的物化目标。
_SHARED_GLOBAL_KEYS = (
    "enableCombatTargeting",
    "lockLostWaitTime",
    "targetingDetectionInterval",
    "damageNumberRecognitionMode",
    "drawRecognitionResults",
    "swimmingEnabled",
    "actionSchedulerByCd",
    "guardianAvatar",
    "guardianCombatSkip",
    "guardianAvatarHold",
    "burstEnabled",
)
_SHARED_LEYLINE_KEYS = (
    "actionSchedulerByCd",
    "guardianAvatar",
    "guardianCombatSkip",
    "guardianAvatarHold",
    "burstEnabled",
    "swimmingEnabled",
)


def shared_global_leaves() -> tuple[tuple[str, ...], ...]:
    """共享默认层会写的全局 AutoFight 叶子（含首领结束调优）。"""
    leaves: list[tuple[str, ...]] = [
        ("autoFightConfig", key) for key in _SHARED_GLOBAL_KEYS
    ]
    leaves.extend(
        ("autoFightConfig", "finishDetectConfig", key) for key in _FINISH_CONVERTERS
    )
    return tuple(leaves)


def shared_leyline_leaves() -> tuple[tuple[str, ...], ...]:
    """共享默认层会写的地花专用 fightConfig 叶子。"""
    return tuple(
        ("autoLeyLineOutcropConfig", "fightConfig", key) for key in _SHARED_LEYLINE_KEYS
    )


def normalize_shared_defaults(raw: Any, *, strict: bool = False) -> dict[str, Any]:
    """规整共享默认为完整的扁平字典。

    ``raw`` 可为 JSON 字符串或 dict。存储/界面读取用 ``strict=False``（坏值回落）；
    保存用 ``strict=True``，任何已知字段的非法值都拒绝，未知键忽略。
    """

    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            if strict:
                raise ValueError("AutoFightDefaults 不是有效 JSON")
            raw = {}
    if not isinstance(raw, dict):
        if strict and raw is not None:
            raise ValueError("AutoFightDefaults 必须是对象")
        raw = {}
    out = copy.deepcopy(AUTOFIGHT_DEFAULTS_DEFAULTS)
    for key, converter in _SHARED_CONVERTERS.items():
        if key not in raw:
            continue
        try:
            out[key] = converter(raw[key])
        except (TypeError, ValueError) as e:
            if strict:
                raise ValueError(f"{key}: {e}") from e
            logger.warning(f"共享 AutoFight 字段 {key} 值无效，回落默认: {raw[key]!r}")
    return out


def dump_shared_defaults(values: dict[str, Any]) -> str:
    return json.dumps(values, ensure_ascii=False, separators=(",", ":"))


def _set_path(config: dict[str, Any], path: tuple[str, ...], value: Any) -> bool:
    current: Any = config
    for part in path[:-1]:
        if not isinstance(current, dict):
            return False
        child = current.get(part)
        if not isinstance(child, dict):
            child = {}
            current[part] = child
        current = child
    if not isinstance(current, dict):
        return False
    if current.get(path[-1]) == value and path[-1] in current:
        return False
    current[path[-1]] = value
    return True


def _leaf_state(config: dict[str, Any], leaf: tuple[str, ...]) -> tuple[bool, Any]:
    current: Any = config
    for part in leaf:
        if not isinstance(current, dict) or part not in current:
            return False, None
        current = current[part]
    return True, copy.deepcopy(current)


def apply_shared_defaults(
    root: Path,
    raw: Any,
    *,
    snapshot: dict[tuple[str, ...], tuple[bool, Any]] | None = None,
) -> bool:
    """把已启用的共享默认值写入原生全局配置。

    调用方必须在写前用 ``one_dragon.snapshot_global_battle_config`` 取得运行快照，并把
    同一份 ``snapshot`` 传进来：只有本次实际改写的叶子才登记原始值，结束时也只还原
    这些叶子，未注入的字段留给 BetterGI 原生设置。仅 ``enabled=True`` 时写入；返回是否
    实际改写了文件。
    """

    values = normalize_shared_defaults(raw, strict=False)
    if not values.get("enabled"):
        return False
    from . import one_dragon

    with one_dragon.GLOBAL_CONFIG_LOCK:
        config_path = one_dragon._global_config_path(root)
        config = one_dragon.read_file(config_path)
        if not isinstance(config, dict):
            config = {}
        changed = False

        def apply_leaf(leaf: tuple[str, ...], value: Any) -> None:
            nonlocal changed
            existed, current = _leaf_state(config, leaf)
            if existed and current == value:
                return
            if snapshot is not None and leaf not in snapshot:
                snapshot[leaf] = (existed, current if existed else None)
            changed |= _set_path(config, leaf, value)

        for key in _SHARED_GLOBAL_KEYS:
            apply_leaf(("autoFightConfig", key), values[key])
        for key in _FINISH_CONVERTERS:
            apply_leaf(
                ("autoFightConfig", "finishDetectConfig", key),
                values[f"finishDetectConfig.{key}"],
            )
        # 地花正常非空策略不会从全局 AutoFight 复制；A/B 中它可消费的字段写自己的 fightConfig。
        for key in _SHARED_LEYLINE_KEYS:
            apply_leaf(
                ("autoLeyLineOutcropConfig", "fightConfig", key),
                values[key],
            )
        if changed:
            one_dragon.write_file(config_path, config)
        return changed


def restore_shared_defaults(
    root: Path, snapshot: dict[tuple[str, ...], tuple[bool, Any]]
) -> None:
    """只撤回 ``apply_shared_defaults`` 实际登记并注入的叶子。"""
    from . import one_dragon

    one_dragon.restore_global_battle_leaves(root, snapshot)


# ---- 自定义 ScriptGroup：组级 pathingConfig.autoFightConfig ----

_GROUP_FINISH_CONVERTERS = dict(_FINISH_CONVERTERS)
_GROUP_SCALAR_CONVERTERS: dict[str, Callable[[Any], Any]] = {
    "strategyName": _as_text(1024),
    "fightFinishDetectEnabled": _as_bool(),
    "actionSchedulerByCd": _as_text(1024),
    "onlyPickEliteDropsMode": _as_only_elite,
    "pickDropsAfterFightEnabled": _as_bool(),
    "pickDropsAfterFightSeconds": _as_int(0, 86400),
    "battleThresholdForLoot": _as_optional_int,
    "kazuhaPickupEnabled": _as_bool(),
    "qinDoublePickUp": _as_bool(),
    "guardianAvatar": _as_avatar_index,
    "guardianCombatSkip": _as_bool(),
    "guardianAvatarHold": _as_bool(),
    "burstEnabled": _as_bool(),
    "kazuhaPartyName": _as_text(256),
    "swimmingEnabled": _as_bool(),
    "expBasedPickupEnabled": _as_bool(),
    "timeout": _as_int(1, 86400),
    "enableCombatTargeting": _as_bool(),
    "lockLostWaitTime": _as_float(0),
    "targetingDetectionInterval": _as_int(1, 200),
    "damageNumberRecognitionMode": _as_damage_mode,
    "drawRecognitionResults": _as_bool(),
}

_GROUP_FIELD_DEFAULTS: dict[str, Any] = {
    "strategyName": "根据队伍自动选择",
    "fightFinishDetectEnabled": True,
    "actionSchedulerByCd": "",
    "onlyPickEliteDropsMode": "Closed",
    "pickDropsAfterFightEnabled": True,
    "pickDropsAfterFightSeconds": 15,
    "battleThresholdForLoot": None,
    "kazuhaPickupEnabled": True,
    "qinDoublePickUp": False,
    "guardianAvatar": "",
    "guardianCombatSkip": False,
    "guardianAvatarHold": False,
    "burstEnabled": False,
    "kazuhaPartyName": "",
    "swimmingEnabled": True,
    "expBasedPickupEnabled": False,
    "timeout": 120,
    "enableCombatTargeting": False,
    "lockLostWaitTime": 0.5,
    "targetingDetectionInterval": 50,
    "damageNumberRecognitionMode": 2,
    "drawRecognitionResults": True,
    **{
        f"finishDetectConfig.{key}": AUTOFIGHT_DEFAULTS_DEFAULTS[
            f"finishDetectConfig.{key}"
        ]
        for key in _FINISH_CONVERTERS
    },
}


def _group_converters() -> dict[str, Callable[[Any], Any]]:
    return {
        **_GROUP_SCALAR_CONVERTERS,
        **{
            f"finishDetectConfig.{key}": converter
            for key, converter in _GROUP_FINISH_CONVERTERS.items()
        },
    }


def group_autofight_defaults() -> dict[str, Any]:
    """自定义组页面的初始值：C# AutoFightConfig 默认 + 外层 autoFightEnabled。"""
    return {"autoFightEnabled": True, **copy.deepcopy(_GROUP_FIELD_DEFAULTS)}


def _raw_group_value(raw: dict[str, Any], key: str) -> tuple[bool, Any]:
    current: Any = raw
    for part in key.split("."):
        if not isinstance(current, dict) or part not in current:
            return False, None
        current = current[part]
    return True, current


def _normalize_group_values(raw: Any, *, strict: bool) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raw = {}
    out = copy.deepcopy(_GROUP_FIELD_DEFAULTS)
    converters = _group_converters()
    for key, converter in converters.items():
        present, value = _raw_group_value(raw, key)
        if not present:
            continue
        try:
            out[key] = converter(value)
        except (TypeError, ValueError) as e:
            if strict:
                raise ValueError(f"{key}: {e}") from e
            logger.warning(f"配置组 AutoFight 字段 {key} 值无效，回落默认: {value!r}")
    return out


def _group_autofight_view(group: dict[str, Any]) -> dict[str, Any]:
    config = group.get("config") if isinstance(group.get("config"), dict) else {}
    pathing = (
        config.get("pathingConfig")
        if isinstance(config.get("pathingConfig"), dict)
        else {}
    )
    raw = (
        pathing.get("autoFightConfig")
        if isinstance(pathing.get("autoFightConfig"), dict)
        else {}
    )
    return {
        "autoFightEnabled": bool(pathing.get("autoFightEnabled", True)),
        **_group_team_view(group),
        **_normalize_group_values(raw, strict=False),
    }


# ---- 队伍配置：命名高级战斗策略（真实 AutoFight 覆盖） ----
#
# 五个战斗高级入口没有一份共同的“任务设置”，它们写的是不同载体上的 AutoFight 字段：
#   秘境/首领/危战 -> 全局 autoFightConfig；地脉花 -> 全局 + 自身 fightConfig；
#   自定义配置组 -> 组级 pathingConfig.autoFightConfig。
# 队伍高级策略只保存显式覆盖项，在运行时叠加到命中队伍所属的战斗阶段。

ADVANCED_STRATEGY_DEFAULT_NAME = "默认高级策略"
ADVANCED_STRATEGY_SCOPES = (
    "general",
    "domain",
    "leyline",
    "boss",
    "stygian",
    "custom",
)
ADVANCED_STRATEGY_UNIVERSAL_KEYS = ("actionSchedulerByCd", "swimmingEnabled")

_ADVANCED_TARGETING_KEYS = (
    "enableCombatTargeting",
    "lockLostWaitTime",
    "damageNumberRecognitionMode",
    "targetingDetectionInterval",
    "drawRecognitionResults",
)
_ADVANCED_GUARDIAN_KEYS = (
    "guardianAvatar",
    "guardianCombatSkip",
    "guardianAvatarHold",
    "burstEnabled",
)
_ADVANCED_PICKUP_KEYS = (
    "pickDropsAfterFightEnabled",
    "pickDropsAfterFightSeconds",
    "kazuhaPickupEnabled",
    "qinDoublePickUp",
    "expBasedPickupEnabled",
    "battleThresholdForLoot",
    "onlyPickEliteDropsMode",
    "kazuhaPartyName",
)
_ADVANCED_FINISH_KEYS = tuple(f"finishDetectConfig.{key}" for key in _FINISH_CONVERTERS)
_ADVANCED_ALL_TASK_SCOPES = ("domain", "leyline", "boss", "stygian", "custom")
_ADVANCED_TARGETING_SCOPES = ("domain", "boss", "stygian", "custom")
_ADVANCED_GUARDIAN_SCOPES = ("boss", "leyline", "custom")
_ADVANCED_FINISH_SCOPES = ("boss", "custom")
ADVANCED_STRATEGY_GENERAL_APPLICABILITY: dict[str, tuple[str, ...]] = {
    **{key: _ADVANCED_ALL_TASK_SCOPES for key in ADVANCED_STRATEGY_UNIVERSAL_KEYS},
    **{key: _ADVANCED_TARGETING_SCOPES for key in _ADVANCED_TARGETING_KEYS},
    **{key: _ADVANCED_GUARDIAN_SCOPES for key in _ADVANCED_GUARDIAN_KEYS},
    **{key: _ADVANCED_FINISH_SCOPES for key in _ADVANCED_FINISH_KEYS},
}
ADVANCED_STRATEGY_GENERAL_KEYS = tuple(ADVANCED_STRATEGY_GENERAL_APPLICABILITY)
_ADVANCED_SCOPE_RAW_KEYS: dict[str, frozenset[str]] = {
    # 多项共用字段只归并保存在 general；专属作用域仅保留超出通用归并的字段。
    "domain": frozenset(),
    "leyline": frozenset(),
    "boss": frozenset(),
    "stygian": frozenset(),
    "custom": frozenset(
        (
            "fightFinishDetectEnabled",
            *_ADVANCED_PICKUP_KEYS,
            "timeout",
        )
    ),
}
_ADVANCED_TASK_CONVERTERS: dict[str, Callable[[Any], Any]] = {
    "AutoBossReviveRetryCount": _as_int(0),
    "AutoBossReturnToStatueAfterEachRound": _as_bool(),
    "AutoBossTimeout": _as_int(1),
    "LeyLineTimeout": _as_int(0),
}
ADVANCED_STRATEGY_TASK_KEYS: dict[str, dict[str, str]] = {
    "boss": {
        "AutoBossReviveRetryCount": "rviveRetryCount",
        "AutoBossReturnToStatueAfterEachRound": "returnToStatueAfterEachRound",
        "AutoBossTimeout": "timeout",
    },
    "leyline": {"LeyLineTimeout": "timeout"},
}
ADVANCED_STRATEGY_TASK_KEYS_BY_SCOPE: dict[str, frozenset[str]] = {
    scope: frozenset(mapping) for scope, mapping in ADVANCED_STRATEGY_TASK_KEYS.items()
}


def _advanced_raw_converters() -> dict[str, Callable[[Any], Any]]:
    return {
        **_group_converters(),
        **_ADVANCED_TASK_CONVERTERS,
    }


def _sanitize_advanced_settings(raw: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, dict):
        return {}
    converters = _advanced_raw_converters()
    general_allowed = frozenset(ADVANCED_STRATEGY_GENERAL_KEYS)
    general: dict[str, Any] = {}
    incoming_general = raw.get("general")
    if isinstance(incoming_general, dict):
        for key, value in incoming_general.items():
            if key not in general_allowed or key not in converters:
                continue
            try:
                general[key] = converters[key](value)
            except (TypeError, ValueError) as error:
                logger.warning(f"高级策略 general.{key} 值无效，已忽略: {error}")
    specific_out: dict[str, dict[str, Any]] = {}
    for scope in ADVANCED_STRATEGY_SCOPES:
        if scope == "general":
            continue
        incoming = raw.get(scope)
        if not isinstance(incoming, dict):
            continue
        allowed = _ADVANCED_SCOPE_RAW_KEYS.get(scope, frozenset()) | (
            ADVANCED_STRATEGY_TASK_KEYS_BY_SCOPE.get(scope, frozenset())
        )
        clean: dict[str, Any] = {}
        for key, value in incoming.items():
            converter = converters.get(key)
            if converter is not None:
                # 旧存档的多项共用值原先分散在各专属作用域；迁移到通用基线，
                # 已有通用值优先，其余按固定作用域顺序取第一个有效值。
                applicable = ADVANCED_STRATEGY_GENERAL_APPLICABILITY.get(key)
                if applicable and scope in applicable and key not in general:
                    try:
                        general[key] = converter(value)
                    except (TypeError, ValueError) as error:
                        logger.warning(
                            f"高级策略旧字段 {scope}.{key} 值无效，已忽略: {error}"
                        )
                if key in allowed:
                    try:
                        clean[key] = converter(value)
                    except (TypeError, ValueError) as error:
                        logger.warning(
                            f"高级策略 {scope}.{key} 值无效，已忽略: {error}"
                        )
            elif key in allowed:
                logger.warning(f"高级策略 {scope}.{key} 不支持，已忽略")
        if clean:
            specific_out[scope] = clean
    out: dict[str, dict[str, Any]] = {}
    if general:
        out["general"] = general
    for scope in ADVANCED_STRATEGY_SCOPES:
        if scope != "general" and scope in specific_out:
            out[scope] = specific_out[scope]
    return out


def parse_advanced_strategies(raw: Any) -> list[dict[str, Any]]:
    """解析 ``OneDragon.AdvancedStrategies``，始终返回含默认策略的列表。

    只接受战斗高级字段目录中的键，避免旧任务配置或损坏数据进入运行时投影。
    """

    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else []
        except json.JSONDecodeError:
            logger.warning(
                "队伍高级策略 AdvancedStrategies 不是合法 JSON，已回退默认策略"
            )
            raw = []
    entries = raw if isinstance(raw, list) else []
    default: dict[str, Any] | None = None
    custom: list[dict[str, Any]] = []
    seen: set[str] = {ADVANCED_STRATEGY_DEFAULT_NAME}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        if name == ADVANCED_STRATEGY_DEFAULT_NAME:
            if default is None:
                default = _sanitize_advanced_settings(entry.get("settings"))
            continue
        if name in seen:
            continue
        seen.add(name)
        custom.append(
            {
                "name": name,
                "settings": _sanitize_advanced_settings(entry.get("settings")),
            }
        )
    return [
        {
            "name": ADVANCED_STRATEGY_DEFAULT_NAME,
            "settings": default if default is not None else {},
        },
        *custom,
    ]


def find_advanced_strategy(
    strategies: list[dict[str, Any]], name: Any
) -> dict[str, Any]:
    """按名字查策略；空值、失效引用与未知名称统一回落到默认高级策略。"""

    wanted = str(name or "").strip()
    if wanted:
        for strategy in strategies:
            if strategy.get("name") == wanted:
                return strategy
    for strategy in strategies:
        if strategy.get("name") == ADVANCED_STRATEGY_DEFAULT_NAME:
            return strategy
    return {"name": ADVANCED_STRATEGY_DEFAULT_NAME, "settings": {}}


def parse_task_advanced_assignments(raw: Any) -> dict[str, str]:
    """解析五项任务各自选用的高级策略映射；只保留非空字符串。"""

    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            logger.warning("任务高级策略 TaskAdvancedStrategies 不是合法 JSON，已忽略")
            return {}
    if not isinstance(raw, dict):
        return {}
    result: dict[str, str] = {}
    for key, value in raw.items():
        clean_key = str(key or "").strip()
        clean_value = str(value or "").strip() if isinstance(value, str) else ""
        if clean_key and clean_value:
            result[clean_key] = clean_value
    return result


def task_advanced_strategy_for_step(
    assignments: Any,
    base: str,
    settings: dict[str, Any],
    weekday: str = "",
) -> str:
    """取内置战斗步骤对应队伍栏显式选择的高级策略；未设置返回空串。

    秘境每日/每周默认行共用 ``domain:default``；地脉花每日用 ``leyline:daily``，
    每周默认/当天分别用 ``leyline:default`` / ``leyline:<weekday>``。只有当周任务
    启用时才使用当天选择，保持与队伍栏相同的执行/回落语义。
    """

    mapping = (
        assignments
        if isinstance(assignments, dict)
        else parse_task_advanced_assignments(assignments)
    )
    if not isinstance(mapping, dict) or not mapping:
        return ""
    if base == "自动秘境":
        flag = settings.get("weeklyDomainEnabled")
        use_weekly = not (flag is False or flag == "false")
        if not use_weekly:
            return str(mapping.get("domain:default") or "").strip()
        return str(
            mapping.get(f"domain:{weekday}") or mapping.get("domain:default") or ""
        ).strip()
    if base == "自动地脉花":
        if settings.get("leyLineDailyEnabled") is not False:
            return str(mapping.get("leyline:daily") or "").strip()
        weekly = settings.get("weeklyLeyLine")
        weekly = weekly if isinstance(weekly, dict) else {}
        today = weekly.get(weekday)
        today = today if isinstance(today, dict) else {}
        if today.get("run") is not True:
            return ""
        return str(
            mapping.get(f"leyline:{weekday}") or mapping.get("leyline:default") or ""
        ).strip()
    if base == "自动首领讨伐":
        return str(mapping.get("boss:default") or "").strip()
    if base == "自动幽境危战":
        return str(mapping.get("stygian:default") or "").strip()
    return ""


def custom_task_advanced_strategy(assignments: Any, group_name: str) -> str:
    """取自定义配置组实例显式选择的高级策略；未设置返回空串。"""

    mapping = (
        assignments
        if isinstance(assignments, dict)
        else parse_task_advanced_assignments(assignments)
    )
    if not isinstance(mapping, dict) or not group_name:
        return ""
    return str(mapping.get(f"custom:{group_name}") or "").strip()


def advanced_strategy_raw_values(
    strategy: dict[str, Any], scope: str
) -> dict[str, Any]:
    """得到某作用域的有效 AutoFight 覆盖：适用的通用项 + 该作用域专属项。

    通用项只向自己标注适用的任务投影；专属页同名键随后覆盖为仅该任务使用的值。
    """

    if scope not in ("domain", "leyline", "boss", "stygian", "custom"):
        return {}
    settings = strategy.get("settings")
    if not isinstance(settings, dict):
        return {}
    result: dict[str, Any] = {}
    general = settings.get("general")
    if isinstance(general, dict):
        for key, value in general.items():
            applicable = ADVANCED_STRATEGY_GENERAL_APPLICABILITY.get(key)
            if applicable and scope in applicable:
                result[key] = copy.deepcopy(value)
    specific = settings.get(scope)
    allowed = _ADVANCED_SCOPE_RAW_KEYS.get(scope, frozenset())
    if isinstance(specific, dict):
        for key, value in specific.items():
            if key in allowed:
                result[key] = copy.deepcopy(value)
    return result


def advanced_strategy_task_overrides(
    strategy: dict[str, Any], scope: str
) -> dict[str, Any]:
    """首领/地脉花专属页里属于本次 Plan 步骤的任务字段 → main.js 读取的键。"""

    mapping = ADVANCED_STRATEGY_TASK_KEYS.get(scope)
    settings = strategy.get("settings") if isinstance(strategy, dict) else None
    specific = settings.get(scope) if isinstance(settings, dict) else None
    if not mapping or not isinstance(specific, dict):
        return {}
    converters = _ADVANCED_TASK_CONVERTERS
    out: dict[str, Any] = {}
    for raw_key, plan_key in mapping.items():
        if raw_key not in specific:
            continue
        try:
            out[plan_key] = converters[raw_key](specific[raw_key])
        except (TypeError, ValueError) as error:
            logger.warning(f"高级策略 {scope}.{raw_key} 值无效，已忽略: {error}")
    return out


def apply_advanced_strategy_globals(
    root: Path,
    strategy: dict[str, Any],
    scope: str,
    *,
    origin: dict[tuple[str, ...], tuple[bool, Any]] | None = None,
) -> set[tuple[str, ...]]:
    """把队伍高级策略的内置战斗 AutoFight 覆盖写入原生全局/地脉花载体。

    只写策略中显式出现的字段，返回本次实际改写的叶子集合。``origin`` 是全局配置的
    原始快照（与共享默认共用）；未登记的叶子会把写入前的值登记进去，供本批次结束
    精确还原。调用顺序：先共享默认，再队伍高级策略，因此队伍策略优先。
    """

    if scope not in ("domain", "leyline", "boss", "stygian"):
        return set()
    values = advanced_strategy_raw_values(strategy, scope)
    if not values:
        return set()
    from . import one_dragon

    converters = _advanced_raw_converters()
    normalized: dict[str, Any] = {}
    for key, value in values.items():
        converter = converters.get(key)
        if converter is None:
            continue
        try:
            normalized[key] = converter(value)
        except (TypeError, ValueError) as error:
            logger.warning(f"高级策略 {scope}.{key} 值无效，已忽略: {error}")
    if not normalized:
        return set()

    touched: set[tuple[str, ...]] = set()
    with one_dragon.GLOBAL_CONFIG_LOCK:
        config_path = one_dragon._global_config_path(root)
        config = one_dragon.read_file(config_path)
        if not isinstance(config, dict):
            config = {}
        changed = False

        def apply_leaf(leaf: tuple[str, ...], value: Any) -> None:
            nonlocal changed
            existed, current = _leaf_state(config, leaf)
            if existed and current == value:
                return
            if origin is not None and leaf not in origin:
                origin[leaf] = (existed, current if existed else None)
            if _set_path(config, leaf, value):
                touched.add(leaf)
                changed = True

        for key, value in normalized.items():
            if key.startswith("finishDetectConfig."):
                finish_key = key.split(".", 1)[1]
                if finish_key in _FINISH_CONVERTERS:
                    apply_leaf(
                        ("autoFightConfig", "finishDetectConfig", finish_key), value
                    )
            elif key in _SHARED_GLOBAL_KEYS:
                apply_leaf(("autoFightConfig", key), value)

        # 地脉花正常使用自己的 fightConfig；通用项与盾奶四项同时写自身载体。
        if scope == "leyline":
            for key, value in normalized.items():
                if key in _SHARED_LEYLINE_KEYS:
                    apply_leaf(("autoLeyLineOutcropConfig", "fightConfig", key), value)
        if changed:
            one_dragon.write_file(config_path, config)
    return touched


def apply_advanced_strategy_to_group(config: Any, strategy: dict[str, Any]) -> Any:
    """把通用归并项 + 自定义组专属项写入运行时组级 AutoFight 配置副本。

    返回新的 config（不修改 owner 对象）。只有确有可写覆盖项时才打开组级
    AutoFight / pathing 开关；否则保留原组配置，不影响只靠其他项目运行的自定义组。
    """

    values = advanced_strategy_raw_values(strategy, "custom")
    if not values:
        return config
    result = copy.deepcopy(config) if isinstance(config, dict) else {}
    pathing = result.setdefault("pathingConfig", {})
    if not isinstance(pathing, dict):
        pathing = {}
        result["pathingConfig"] = pathing
    raw = pathing.setdefault("autoFightConfig", {})
    if not isinstance(raw, dict):
        raw = {}
        pathing["autoFightConfig"] = raw
    converters = _advanced_raw_converters()
    written = False
    for key, value in values.items():
        converter = converters.get(key)
        if converter is None:
            continue
        try:
            converted = converter(value)
        except (TypeError, ValueError) as error:
            logger.warning(f"高级策略 custom.{key} 值无效，已忽略: {error}")
            continue
        _set_path(raw, tuple(key.split(".")), converted)
        written = True
    if written:
        pathing["enabled"] = True
        pathing["autoFightEnabled"] = True
    return result


# ---- 自定义配置组独立选队：适配层三态 + 旧组原生配置兼容 ----
#
# 模式保存在 owner 配置组顶层的 ``masTeamSelection``（不进原生 PathingPartyConfig，
# 避免给 BGI 模型增加未知字段）。显式队伍本身仍写入原生 ``pathingConfig.partyName``，
# 运行时只物化到本次生成的执行层段副本，不改 owner 持久化文件。
GROUP_TEAM_SELECTION_KEY = "masTeamSelection"
GROUP_TEAM_MODES = ("native", "inherit", "fixed", "keep")


def _clean_team_name(value: Any) -> str:
    return str(value or "").strip()


def group_team_selection(group: dict[str, Any]) -> dict[str, str]:
    """读取自定义组选队设置（宽松回显）。

    没有适配层元数据时是旧数据：
    - 原生路径配置启用且 partyName 非空：显示为指定该队伍（原生路径本来就会切队）；
    - 其余情况：``native``，不凭空改变原生默认/条件选队行为。
    """

    meta = group.get(GROUP_TEAM_SELECTION_KEY)
    config = group.get("config") if isinstance(group.get("config"), dict) else {}
    pathing = (
        config.get("pathingConfig")
        if isinstance(config.get("pathingConfig"), dict)
        else {}
    )
    party = _clean_team_name(pathing.get("partyName"))
    if isinstance(meta, dict):
        mode = str(meta.get("mode") or "").strip().lower()
        if mode in ("inherit", "keep", "native"):
            return {"mode": mode, "teamName": ""}
        if mode == "fixed" and party:
            return {"mode": "fixed", "teamName": party}
    if party and pathing.get("enabled", True) is not False:
        return {"mode": "fixed", "teamName": party}
    return {"mode": "native", "teamName": ""}


def _group_team_view(group: dict[str, Any]) -> dict[str, str]:
    selection = group_team_selection(group)
    return {
        "teamMode": selection["mode"],
        "teamName": selection["teamName"],
    }


def materialize_group_team(
    group: dict[str, Any], general_party_name: str = ""
) -> dict[str, Any] | None:
    """计算该自定义组本次运行时使用的原生 config（不改 owner/group 原对象）。

    优先级与四项内置组的任务专用队伍同级（L2）：
    - ``fixed``：显式选择的队伍，压过顶部通用队伍；
    - ``inherit``：使用顶部通用战斗队伍，未设置则不切换；
    - ``keep``：显式保持当前队伍，不切换；
    - ``native``（旧组没有适配层模式）：config 原样保留，由 BGI 原生路径配置决定。

    前三态由适配层接管队伍字段：确保原生 ``pathingConfig.enabled`` 打开并使用
    解析后的 ``partyName``，避免 Enabled=false 时 BGI 又按地图追踪条件另选队伍。
    """

    config = group.get("config") if isinstance(group, dict) else None
    meta = group.get(GROUP_TEAM_SELECTION_KEY) if isinstance(group, dict) else None
    mode = str(meta.get("mode") or "").strip().lower() if isinstance(meta, dict) else ""
    if mode == "fixed":
        pathing = config.get("pathingConfig") if isinstance(config, dict) else None
        party = _clean_team_name(
            pathing.get("partyName") if isinstance(pathing, dict) else ""
        )
        if not party:
            mode = "native"
    elif mode not in ("inherit", "keep"):
        mode = "native"
    if mode == "native":
        return config

    result = copy.deepcopy(config) if isinstance(config, dict) else {}
    pathing = result.setdefault("pathingConfig", {})
    if not isinstance(pathing, dict):
        pathing = {}
        result["pathingConfig"] = pathing
    pathing["enabled"] = True
    if mode == "fixed":
        pathing["partyName"] = party
    elif mode == "inherit":
        pathing["partyName"] = _clean_team_name(general_party_name)
    else:
        pathing["partyName"] = ""
    return result


def read_group_autofight(
    root: Path,
    script_id: str,
    user_id: str,
    name: str,
    *,
    owner: str | None = None,
    source_name: str | None = None,
) -> dict[str, Any]:
    """读取自定义 ScriptGroup 的组级 AutoFight 视图（不因读取而落盘）。"""

    from . import one_dragon

    group = one_dragon.read_user_script_group(
        root, script_id, user_id, name, owner=owner, source_name=source_name
    )
    if not isinstance(group, dict) or not group:
        group = {}
    return _group_autofight_view(group)


def write_group_autofight(
    root: Path,
    script_id: str,
    user_id: str,
    name: str,
    settings: dict[str, Any],
    *,
    owner: str | None = None,
    source_name: str | None = None,
) -> dict[str, Any]:
    """把右栏高级设置合并写回 owner 的 ScriptGroup 副本。

    仅修改组级 ``pathingConfig.autoFightConfig``、``autoFightEnabled`` 及独立选队
    相关字段（模式元数据 + 原生 ``partyName``）；保留项目、其他 pathing 字段、
    原生模板扩展键/旧键。字段值先严格校验再落盘。
    """

    from . import one_dragon

    if not isinstance(settings, dict):
        raise ValueError("settings 必须为对象")
    group = one_dragon.read_user_script_group(
        root, script_id, user_id, name, owner=owner, source_name=source_name
    )
    if not isinstance(group, dict) or not group:
        # 队列多实例的 ``name`` 是带行后缀的副本键；首次保存尚无独立副本时，用运行时
        # 持有的原脚本名（缺省回退实例名解析）定位来源，但落盘仍写当前实例自己的副本。
        base = source_name or one_dragon._instance_base_name(name) or name
        group = one_dragon.resolve_custom_group(
            root, script_id, user_id, name, base, owner=owner
        )
    if not isinstance(group, dict) or not group:
        raise ValueError(f"配置组 {name} 不存在")
    group = copy.deepcopy(group)
    config = group.setdefault("config", {})
    if not isinstance(config, dict):
        raise ValueError("配置组 config 不是对象")
    pathing = config.setdefault("pathingConfig", {})
    if not isinstance(pathing, dict):
        raise ValueError("配置组 pathingConfig 不是对象")
    raw = pathing.setdefault("autoFightConfig", {})
    if not isinstance(raw, dict):
        raw = {}
        pathing["autoFightConfig"] = raw
    if "autoFightEnabled" in settings:
        enabled = _as_bool()(settings["autoFightEnabled"])
        pathing["autoFightEnabled"] = enabled
        if enabled:
            # 与原生组设置页勾选自动战斗时强制打开地图追踪配置同口径。
            pathing["enabled"] = True
    converters = _group_converters()
    for key, converter in converters.items():
        if key not in settings:
            continue
        try:
            value = converter(settings[key])
        except (TypeError, ValueError) as e:
            raise ValueError(f"{key}: {e}") from e
        _set_path(raw, tuple(key.split(".")), value)

    # 独立选队选项：mode 存适配层元数据，fixed 的队伍名继续落原生 partyName。
    if "teamMode" in settings or "teamName" in settings:
        requested = settings.get("teamMode")
        if requested is None:
            mode = "fixed"
        else:
            if not isinstance(requested, str):
                raise ValueError("teamMode 必须为字符串")
            mode = requested.strip().lower()
        if mode not in GROUP_TEAM_MODES:
            raise ValueError("teamMode 必须为 native / inherit / fixed / keep")
        if mode == "fixed":
            raw_name = settings.get("teamName")
            if not isinstance(raw_name, str):
                raise ValueError("teamName 必须为字符串")
            team_name = _clean_team_name(raw_name)
            if not team_name:
                raise ValueError("指定队伍时 teamName 不能为空")
            pathing["partyName"] = team_name
            pathing["enabled"] = True
            group[GROUP_TEAM_SELECTION_KEY] = {"mode": "fixed"}
        elif mode == "native":
            pathing["partyName"] = ""
            group.pop(GROUP_TEAM_SELECTION_KEY, None)
        else:
            pathing["partyName"] = ""
            group[GROUP_TEAM_SELECTION_KEY] = {"mode": mode}

    one_dragon.write_user_script_group(
        root, script_id, user_id, name, group, owner=owner
    )
    return _group_autofight_view(group)
