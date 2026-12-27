#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team
#
#   This file is part of AUTO-MAS.
#
#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of the
#   License, or (at your option) any later version.

"""高级战斗策略的完整基线模型。

旧模型只保存各策略显式写出的字段。对 ``_v2`` 日常合并全局叶子时，“没有写出”
既可能表示继承基线，也没法判断另一个实例会不会被覆盖。这里引入版本化的
``schema=2`` 策略：

* 默认高级策略保存从原生 BetterGI 配置读取的完整基线，创建后即固定为快照；
* 自定义策略仍只保存显式增量，运行时在默认策略之上求完整有效值；
* 地脉花自己的 ``fightConfig`` 是独立载体，其原生值与全局限定值分开保存；
* schema=1 的旧存档迁移时，为旧自定义策略补上“抵消旧默认策略修改”的显式值，
  不改变它们升级前实际生效的配置。

本模块只计算数据，不写原生配置。原生值由 :func:`seed_from_native` 读取。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from auto_mas_core.host.utils import get_logger

from . import autofight

logger = get_logger("BetterGI 高级战斗策略基线")

SCHEMA_VERSION = 2

GENERAL_KEYS = tuple(autofight.ADVANCED_STRATEGY_GENERAL_KEYS)
LEYLINE_KEYS = tuple(
    key
    for key in GENERAL_KEYS
    if "leyline" in autofight.ADVANCED_STRATEGY_GENERAL_APPLICABILITY[key]
)
GLOBAL_SCOPES = ("domain", "boss", "stygian")


def _raw_entries(raw: Any) -> list[dict[str, Any]]:
    value = raw
    if isinstance(value, str):
        try:
            value = json.loads(value) if value.strip() else []
        except json.JSONDecodeError:
            return []
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def is_v2(raw: Any) -> bool:
    """只有带默认项 ``schema=2`` 标记的存档走新模型；缺标记的旧存档先迁移。"""

    for entry in _raw_entries(raw):
        if (
            str(entry.get("name") or "").strip()
            == autofight.ADVANCED_STRATEGY_DEFAULT_NAME
        ):
            try:
                return int(entry.get("schema") or 0) == SCHEMA_VERSION
            except (TypeError, ValueError):
                return False
    return False


def _converted(converter, value: Any, fallback: Any) -> Any:
    try:
        return converter(value)
    except (TypeError, ValueError):
        logger.warning("原生 AutoFight 字段值无效，使用原生默认值: %r", value)
        return copy.deepcopy(fallback)


def read_native_baseline(root: Path) -> dict[str, dict[str, Any]]:
    """读取一份完整的、适配层可管理的原生 AutoFight 快照。

    返回的 ``general`` 一定包含所有通用高级键；``leyline`` 包含地脉花适用的
    通用键。原生缺失字段使用 BGI 0.68.0 的字段默认值；坏值只回退该字段。
    """

    from . import one_dragon

    config = one_dragon.read_file(one_dragon._global_config_path(Path(root)))
    config = config if isinstance(config, dict) else {}
    raw_general = config.get("autoFightConfig")
    raw_general = raw_general if isinstance(raw_general, dict) else {}
    convert = autofight._advanced_raw_converters()
    general: dict[str, Any] = {}
    for key in GENERAL_KEYS:
        exists, value = autofight._raw_group_value(raw_general, key)
        fallback = autofight.AUTOFIGHT_DEFAULTS_DEFAULTS[key]
        general[key] = (
            _converted(convert[key], value, fallback)
            if exists
            else copy.deepcopy(fallback)
        )

    raw_leyline = config.get("autoLeyLineOutcropConfig")
    raw_leyline = (
        raw_leyline.get("fightConfig") if isinstance(raw_leyline, dict) else None
    )
    raw_leyline = raw_leyline if isinstance(raw_leyline, dict) else {}
    leyline: dict[str, Any] = {}
    for key in LEYLINE_KEYS:
        exists, value = autofight._raw_group_value(raw_leyline, key)
        # 地脉花文件缺失时，BGI 会从原生 AutoFightConfig 复制这些字段。
        fallback = general[key]
        leyline[key] = (
            _converted(convert[key], value, fallback)
            if exists
            else copy.deepcopy(fallback)
        )
    return {"general": general, "leyline": leyline}


def _overlay_shared(base: dict[str, Any], raw_shared: Any) -> dict[str, Any]:
    shared = autofight.normalize_shared_defaults(raw_shared, strict=False)
    result = copy.deepcopy(base)
    if not shared.get("enabled"):
        return result
    for key in GENERAL_KEYS:
        if key in shared:
            result[key] = copy.deepcopy(shared[key])
    return result


def read_native_task_baseline(root: Path) -> dict[str, dict[str, Any]]:
    """读取旧自定义策略未覆盖时实际继承到的原生任务级取值。

    迁移必须抵消默认策略里新增的任务项时，不能把“旧档没写”当成 0；这里按
    BGI 0.68 的任务配置键读取，缺失才用原生默认值。
    """

    from . import one_dragon

    config = one_dragon.read_file(one_dragon._global_config_path(Path(root)))
    config = config if isinstance(config, dict) else {}
    boss = config.get("autoBossConfig")
    boss = boss if isinstance(boss, dict) else {}
    leyline = config.get("autoLeyLineOutcropConfig")
    leyline = leyline if isinstance(leyline, dict) else {}
    revive_default = 3
    timeout_default = 240
    leyline_timeout_default = 120
    revive_raw = boss.get(
        "reviveRetryCount", boss.get("rviveRetryCount", revive_default)
    )
    return {
        "boss": {
            "AutoBossReviveRetryCount": int(revive_raw),
            "AutoBossReturnToStatueAfterEachRound": bool(
                boss.get("returnToStatueAfterEachRound", False)
            ),
            "AutoBossTimeout": int(boss.get("timeout", timeout_default)),
        },
        "leyline": {
            "LeyLineTimeout": int(leyline.get("timeout", leyline_timeout_default))
        },
    }


def _baseline_layers(root: Path, raw_shared: Any) -> dict[str, dict[str, Any]]:
    native = read_native_baseline(root)
    general = _overlay_shared(native["general"], raw_shared)
    shared = autofight.normalize_shared_defaults(raw_shared, strict=False)
    leyline = copy.deepcopy(native["leyline"])
    if shared.get("enabled"):
        for key in LEYLINE_KEYS:
            if key in shared:
                leyline[key] = copy.deepcopy(shared[key])
    return {
        "general": general,
        "leyline": leyline,
        "task": read_native_task_baseline(root),
    }


def _sanitize_v2_settings(raw: Any) -> dict[str, dict[str, Any]]:
    """校验 schema=2；与旧解析器不同，不把地脉花私有覆盖搬进 general。"""

    if not isinstance(raw, dict):
        return {}
    converters = autofight._advanced_raw_converters()
    out: dict[str, dict[str, Any]] = {}
    general_raw = raw.get("general")
    if isinstance(general_raw, dict):
        general: dict[str, Any] = {}
        for key in GENERAL_KEYS:
            if key not in general_raw:
                continue
            try:
                general[key] = converters[key](general_raw[key])
            except (TypeError, ValueError) as exc:
                logger.warning("高级策略 general.%s 值无效，已忽略: %s", key, exc)
        if general:
            out["general"] = general
    for scope in ("domain", "leyline", "boss", "stygian", "custom"):
        values = raw.get(scope)
        if not isinstance(values, dict):
            continue
        allowed = set(autofight._ADVANCED_SCOPE_RAW_KEYS.get(scope, ())) | set(
            autofight.ADVANCED_STRATEGY_TASK_KEYS_BY_SCOPE.get(scope, ())
        )
        if scope == "leyline":
            allowed.update(LEYLINE_KEYS)
        clean: dict[str, Any] = {}
        for key, value in values.items():
            if key not in allowed:
                logger.warning("高级策略 %s.%s 不支持，已忽略", scope, key)
                continue
            converter = converters.get(key)
            if converter is None:
                continue
            try:
                clean[key] = converter(value)
            except (TypeError, ValueError) as exc:
                logger.warning("高级策略 %s.%s 值无效，已忽略: %s", scope, key, exc)
        if clean:
            out[scope] = clean
    return out


def _parse_v2(raw: Any) -> list[dict[str, Any]]:
    by_name: dict[str, dict[str, Any]] = {}
    result: list[dict[str, Any]] = []
    converters = autofight._advanced_raw_converters()
    for entry in _raw_entries(raw):
        name = str(entry.get("name") or "").strip()
        if not name or name in by_name:
            continue
        item: dict[str, Any] = {
            "name": name,
            "schema": SCHEMA_VERSION,
            "settings": _sanitize_v2_settings(entry.get("settings")),
        }
        # settings 对默认项是完整有效快照（含原生播种值）；authored 只记录用户
        # 真正填写/修改过的增量。自由流程的自定义组只能消费后者，不能拿
        # settings 冒充显式覆盖，否则原生默认值会被写进组级配置。
        if "authored" in entry:
            item["authored"] = _sanitize_v2_settings(entry.get("authored"))
        base = entry.get("leylineBase")
        if isinstance(base, dict):
            item["leylineBase"] = {
                key: _converted(
                    converters[key],
                    base[key],
                    autofight.AUTOFIGHT_DEFAULTS_DEFAULTS[key],
                )
                for key in LEYLINE_KEYS
                if key in base
            }
        by_name[name] = item
        result.append(item)
    default_name = autofight.ADVANCED_STRATEGY_DEFAULT_NAME
    default = by_name.get(default_name)
    if default is None:
        default = {"name": default_name, "schema": SCHEMA_VERSION, "settings": {}}
        result.insert(0, default)
    result = [default, *[item for item in result if item is not default]]
    return result


def _general_for_scope(general: dict[str, Any], scope: str) -> dict[str, Any]:
    return {
        key: copy.deepcopy(general[key])
        for key in GENERAL_KEYS
        if scope in autofight.ADVANCED_STRATEGY_GENERAL_APPLICABILITY[key]
    }


def _resolved_profile(
    profile: dict[str, Any],
    *,
    default_general: dict[str, Any] | None,
    default_leyline: dict[str, Any] | None,
    baseline: dict[str, dict[str, Any]] | None,
    default_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """把一个存储项求成“每个作用域都有完整有效 raw 值”的运行时策略。"""

    own = profile.get("settings") if isinstance(profile.get("settings"), dict) else {}
    general = copy.deepcopy(
        default_general
        if default_general is not None
        else (baseline or {}).get("general", {})
    )
    # 默认策略自身存的是完整快照；自定义策略的 general 是显式增量。
    if default_general is None:
        general.update(
            {
                key: copy.deepcopy(value)
                for key, value in (own.get("general") or {}).items()
                if key in GENERAL_KEYS
            }
        )
        # 缺失字段用本次原生快照补齐（兼容不完整的旧 schema=2 数据）。
        for key, value in (baseline or {}).get("general", {}).items():
            general.setdefault(key, copy.deepcopy(value))
    else:
        general.update(
            {
                key: copy.deepcopy(value)
                for key, value in (own.get("general") or {}).items()
                if key in GENERAL_KEYS
            }
        )

    resolved_raw: dict[str, dict[str, Any]] = {}
    explicit_general = (
        own.get("general") if isinstance(own.get("general"), dict) else {}
    )
    for scope in ("domain", "leyline", "boss", "stygian", "custom"):
        raw = _general_for_scope(general, scope)
        # 专属页字段仍只按原规则投影（自定义组拾取、首领/地脉任务项等）。
        scoped = autofight.advanced_strategy_raw_values(
            {
                "name": profile.get("name"),
                "settings": {"general": {}, scope: own.get(scope) or {}},
            },
            scope,
        )
        raw.update(scoped)
        if scope == "leyline":
            base_leyline = (
                default_leyline
                if default_leyline is not None
                else (baseline or {}).get("leyline", {})
            )
            raw.update({key: copy.deepcopy(base_leyline[key]) for key in base_leyline})
            if default_general is None:
                raw.update(
                    {
                        key: copy.deepcopy(value)
                        for key, value in (own.get("leyline") or {}).items()
                        if key in LEYLINE_KEYS
                    }
                )
            else:
                # 自定义策略显式改了通用字段时，该字段对该实例的地脉花也生效。
                raw.update(
                    {
                        key: copy.deepcopy(value)
                        for key, value in explicit_general.items()
                        if key in LEYLINE_KEYS
                    }
                )
                raw.update(
                    {
                        key: copy.deepcopy(value)
                        for key, value in (own.get("leyline") or {}).items()
                        if key in LEYLINE_KEYS
                    }
                )
        resolved_raw[scope] = raw

    effective = copy.deepcopy(profile)
    effective["resolved_raw"] = resolved_raw
    effective["stored_settings"] = copy.deepcopy(own)
    if default_settings is not None:
        # 任务级/自定义组专属显式项同样以默认策略为基底；通用高级字段已由
        # resolved_raw 求值，这里的 settings 主要供任务字段使用。
        merged_settings = copy.deepcopy(default_settings)
        for scope, values in own.items():
            if isinstance(values, dict):
                merged_settings[scope] = {
                    **(merged_settings.get(scope) or {}),
                    **copy.deepcopy(values),
                }
        effective["settings"] = merged_settings
    # 有效的 general 用于后续层次和展示；task overrides 仍读原始 settings。
    effective["effective_general"] = copy.deepcopy(general)
    effective["effective_leyline"] = copy.deepcopy(resolved_raw["leyline"])
    return effective


def _default_effective(
    default: dict[str, Any], layers: dict[str, dict[str, Any]]
) -> tuple[dict[str, Any], dict[str, Any]]:
    own = default.get("settings") if isinstance(default.get("settings"), dict) else {}
    general = copy.deepcopy(layers["general"])
    general.update(
        {
            key: copy.deepcopy(value)
            for key, value in (own.get("general") or {}).items()
            if key in GENERAL_KEYS
        }
    )
    leyline = copy.deepcopy(layers["leyline"])
    stored_base = (
        default.get("leylineBase")
        if isinstance(default.get("leylineBase"), dict)
        else {}
    )
    leyline.update(
        {
            key: copy.deepcopy(value)
            for key, value in stored_base.items()
            if key in LEYLINE_KEYS
        }
    )
    # 默认策略显式填写的 leyline 覆盖优先于复制过来的原生值。
    leyline.update(
        {
            key: copy.deepcopy(value)
            for key, value in (own.get("leyline") or {}).items()
            if key in LEYLINE_KEYS
        }
    )
    return general, leyline


def resolve_strategies(
    root: Path, raw: Any, raw_shared: Any = "{}", *, migrate_legacy: bool = True
) -> list[dict[str, Any]]:
    """返回运行时有效策略列表；每个自定义项已合并默认基线。

    schema=1 旧存档只迁移到内存，不写用户配置；用户在编辑页保存时才由新格式替换。
    """

    layers = _baseline_layers(root, raw_shared)
    if is_v2(raw):
        parsed = _parse_v2(raw)
        default = parsed[0]
        default_general, default_leyline = _default_effective(default, layers)
        resolved = [
            _resolved_profile(
                default,
                default_general=None,
                default_leyline=None,
                baseline={"general": default_general, "leyline": default_leyline},
            )
        ]
        for item in parsed[1:]:
            resolved.append(
                _resolved_profile(
                    item,
                    default_general=default_general,
                    default_leyline=default_leyline,
                    baseline=None,
                    default_settings=default.get("settings") or {},
                )
            )
        return resolved
    if not migrate_legacy:
        return autofight.parse_advanced_strategies(raw)
    return migrate_legacy_strategies(raw, layers)


def migrate_legacy_strategies(
    raw: Any, layers: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """把旧“各自叠加共享默认值”的存档迁移到“默认基线 + 自定义增量”。

    旧自定义策略不继承默认策略自己的显式修改。为了保持升级行为，在迁移后的
    自定义增量中显式写回它原先继承到的基线值；这是唯一会在迁移时“补很多键”
    的地方，之后用户清掉该覆盖即可开始跟随默认策略。
    """

    legacy = autofight.parse_advanced_strategies(raw)
    old_default = legacy[0]
    universal_general = copy.deepcopy(layers["general"])
    native_leyline = copy.deepcopy(layers["leyline"])
    old_default_general = dict(old_default.get("settings", {}).get("general") or {})
    default_general = copy.deepcopy(universal_general)
    default_general.update(
        {
            key: copy.deepcopy(old_default_general[key])
            for key in GENERAL_KEYS
            if key in old_default_general
        }
    )
    # 默认项保留原来的任务专用配置，并把它的通用覆盖表达到地脉花专用项上。
    default_settings = copy.deepcopy(old_default.get("settings") or {})
    default_settings["general"] = copy.deepcopy(default_general)
    legacy_default_raw = {
        scope: autofight.advanced_strategy_raw_values(old_default, scope)
        for scope in ("domain", "leyline", "boss", "stygian", "custom")
    }
    default_leyline = copy.deepcopy(native_leyline)
    for key in LEYLINE_KEYS:
        if key in legacy_default_raw["leyline"]:
            default_leyline[key] = copy.deepcopy(legacy_default_raw["leyline"][key])
    # 地脉花保留原生私有值；默认策略原先的通用覆盖另存为显式 leyline 增量。
    leyline_overrides = dict(default_settings.get("leyline") or {})
    for key in LEYLINE_KEYS:
        if key in old_default_general and key in legacy_default_raw["leyline"]:
            leyline_overrides[key] = copy.deepcopy(legacy_default_raw["leyline"][key])
    if leyline_overrides:
        default_settings["leyline"] = leyline_overrides
    migrated: list[dict[str, Any]] = [
        {
            "name": autofight.ADVANCED_STRATEGY_DEFAULT_NAME,
            "schema": SCHEMA_VERSION,
            "settings": default_settings,
            "authored": copy.deepcopy(old_default.get("settings") or {}),
            "leylineBase": copy.deepcopy(native_leyline),
        }
    ]
    task_baseline = layers.get("task", {})
    for old in legacy[1:]:
        old_settings = copy.deepcopy(old.get("settings") or {})
        settings = copy.deepcopy(old_settings)
        explicit = (
            dict(old_settings.get("general"))
            if isinstance(old_settings.get("general"), dict)
            else {}
        )
        old_global_raw = {
            scope: autofight.advanced_strategy_raw_values(old, scope)
            for scope in GLOBAL_SCOPES
        }
        # 旧自定义在公共作用域上的值是 universal 基线 + 自己的显式项。
        # 新默认策略可能带有旧默认自己的修改，只对这些真实差异补显式值。
        for key in GENERAL_KEYS:
            target_scope = next(
                (
                    scope
                    for scope in GLOBAL_SCOPES
                    if scope in autofight.ADVANCED_STRATEGY_GENERAL_APPLICABILITY[key]
                ),
                None,
            )
            if target_scope is None:
                continue
            desired = old_global_raw[target_scope].get(key, universal_general[key])
            inherited = default_general[key]
            if desired != inherited:
                explicit[key] = copy.deepcopy(desired)
        if explicit:
            settings["general"] = explicit

        # 地脉花不是公共全局的镜像：逐项比较旧档实际私有值与“继承新默认后
        # 会被通用增量/默认地脉基线条目覆盖成什么”，不同才写 leyline 增量。
        old_leyline_raw = autofight.advanced_strategy_raw_values(old, "leyline")
        old_effective_leyline = copy.deepcopy(native_leyline)
        for key in LEYLINE_KEYS:
            if key in old_leyline_raw:
                old_effective_leyline[key] = copy.deepcopy(old_leyline_raw[key])
        leyline_delta = dict(settings.get("leyline") or {})
        for key in LEYLINE_KEYS:
            candidate = explicit[key] if key in explicit else default_leyline[key]
            if candidate != old_effective_leyline[key]:
                leyline_delta[key] = copy.deepcopy(old_effective_leyline[key])
        if leyline_delta:
            settings["leyline"] = leyline_delta

        # 旧自定义不继承旧默认的任务级覆盖；新格式会继承，因此用原生实际值
        # 作为显式增量抵消。旧自定义自己写过的字段原样保留，绝不把缺省当 0。
        for scope in ("boss", "leyline"):
            default_scope = default_settings.get(scope)
            if not isinstance(default_scope, dict):
                continue
            own_scope = settings.get(scope)
            own_scope = dict(own_scope) if isinstance(own_scope, dict) else {}
            native_scope = task_baseline.get(scope, {})
            for key in default_scope:
                if key not in own_scope and key in native_scope:
                    own_scope[key] = copy.deepcopy(native_scope[key])
            if own_scope:
                settings[scope] = own_scope
        migrated.append(
            {
                "name": old["name"],
                "schema": SCHEMA_VERSION,
                "settings": settings,
                "authored": copy.deepcopy(old_settings),
            }
        )
    return [item for item in resolve_strategies_from_layers(migrated, layers)]


def resolve_strategies_from_layers(
    stored: list[dict[str, Any]], layers: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    default = stored[0]
    default_general, default_leyline = _default_effective(default, layers)
    result = [
        _resolved_profile(
            default,
            default_general=None,
            default_leyline=None,
            baseline={"general": default_general, "leyline": default_leyline},
        )
    ]
    result.extend(
        _resolved_profile(
            item,
            default_general=default_general,
            default_leyline=default_leyline,
            baseline=None,
            default_settings=default.get("settings") or {},
        )
        for item in stored[1:]
    )
    return result


def seed_from_native(root: Path, raw_shared: Any = "{}") -> list[dict[str, Any]]:
    """创建新的 schema=2 存档：默认策略保存原生快照，不含自定义策略。"""

    layers = _baseline_layers(root, raw_shared)
    return [
        {
            "name": autofight.ADVANCED_STRATEGY_DEFAULT_NAME,
            "schema": SCHEMA_VERSION,
            "settings": {"general": layers["general"]},
            "authored": {},
            "leylineBase": layers["leyline"],
        }
    ]


def prepare_for_editor(
    root: Path, raw: Any, raw_shared: Any = "{}"
) -> list[dict[str, Any]]:
    """编辑页看到的新格式数据：保留用户增量，不把继承值复制进每个自定义策略。"""

    if is_v2(raw):
        return _parse_v2(raw)
    migrated_runtime = migrate_legacy_strategies(
        raw, _baseline_layers(root, raw_shared)
    )
    # 迁移函数返回的是已求值策略；编辑/持久化只保留存储形态。
    result: list[dict[str, Any]] = []
    for item in migrated_runtime:
        stored_item = {
            "name": item["name"],
            "schema": SCHEMA_VERSION,
            "settings": copy.deepcopy(
                item.get("stored_settings", item.get("settings")) or {}
            ),
        }
        if item is migrated_runtime[0]:
            stored_item["leylineBase"] = copy.deepcopy(item.get("leylineBase") or {})
        stored_item["authored"] = copy.deepcopy(
            item.get("authored", item.get("stored_settings", {})) or {}
        )
        result.append(stored_item)
    return result


def serialize_for_storage(strategies: list[dict[str, Any]]) -> str:
    """去掉运行时求值字段后序列化；便于调用方复用统一形状。"""

    stored = []
    for item in strategies:
        clean = {
            "name": item["name"],
            "schema": SCHEMA_VERSION,
            "settings": copy.deepcopy(item.get("settings") or {}),
        }
        if isinstance(item.get("leylineBase"), dict):
            clean["leylineBase"] = copy.deepcopy(item["leylineBase"])
        if isinstance(item.get("authored"), dict):
            clean["authored"] = copy.deepcopy(item["authored"])
        stored.append(clean)
    return json.dumps(stored, ensure_ascii=False, separators=(",", ":"))


def parse_explicit_strategies(raw: Any) -> list[dict[str, Any]]:
    """只返回真正由用户填写的高级覆盖，供自由流程的自定义组使用。

    schema=2 的 ``settings`` 保存默认项完整快照、以及为迁移保留旧行为生成的
    抵消项；它们不是用户可以归因的显式覆盖。``authored`` 才是编辑过程中记录
    的增量。无 ``authored`` 的旧数据按“没有可证实的显式覆盖”处理；仍在使用的
    schema=1 旧档则保持原解析语义。
    """

    if not is_v2(raw):
        return autofight.parse_advanced_strategies(raw)
    return [
        {
            "name": item["name"],
            "schema": SCHEMA_VERSION,
            "settings": copy.deepcopy(item.get("authored") or {}),
        }
        for item in _parse_v2(raw)
    ]


def sync_shared_defaults(
    root: Path, raw_strategies: Any, old: dict[str, Any], new: dict[str, Any]
) -> dict[str, Any] | None:
    """把共享默认值的变更同步进 schema=2 的默认快照。

    只修改当前值仍等于“旧共享基线”的字段：用户显式改过的默认策略值保持不动。
    旧存档（schema=1）返回 ``None``，继续由旧的运行时共享层处理。
    """

    if not is_v2(raw_strategies):
        return None
    native = read_native_baseline(root)
    stored = prepare_for_editor(root, raw_strategies, "{}")
    default = stored[0]
    general = default.setdefault("settings", {}).setdefault("general", {})
    for key in GENERAL_KEYS:
        expected_old = old[key] if old.get("enabled") else native["general"][key]
        target = new[key] if new.get("enabled") else native["general"][key]
        if general.get(key) == expected_old:
            general[key] = target
    leyline_base = default.setdefault("leylineBase", {})
    for key in LEYLINE_KEYS:
        expected_old = old[key] if old.get("enabled") else native["leyline"][key]
        target = new[key] if new.get("enabled") else native["leyline"][key]
        if leyline_base.get(key) == expected_old:
            leyline_base[key] = target
    return stored
