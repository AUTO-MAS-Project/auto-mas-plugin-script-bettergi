#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team
#
#   This file is part of AUTO-MAS.
#
#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of the
#   License, or (at your option) any later version.

"""自定义 ScriptGroup 的地图追踪行走配置。

原生载体是 ``User/ScriptGroup/{组名}.json → config.pathingConfig``。
适配层只写 owner 副本，读取不触碰磁盘；本模块负责行走字段白名单、校验、
ACL 友好的回显以及带修订号保护的原子合并。

AutoFight 嵌套字段仍由 :mod:`autofight` 管理；任务周期、完成跳过、优先级等
调度字段不在本模块的可写范围。原生基线为 BetterGI 0.68.0（2026-12-12 安装包）。
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Callable

from auto_mas_core.host.utils import get_logger

from . import autofight

logger = get_logger("BetterGI 地图追踪行走配置")

TRAVEL_MODES = ("精准靠近", "连续赶路")
HURRY_ON_AVATARS = (
    "",
    "自动",
    "玛薇卡",
    "瓦雷莎",
    "闲云",
    "桑多涅",
    "恰斯卡",
    "流浪者",
    "伊法",
    "希诺宁",
    "法尔伽",
    "夜兰",
)
AVATAR_SLOTS = ("", "1", "2", "3", "4")
RECOVER_TIMING_VALUES = {
    "AnyWaypoint": 0,
    "OnlyTeleport": 1,
    "Never": 2,
    "0": 0,
    "1": 1,
    "2": 2,
}

# 只包含首版已核对会由原生行走链路消费的原生键。
# autoFightEnabled / autoFightConfig 归 autofight；调度与未证实字段只透传。
WALKING_FIELD_DEFAULTS: dict[str, Any] = {
    "enabled": True,
    "autoPickEnabled": True,
    "useGadgetIntervalMs": 0,
    "recoverTiming": 0,
    "autoRunEnabled": True,
    "autoSkipEnabled": True,
    "isVisitStatueBeforeSwitchParty": False,
    "mainAvatarIndex": "",
    "guardianAvatarIndex": "",
    "guardianElementalSkillSecondInterval": "",
    "guardianElementalSkillLongPress": False,
    "travelMode": "精准靠近",
    "distance": 45,
    "approachStopDistance": 25,
    "hurryOnAvatar": "",
    "hurryOnFrameInterval": 100,
    "switchToWalkEnabled": False,
    "mwkJumpFlyEnabled": True,
    "mwkJumpFlyDistance": 75,
    "mwkJumpFlyIntervalSeconds": 1.0,
    "mwkDisableSprintEnabled": False,
    "mwkJumpFlySprintCount": 0,
}


def _as_int(lo: int | None = None, hi: int | None = None) -> Callable[[Any], int]:
    def convert(value: Any) -> int:
        if isinstance(value, bool):
            raise ValueError("布尔值不能作为整数设置")
        if isinstance(value, float) and (
            not math.isfinite(value) or not value.is_integer()
        ):
            raise ValueError("需要整数")
        text = str(value).strip() if isinstance(value, str) else value
        if isinstance(text, str) and not text:
            raise ValueError("需要整数")
        try:
            number = int(text)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("需要整数") from error
        if isinstance(value, float) and not value.is_integer():
            raise ValueError("需要整数")
        if lo is not None and number < lo:
            raise ValueError(f"不能小于 {lo}")
        if hi is not None and number > hi:
            raise ValueError(f"不能大于 {hi}")
        return number

    return convert


def _as_seconds_text(value: Any) -> str:
    if isinstance(value, bool) or isinstance(value, (dict, list, tuple)):
        raise ValueError("需要秒数文本或有限数值")
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ValueError("需要有限数值")
        number = float(value)
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return ""
        try:
            number = float(text)
        except ValueError as error:
            raise ValueError("需要秒数文本，例如 13.5") from error
    else:
        raise ValueError("需要秒数文本或有限数值")
    if not math.isfinite(number) or number <= 0:
        raise ValueError("秒数必须为大于 0 的有限数值")
    return text


def _as_optional_text(max_length: int = 1024) -> Callable[[Any], str]:
    def convert(value: Any) -> str:
        if isinstance(value, (dict, list)):
            raise ValueError("需要字符串")
        if value is None:
            return ""
        text = str(value).strip()
        if len(text) > max_length:
            raise ValueError(f"字符串不能超过 {max_length} 个字符")
        return text

    return convert


def _as_choice(choices: tuple[str, ...], label: str) -> Callable[[Any], str]:
    def convert(value: Any) -> str:
        if isinstance(value, (dict, list, tuple)) or value is None:
            raise ValueError(f"{label}无效")
        text = str(value).strip()
        if text not in choices:
            raise ValueError(f"{label}无效")
        return text

    return convert


def _as_avatar_slot(value: Any) -> str:
    if isinstance(value, bool) or isinstance(value, (dict, list)):
        raise ValueError("角色位只能是空值或队伍位置 1–4")
    text = "" if value is None else str(value).strip()
    if text not in AVATAR_SLOTS:
        raise ValueError("角色位只能是空值或队伍位置 1–4")
    return text


def _as_recover_timing(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("低血量回复时机无效")
    if isinstance(value, int) and value in (0, 1, 2):
        return value
    text = str(value or "").strip()
    # 数字字符串和原生枚举名都接受；落盘只写原生数值枚举。
    for name, code in RECOVER_TIMING_VALUES.items():
        if text == name or text.lower() == name.lower():
            return code
    raise ValueError("低血量回复时机只能是 AnyWaypoint/OnlyTeleport/Never")


def _walking_converters() -> dict[str, Callable[[Any], Any]]:
    return {
        "enabled": autofight._as_bool(),
        "autoPickEnabled": autofight._as_bool(),
        "useGadgetIntervalMs": _as_int(0),
        "recoverTiming": _as_recover_timing,
        "autoRunEnabled": autofight._as_bool(),
        "autoSkipEnabled": autofight._as_bool(),
        "isVisitStatueBeforeSwitchParty": autofight._as_bool(),
        "mainAvatarIndex": _as_avatar_slot,
        "guardianAvatarIndex": _as_avatar_slot,
        "guardianElementalSkillSecondInterval": _as_seconds_text,
        "guardianElementalSkillLongPress": autofight._as_bool(),
        "travelMode": _as_choice(TRAVEL_MODES, "赶路模式"),
        "distance": _as_int(0),
        "approachStopDistance": _as_int(0),
        "hurryOnAvatar": _as_choice(HURRY_ON_AVATARS, "赶路角色"),
        "hurryOnFrameInterval": _as_int(5, 150),
        "switchToWalkEnabled": autofight._as_bool(),
        "mwkJumpFlyEnabled": autofight._as_bool(),
        "mwkJumpFlyDistance": _as_int(0),
        "mwkJumpFlyIntervalSeconds": autofight._as_float(lo=0.01),
        "mwkDisableSprintEnabled": autofight._as_bool(),
        "mwkJumpFlySprintCount": _as_int(0),
    }


def _read_raw_pathing(group: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """宽容读取 group.config.pathingConfig；返回 (对象, 结构错误)。"""

    invalid: dict[str, str] = {}
    config = group.get("config")
    if config is None:
        return {}, invalid
    if not isinstance(config, dict):
        return {}, {"config": "配置组 config 不是对象"}
    pathing = config.get("pathingConfig")
    if pathing is None:
        return {}, invalid
    if not isinstance(pathing, dict):
        return {}, {"pathingConfig": "配置组 pathingConfig 不是对象"}
    return pathing, invalid


def normalize_walking_values(raw: Any) -> tuple[dict[str, Any], dict[str, str]]:
    """把原生 pathingConfig 规整成只读视图值，附带无效字段而不落盘。"""

    raw = raw if isinstance(raw, dict) else {}
    out = copy.deepcopy(WALKING_FIELD_DEFAULTS)
    invalid: dict[str, str] = {}
    converters = _walking_converters()
    for key, converter in converters.items():
        if key == "recoverTiming" or key not in raw:
            continue
        try:
            out[key] = converter(raw[key])
        except (TypeError, ValueError) as error:
            invalid[key] = str(error)
            out[key] = raw[key]

    recover = raw.get("recoverTiming")
    if recover is not None:
        try:
            out["recoverTiming"] = _as_recover_timing(recover)
        except (TypeError, ValueError) as error:
            invalid["recoverTiming"] = str(error)
            out["recoverTiming"] = recover
    elif "onlyInTeleportRecover" in raw:
        try:
            legacy = autofight._as_bool()(raw["onlyInTeleportRecover"])
            out["recoverTiming"] = 1 if legacy else 0
        except (TypeError, ValueError) as error:
            invalid["recoverTiming"] = f"旧字段 onlyInTeleportRecover 无效: {error}"
    return out, invalid


def _revision(group: dict[str, Any]) -> str:
    encoded = json.dumps(
        group, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def group_capabilities(group: dict[str, Any]) -> dict[str, bool]:
    projects = group.get("projects") if isinstance(group.get("projects"), list) else []
    kinds = {
        str(project.get("type") or "")
        for project in projects
        if isinstance(project, dict)
    }
    return {
        "hasPathing": "Pathing" in kinds,
        "hasJavascript": "Javascript" in kinds,
        "hasKeyMouse": "KeyMouse" in kinds,
        "hasShell": "Shell" in kinds,
    }


def build_walking_view(group: dict[str, Any], *, source: str) -> dict[str, Any]:
    """构造只读回显；不修改对象、不写盘。"""

    pathing, invalid = _read_raw_pathing(group)
    values, field_errors = normalize_walking_values(pathing)
    invalid.update(field_errors)
    team = autofight.group_team_selection(group)
    values["teamMode"] = team["mode"]
    values["teamName"] = team["teamName"]
    auto_fight_enabled = True
    if "autoFightEnabled" in pathing:
        try:
            auto_fight_enabled = autofight._as_bool()(pathing["autoFightEnabled"])
        except (TypeError, ValueError) as error:
            invalid["autoFightEnabled"] = str(error)
    return {
        "source": source,
        "editable": True,
        "revision": _revision(group),
        "autoFightEnabled": auto_fight_enabled,
        "capabilities": group_capabilities(group),
        "values": values,
        "invalidFields": invalid,
    }


def _load_group_readonly(
    root: Path,
    script_id: str,
    user_id: str,
    name: str,
    *,
    owner: str | None = None,
    source_name: str | None = None,
) -> tuple[dict[str, Any], str]:
    """按 owner → 原生 → 合成模板解析，不产生任何写入。"""

    from . import one_dragon

    owner = owner or user_id
    cleaned = str(name or "").strip()
    if not cleaned:
        raise ValueError("配置组名称不能为空")
    if one_dragon.is_switch_group(cleaned):
        raise ValueError("切号配置组由 MAS 临时管理")

    copy_value = one_dragon._read_per_user_copy(script_id, owner, cleaned)
    if isinstance(copy_value, dict) and copy_value:
        return copy_value, "owner"

    base = (
        str(source_name or "").strip()
        or one_dragon._instance_base_name(cleaned)
        or cleaned
    )
    if base != cleaned:
        inherited = one_dragon._read_per_user_copy(script_id, owner, base)
        if isinstance(inherited, dict) and inherited:
            return inherited, "owner"

    native = one_dragon.read_script_group(root, base)
    if isinstance(native, dict) and native:
        return native, "native"

    rec = one_dragon._keymouse_file_for(root, base)
    if rec:
        return one_dragon._make_keymouse_script_group(base, rec), "synthetic"
    js = one_dragon._js_script_file_for(root, base)
    if js:
        return one_dragon._make_js_script_group(js), "synthetic"
    pt = one_dragon._pathing_file_for(root, base)
    if pt:
        return one_dragon._make_pathing_group(pt), "synthetic"
    return {}, "missing"


def read_group_walking(
    root: Path,
    script_id: str,
    user_id: str,
    name: str,
    *,
    owner: str | None = None,
    source_name: str | None = None,
) -> dict[str, Any]:
    """读取某组实例的行走配置视图；未知组或无源资产时抛 ValueError。"""

    group, source = _load_group_readonly(
        root, script_id, user_id, name, owner=owner, source_name=source_name
    )
    if not group:
        raise ValueError(f"配置组 {name} 不存在")
    return build_walking_view(group, source=source)


def _effective_distance(pathing: dict[str, Any]) -> int:
    try:
        return _as_int(0)(pathing.get("distance", 45))
    except (TypeError, ValueError):
        return 45


def _validate_team_request(
    settings: dict[str, Any], current: dict[str, str]
) -> tuple[str | None, str | None]:
    """校验 teamMode/teamName 请求；返回 (模式, 规范化队名)。"""

    requested = "teamMode" in settings or "teamName" in settings
    if not requested:
        return None, None
    raw_mode = settings.get("teamMode")
    if raw_mode is None:
        mode = current["mode"] if "teamName" not in settings else "fixed"
        if current["mode"] != "fixed":
            mode = "fixed"
    else:
        if not isinstance(raw_mode, str):
            raise ValueError("teamMode 必须为字符串")
        mode = raw_mode.strip().lower()
    if mode not in autofight.GROUP_TEAM_MODES:
        raise ValueError("teamMode 必须为 native / inherit / fixed / keep")
    if mode == "fixed":
        if "teamName" in settings:
            raw_name = settings.get("teamName")
        else:
            raw_name = current["teamName"]
        if not isinstance(raw_name, str):
            raise ValueError("teamName 必须为字符串")
        name = autofight._clean_team_name(raw_name)
        if not name:
            raise ValueError("指定队伍时 teamName 不能为空")
        if len(name) > 256:
            raise ValueError("teamName 不能超过 256 个字符")
        return mode, name
    return mode, None


def write_group_walking(
    root: Path,
    script_id: str,
    user_id: str,
    name: str,
    settings: dict[str, Any],
    *,
    owner: str | None = None,
    source_name: str | None = None,
    expected_revision: str | None = None,
) -> dict[str, Any]:
    """把行走设置合并写回 owner 副本，返回最新完整视图。

    - 所有字段先校验，再写入；失败不创建/修改任何 owner 文件。
    - 只更新本次提交的字段与必要兼容镜像，其他原生/未知字段原样保留。
    - ``expected_revision`` 不匹配时拒绝保存，避免多页编辑静默覆盖。
    """

    from . import one_dragon

    if not isinstance(settings, dict):
        raise ValueError("settings 必须为对象")
    owner = owner or user_id
    if one_dragon.is_switch_group(name):
        raise ValueError("切号配置组由 MAS 临时管理")
    converters = _walking_converters()
    updates: dict[str, Any] = {}
    for key, converter in converters.items():
        if key not in settings:
            continue
        try:
            updates[key] = converter(settings[key])
        except (TypeError, ValueError) as error:
            raise ValueError(f"{key}: {error}") from error

    with one_dragon.script_group_write_lock(script_id, owner, name):
        group, _source = _load_group_readonly(
            root, script_id, user_id, name, owner=owner, source_name=source_name
        )
        if not group:
            raise ValueError(f"配置组 {name} 不存在")
        if expected_revision is not None and str(expected_revision) != _revision(group):
            raise ValueError("配置组已被其他页面修改，请重新加载后再保存")
        current_team = autofight.group_team_selection(group)
        team_mode, team_name = _validate_team_request(settings, current_team)

        result = copy.deepcopy(group)
        config = result.setdefault("config", {})
        if not isinstance(config, dict):
            raise ValueError("配置组 config 不是对象")
        pathing = config.setdefault("pathingConfig", {})
        if not isinstance(pathing, dict):
            raise ValueError("配置组 pathingConfig 不是对象")

        if "distance" in updates:
            distance = updates["distance"]
            pathing["distance"] = distance
            if "approachStopDistance" not in updates:
                try:
                    existing_stop = _as_int(0)(pathing.get("approachStopDistance", 25))
                except (TypeError, ValueError):
                    existing_stop = None
                if existing_stop is not None and existing_stop > distance:
                    pathing["approachStopDistance"] = distance
            if "mwkJumpFlyDistance" not in updates:
                try:
                    existing_jump = _as_int(0)(pathing.get("mwkJumpFlyDistance", 75))
                except (TypeError, ValueError):
                    existing_jump = None
                if existing_jump is not None and existing_jump <= distance:
                    pathing["mwkJumpFlyDistance"] = distance + 1

        effective_distance = _effective_distance(pathing)
        if "approachStopDistance" in updates:
            if updates["approachStopDistance"] > effective_distance:
                raise ValueError("approachStopDistance 不能大于 distance")
        if "mwkJumpFlyDistance" in updates:
            if updates["mwkJumpFlyDistance"] <= effective_distance:
                raise ValueError("mwkJumpFlyDistance 必须大于 distance")

        for key, value in updates.items():
            if key in ("distance", "approachStopDistance", "mwkJumpFlyDistance"):
                continue
            if key == "recoverTiming":
                pathing["recoverTiming"] = value
                pathing["onlyInTeleportRecover"] = value == 1
            else:
                pathing[key] = value
        # 三个关系字段只有显式提交才覆盖；上面已对 distance 联动做过原生同口径修正。
        for key in ("approachStopDistance", "mwkJumpFlyDistance"):
            if key in updates:
                pathing[key] = updates[key]

        explicitly_disabled = "enabled" in updates and updates["enabled"] is False
        if team_mode is not None:
            if team_mode == "fixed":
                pathing["partyName"] = team_name
                result[autofight.GROUP_TEAM_SELECTION_KEY] = {"mode": "fixed"}
            elif team_mode == "native":
                pathing["partyName"] = ""
                result.pop(autofight.GROUP_TEAM_SELECTION_KEY, None)
            else:
                pathing["partyName"] = ""
                result[autofight.GROUP_TEAM_SELECTION_KEY] = {"mode": team_mode}
            # 与原生 UI 同口径：选择组级队伍是显式启用组级配置的动作。
            # 同一次请求明确提交 enabled=false 时以关闭为准，队伍选择保留但休眠。
            if team_mode != "native" and not explicitly_disabled:
                pathing["enabled"] = True

        written_path = one_dragon.write_user_script_group(
            root, script_id, user_id, name, result, owner=owner
        )
        if written_path is None:
            raise ValueError("配置组写入失败")
        stored = one_dragon._read_per_user_copy(script_id, owner, name)
        if not isinstance(stored, dict) or not stored:
            raise RuntimeError("配置组保存后无法回读")
        return build_walking_view(stored, source="owner")
