#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2024-2025 DLmaster361
#   Copyright © 2025 MoeSnowyFox
#   Copyright © 2025-2026 AUTO-MAS Team
#   This file is part of AUTO-MAS.
#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of
#   the License, or (at your option) any later version.
#   AUTO-MAS is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See
#   the GNU Affero General Public License for more details.
#   You should have received a copy of the GNU Affero General Public License
#   along with AUTO-MAS. If not, see <https://www.gnu.org/licenses/>.
#   Contact: DLmaster_361@163.com
"""BetterGI 编辑业务入口：来源选择、Plan 同步与原生副本读写。"""

import json
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any, Sequence

from auto_mas_core.host.config import ConfigEntry
from auto_mas_core.host.core import Config

from bettergi_adapter.config import BetterGIConfig as RuntimeBetterGIConfig
from bettergi_adapter.config import BetterGIUserConfig


def _bettergi_script_config(script_id: str) -> RuntimeBetterGIConfig:
    """Resolve a BetterGI script and reject cross-type IDs before domain access."""

    script_config = Config.ScriptConfig[uuid.UUID(script_id)]
    if not isinstance(script_config, RuntimeBetterGIConfig):
        raise TypeError("托管配置类型错误, 不是 BetterGI 类型")
    return script_config


def _bettergi_user_id(script_config: RuntimeBetterGIConfig, user_id: str) -> None:
    """Validate that a BetterGI user exists before domain access."""

    try:
        script_config.users[uuid.UUID(user_id)]
    except KeyError:
        raise ValueError("账号不存在或无权访问该配置")


def _bettergi_root(script_config: RuntimeBetterGIConfig) -> Path:
    """目录选项查询需要已配置的安装目录。"""
    root = script_config.info.root_path
    if root is None:
        raise ValueError("请先设置 BetterGI 脚本安装目录")
    return root


def _bettergi_user_config(
    script_config: RuntimeBetterGIConfig, user_id: str
) -> BetterGIUserConfig:
    """Resolve a BetterGI user config and reject unknown IDs before domain access."""

    user_config = script_config.users[uuid.UUID(user_id)]
    return user_config


def _task_entry(
    script_config: RuntimeBetterGIConfig, user_id: str
) -> tuple[ConfigEntry, str]:
    """返回任务字段所在的入口与组名：shared → ``(托管, "shared")``，否则 ``(账号, "one_dragon")``。

    共享配置下任务字段写在托管级 ``Shared`` 段（所有 shared 账号共用），
    账号私有字段（``BossClaimCounts`` / ``Switch.*``）仍在该账号上。
    """

    from bettergi_adapter.tools import config_source

    user = _bettergi_user_config(script_config, user_id)
    if config_source.is_shared(user):
        return script_config, "shared"
    return user, "one_dragon"


def _task_group(script_config: RuntimeBetterGIConfig, user_id: str):
    """任务字段配置组（``Shared`` 或 ``OneDragon``，两侧共享同名任务字段）。"""

    from bettergi_adapter.tools import config_source

    return config_source.task_fields(
        script_config, _bettergi_user_config(script_config, user_id)
    )


def _config_owner(script_config: RuntimeBetterGIConfig, user_id: str) -> str:
    """配置存储 owner（shared=``Default``、independent=账号 UUID）。"""

    from bettergi_adapter.tools import config_source

    return config_source.config_owner(
        script_config, _bettergi_user_config(script_config, user_id)
    )


async def _commit_task_fields(
    script_config: RuntimeBetterGIConfig, user_id: str, **fields
) -> None:
    """把任务字段写回来源对应的入口（shared → 托管 ``Shared``，否则账号 ``OneDragon``）。"""

    entry, group = _task_entry(script_config, user_id)
    await entry.update(
        type(entry).model_validate({group: fields}), check_visibility=False
    )


def _read_combat_from_plan(
    script_config: RuntimeBetterGIConfig,
    user_id: str,
    group: str,
    source: str,
    data: dict,
) -> dict:
    """把战斗组 Plan 里的设置反查回右栏键，合并进读取结果（回显）。"""
    from bettergi_adapter.tools import domain_rewards, one_dragon, one_dragon_plan

    target_group = _combat_target_group(source, group)
    mapping = one_dragon_plan.RIGHTBAR_TO_PLAN.get(
        one_dragon_plan.resolve_base_name(target_group)
    )
    if not mapping:
        return data
    plan_json = _task_group(script_config, user_id).plan or ""
    plan_fields = dict(
        one_dragon_plan.extract_rightbar_from_plan(plan_json, target_group) or {}
    )
    # 还原 weekly 嵌套结构为平铺右栏键（供前端周表回显）
    steps = one_dragon_plan.parse_one_dragon_plan(plan_json) if plan_json else []
    target = next((s for s in steps if s.get("name") == target_group), None)
    if target:
        plan_fields.update(
            one_dragon_plan.flatten_weekly_struct(
                target_group, target.get("settings") or {}
            )
        )
    # 自动秘境：Plan 里的奖励名是规范值，数字按当前 BGI 映射重新推导；旧 Plan
    # 只有数字且无法确定来源时返回待确认。原生副本只负责补名称（它的数字本来就是
    # BetterGI 序号），Plan 上的规范结果最后覆盖它。
    if one_dragon_plan.resolve_base_name(target_group) == "自动秘境":
        raw_rewards = one_dragon.load_raw_domain_rewards(_bettergi_root(script_config))
        data = domain_rewards.complete_native_domain_reward_names(data, raw_rewards)
        plan_fields = domain_rewards.normalize_flat_domain_rewards(
            plan_fields, raw_rewards, legacy_numeric=True
        )
    data.update(plan_fields)
    # 「开启每日地脉花」未配置（Plan 无该键，如新账号）时默认开启：与种子模板的
    # 「每日耗尽模式」标准状态一致；用户选过每周模式则 Plan 已有显式 false，不受影响。
    if target_group == "自动地脉花":
        data.setdefault("leyLineDailyEnabled", True)
    return data


def _route_combat_to_plan(
    script_config: RuntimeBetterGIConfig,
    user_id: str,
    group: str,
    settings: dict,
    source: str,
) -> tuple[dict, str | None]:
    """战斗4项右栏设置：可映射字段翻译后写入 OneDragon.plan（执行层参数源）。

    原生侧**保留全量字段**（双写）：执行层只接管「Plan 中有该组步骤且队列中启用」
    的战斗组，其余战斗组仍走原生一条龙 / 全局 config.json，必须能读到最新值；
    已被接管的组会从一条龙副本剔除，多写的原生值不会被消费。

    返回 ``(原生字段, 新 Plan JSON 或 None)``。非战斗组 / 无可映射键时返回
    ``(settings, None)``，调用方按原逻辑写原生存储即可。
    """
    from bettergi_adapter.tools import one_dragon_plan

    target_group = _combat_target_group(source, group)
    mapping = one_dragon_plan.RIGHTBAR_TO_PLAN.get(
        one_dragon_plan.resolve_base_name(target_group)
    )
    if not mapping or not settings:
        return settings, None
    plan_settings = {k: v for k, v in settings.items() if k in mapping}
    extra = one_dragon_plan.extract_weekly_struct(target_group, settings)
    if not plan_settings and not extra:
        return settings, None
    plan_json = _task_group(script_config, user_id).plan or ""
    new_plan = one_dragon_plan.merge_rightbar_into_plan(
        plan_json, target_group, plan_settings, extra=extra or None
    )
    return settings, new_plan


async def _commit_combat_settings(
    script_config: RuntimeBetterGIConfig,
    user_id: str,
    *,
    group: str,
    settings: dict,
    source: str,
) -> dict:
    """三类设置共用 Plan 映射与提交，完成后再由所属入口写原生副本。"""
    from bettergi_adapter.tools import domain_rewards, one_dragon, one_dragon_plan

    if one_dragon_plan.resolve_base_name(group) == "自动秘境":
        raw_rewards = one_dragon.load_raw_domain_rewards(_bettergi_root(script_config))
        if raw_rewards:
            # 名称是规范输入：由它重新推导数字，旧数字不能覆盖名称。原生副本随后只
            # 保留白名单里的数字，Plan 另存名称供下次按最新 BGI 顺序换算。
            settings = domain_rewards.normalize_flat_domain_rewards(
                settings, raw_rewards, legacy_numeric=False
            )
    native_settings, new_plan = _route_combat_to_plan(
        script_config,
        user_id,
        group=group,
        settings=settings,
        source=source,
    )
    if new_plan is not None:
        await _commit_task_fields(script_config, user_id, plan=new_plan)
    return native_settings


def _combat_target_group(source: str, group: str) -> str:
    """确定右栏设置归属的战斗组（支持同一战斗组的多个独立实例）。

    优先采用前端传入的**实例组名**（形如 ``自动幽境危战-3``、``自动秘境-3``）：
    同一战斗组可配多个实例，各自独立保存/回显设置。未传组名（或组名不是内置
    战斗组）时按 source 固定映射（globalStygian→自动幽境危战、globalDomain→
    自动秘境），兼容不带 groupName 的调用方与旧数据。
    """
    from bettergi_adapter.tools import one_dragon_plan

    if group and one_dragon_plan.resolve_base_name(group):
        return group
    return {"globalStygian": "自动幽境危战", "globalDomain": "自动秘境"}.get(
        source, group
    )


def list_strategies(script_id: str) -> list[str]:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    names = one_dragon.list_auto_boss_strategies(root)
    return names


def list_custom_groups(
    script_id: str, *, user_id: str, config_name: str, use_mas_config: bool
) -> list[dict]:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    if use_mas_config:
        if not user_id:
            raise ValueError("独立配置下必须提供 userId")
        _bettergi_user_id(script_config, user_id)
        items = one_dragon.list_user_custom_groups(
            root,
            script_id,
            user_id,
            one_dragon.launch_slot_name(),
            owner=_config_owner(script_config, user_id),
        )
    else:
        items = one_dragon.list_custom_groups(
            root, one_dragon.resolve_config_name(config_name)
        )
    return items


def list_one_dragon_configs(script_id: str) -> list[str]:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    names = one_dragon.list_one_dragon_configs(root)
    return names


def list_js_scripts(script_id: str) -> list[tuple[str, str]]:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    items = one_dragon.list_js_scripts(root)
    return items


def list_key_mouse_scripts(script_id: str) -> list[str]:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    names = one_dragon.list_key_mouse_scripts(root)
    return names


def list_script_groups(script_id: str, user_id: str = "") -> list[str]:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    names = one_dragon.list_script_groups(root)
    if user_id:
        _bettergi_user_id(script_config, user_id)
        copy_names = one_dragon.list_user_script_group_names(
            script_id, user_id, owner=_config_owner(script_config, user_id)
        )
        merged: list[str] = []
        for name in (*copy_names, *names):
            if name and name not in merged:
                merged.append(name)
        names = merged
    return names


# 编辑页显示这四个 BetterGI 配置组字段；未公开的上游扩展字段在写回时保留。
_GROUP_EDITOR_FIELDS = ("name", "index", "config", "projects")


def read_script_group(script_id: str, user_id: str, *, name: str) -> dict | None:
    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    data = one_dragon.read_user_script_group(
        root, script_id, user_id, name, owner=_config_owner(script_config, user_id)
    )
    if not data or one_dragon.is_switch_group(data.get("name", "")):
        return None
    return {key: data[key] for key in _GROUP_EDITOR_FIELDS if key in data}


def read_script_settings_ui(script_id: str, folder: str) -> list[dict[str, Any]]:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    ui = one_dragon.list_script_settings_ui(root, folder)
    return ui


def read_script_readme(script_id: str, folder: str) -> str:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    text = one_dragon.read_script_readme(root, folder)
    return text


def resolve_script_dirs(script_id: str) -> dict[str, str]:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    dirs = one_dragon.resolve_script_dirs(root)
    return dirs


# 「打开目录 / 启动 BetterGI」允许的目标：必须是 resolve_script_dirs 的固定键。
# 调用方只能选键、选不了路径——目标一律由该托管的 RootPath 现算，
# 因此这个入口不构成「打开任意路径 / 执行任意程序」的能力。
OPEN_TARGET_KEYS: tuple[str, ...] = (
    "repo",
    "jsScript",
    "autoPathing",
    "oneDragon",
    "scriptGroup",
    "keyMouseScript",
    "autoFight",
    "exe",
)


def _open_with_system(target: Path) -> None:
    """用系统默认方式打开目录（资源管理器）或启动可执行文件。

    插件跑在宿主进程内，沿用宿主的登录会话与权限：宿主以交互式桌面会话运行时
    资源管理器/程序正常显现；以服务或会话 0 运行时调用不报错但用户看不到窗口。
    """

    if sys.platform != "win32":
        raise RuntimeError("打开本地目录仅支持 Windows")
    os.startfile(str(target))  # noqa: S606 - 目标是固定键解析出的目录/本体 exe


def open_script_path(script_id: str, key: str) -> str:
    """打开 BetterGI 的某个常用目录，或启动 BetterGI 主程序。

    Args:
        script_id: BetterGI 托管 ID。
        key: :data:`OPEN_TARGET_KEYS` 中的固定键；``exe`` 表示启动 BetterGI 本体
            （其 GUI 内含调度器/一条龙入口）。

    Returns:
        实际打开的绝对路径。

    Raises:
        ValueError: 键不支持、目录不存在或主程序缺失。
        RuntimeError: 非 Windows 平台。
    """

    if key not in OPEN_TARGET_KEYS:
        raise ValueError(f"不支持的目标: {key}")
    dirs = resolve_script_dirs(script_id)
    target = Path(dirs[key])
    if key == "exe":
        if not target.is_file():
            raise ValueError(f"BetterGI 主程序不存在: {target}")
    elif not target.is_dir():
        raise ValueError(f"目录不存在: {target}")
    _open_with_system(target)
    return str(target)


def read_auto_pathing_tree(script_id: str) -> tuple[str, list[dict]]:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    root_dir, tree = one_dragon.build_auto_pathing_tree(root)
    return (root_dir, tree)


def read_one_dragon_settings(
    script_id: str, user_id: str, *, config_name: str, group_name: str
) -> dict:
    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    data = one_dragon.read_user_one_dragon_settings(
        root,
        script_id,
        user_id,
        config_name,
        owner=_config_owner(script_config, user_id),
    )
    # 战斗4项：用 Plan 中的执行层参数回显右栏（Plan 优先于原生副本）。
    # 第三参必须传 group_name（内置组名），传 config_name 会导致 Plan 回显失效。
    data = _read_combat_from_plan(script_config, user_id, group_name, "dragon", data)
    return data


async def save_one_dragon_settings(
    script_id: str, user_id: str, *, config_name: str, group_name: str, settings: dict
) -> None:
    """先预检本次设置，再提交 Plan、写一条龙副本；外部文件不参与配置事务。"""

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    owner = _config_owner(script_config, user_id)
    # 任何持久化前先做形状/值校验：非法的新尘歌壶购买配置不能出现
    # 「Plan 已写入、副本才报 400」的半提交。未改动的旧格式通过并原样保留。
    prepared = one_dragon.prepare_user_one_dragon_settings(
        root, script_id, user_id, config_name, settings, owner=owner
    )
    # 活动专用实例的 60 体力是硬约束：即便调用方仍提交已隐藏的次数/树脂键，
    # 也先锁回固定值再路由到 Plan，避免右侧保存把硬约束改掉。
    from bettergi_adapter.tools import flows as flow_model

    for activity_kind, activity_instance in flow_model.ACTIVITY_STEP_NAMES.items():
        fixed = flow_model.ACTIVITY_FIXED_NATIVE_SETTINGS.get(activity_kind)
        if fixed and group_name == activity_instance:
            prepared.update(fixed)
            break
    # 战斗4项：可映射字段同步到 Plan，全量设置仍写入原生副本。
    # 注意第三参是「右栏当前编辑的内置组名」（前端 group_name），绝不能传 config_name——
    # RIGHTBAR_TO_PLAN 按组名（自动秘境/自动地脉花…）查映射，传配置名会导致
    # Plan 路由静默失效，周表/每日行等白名单外键（StrategyName/leyLineDailyEnabled/
    # team/country/LeyLineDefault* 等）全部丢弃。
    native_leftover = await _commit_combat_settings(
        script_config, user_id, group=group_name, settings=prepared, source="dragon"
    )
    if native_leftover:
        one_dragon.write_user_one_dragon_settings(
            root,
            script_id,
            user_id,
            config_name,
            native_leftover,
            owner=owner,
        )


def read_autofight_defaults(script_id: str, user_id: str) -> dict:
    """读取四个内置战斗专项共享的 AutoFight 高级默认值（owner 字段视图）。"""

    from bettergi_adapter.tools import autofight

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    # shared → script.shared；independent → user.one_dragon。
    fields = _task_group(script_config, user_id)
    raw = fields.auto_fight_defaults if hasattr(fields, "auto_fight_defaults") else "{}"
    return autofight.normalize_shared_defaults(raw, strict=False)


def prepare_advanced_strategies(script_id: str, user_id: str) -> dict[str, Any]:
    """编辑高级策略前，把旧存档迁移为完整默认基线模型（只返回，不落盘）。

    新建账号的旧空策略会在这里首次读取原生 ``autoFightConfig`` 与地脉花
    ``fightConfig``；用户点保存后前端才把 schema=2 的基线写回任务字段。
    """

    from bettergi_adapter.tools import autofight, fight_profiles

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    root = _bettergi_root(script_config)
    fields = _task_group(script_config, user_id)
    strategies = fight_profiles.prepare_for_editor(
        root,
        getattr(fields, "advanced_strategies", "[]"),
        getattr(fields, "auto_fight_defaults", "{}"),
    )
    defaults = autofight.normalize_shared_defaults(
        getattr(fields, "auto_fight_defaults", "{}"), strict=False
    )
    return {
        "strategies": strategies,
        "schema": fight_profiles.SCHEMA_VERSION,
        "source": "native",
        "defaults": defaults,
    }


async def save_autofight_defaults(script_id: str, user_id: str, settings: dict) -> dict:
    """校验并保存共享 AutoFight 高级默认值；不直接写 BGI 原生配置。"""

    from bettergi_adapter.tools import autofight, fight_profiles

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    normalized = autofight.normalize_shared_defaults(settings, strict=True)
    fields = _task_group(script_config, user_id)
    raw_strategies = getattr(fields, "advanced_strategies", "[]")
    extra: dict[str, Any] = {}
    if fight_profiles.is_v2(raw_strategies):
        # schema=2 的共享默认是默认高级策略快照的一部分，不再是运行时独立
        # 全局层。保存共享默认时，只同步“仍等于旧共享值”的字段；用户手改过
        # 的默认策略值不覆盖。清晰保留的是显式修改，其余跟随共享开关。
        root = _bettergi_root(script_config)
        old = autofight.normalize_shared_defaults(
            getattr(fields, "auto_fight_defaults", "{}"), strict=False
        )
        stored = fight_profiles.sync_shared_defaults(
            root, raw_strategies, old, normalized
        )
        if stored is not None:
            extra["advanced_strategies"] = fight_profiles.serialize_for_storage(stored)
    await _commit_task_fields(
        script_config,
        user_id,
        auto_fight_defaults=autofight.dump_shared_defaults(normalized),
        **extra,
    )
    return normalized


def read_script_group_autofight(
    script_id: str, user_id: str, *, name: str, source_name: str | None = None
) -> dict:
    """读取自定义 ScriptGroup 的组级 AutoFight 高级字段。"""

    from bettergi_adapter.tools import autofight

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    root = _bettergi_root(script_config)
    owner = _config_owner(script_config, user_id)
    data = autofight.read_group_autofight(
        root,
        script_id,
        user_id,
        name,
        owner=owner,
        source_name=source_name or None,
    )
    return {**data, "owner": owner}


def save_script_group_autofight(
    script_id: str,
    user_id: str,
    *,
    name: str,
    settings: dict,
    source_name: str | None = None,
    expected_owner: str | None = None,
) -> dict:
    """把组级 AutoFight 高级字段写回 owner 配置组副本并返回规整结果。"""

    from bettergi_adapter.tools import autofight, one_dragon

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    if one_dragon.is_switch_group(name):
        raise ValueError("切号配置组由 MAS 临时管理")
    root = _bettergi_root(script_config)
    owner = _config_owner(script_config, user_id)
    if expected_owner is not None and str(expected_owner) != owner:
        raise ValueError("配置来源已切换，请重新加载后再保存")
    data = autofight.write_group_autofight(
        root,
        script_id,
        user_id,
        name,
        settings,
        owner=owner,
        source_name=source_name or None,
    )
    return {**data, "owner": owner}


def read_script_group_walking(
    script_id: str, user_id: str, *, name: str, source_name: str | None = None
) -> dict:
    """读取自定义 ScriptGroup 的原生地图追踪行走视图（不落盘）。"""

    from bettergi_adapter.tools import group_walking, one_dragon

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    if one_dragon.is_switch_group(name):
        raise ValueError("切号配置组由 MAS 临时管理")
    root = _bettergi_root(script_config)
    owner = _config_owner(script_config, user_id)
    data = group_walking.read_group_walking(
        root,
        script_id,
        user_id,
        name,
        owner=owner,
        source_name=source_name or None,
    )
    return {**data, "owner": owner}


def save_script_group_walking(
    script_id: str,
    user_id: str,
    *,
    name: str,
    settings: dict,
    source_name: str | None = None,
    expected_revision: str | None = None,
    expected_owner: str | None = None,
) -> dict:
    """将行走设置严格校验后合并写回 owner 配置组副本。"""

    from bettergi_adapter.tools import group_walking, one_dragon

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    if one_dragon.is_switch_group(name):
        raise ValueError("切号配置组由 MAS 临时管理")
    root = _bettergi_root(script_config)
    owner = _config_owner(script_config, user_id)
    if expected_owner is not None and str(expected_owner) != owner:
        raise ValueError("配置来源已切换，请重新加载后再保存")
    data = group_walking.write_group_walking(
        root,
        script_id,
        user_id,
        name,
        settings,
        owner=owner,
        source_name=source_name or None,
        expected_revision=expected_revision,
    )
    return {**data, "owner": owner}


def read_boss_claim_count(
    script_id: str, user_id: str, *, group_name: str
) -> dict[str, int]:
    """读取某首领实例的「已累计成功领奖次数」与「累计上限」。

    计数由 MAS 维护（``OneDragon.boss_claim_counts``，键为 Plan 步骤 uid）；
    上限按实例从 Plan settings 回显，找不到步骤时返回 0/0。
    """

    from bettergi_adapter.tools import boss_claim, one_dragon_plan

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    user_config = _bettergi_user_config(script_config, user_id)
    plan = _task_group(script_config, user_id).plan or ""
    uid = one_dragon_plan.resolve_step_uid(plan, group_name)
    counts = boss_claim.decode_claim_counts(user_config.one_dragon.boss_claim_counts)
    limit = 0
    if uid:
        raw = one_dragon_plan.extract_rightbar_from_plan(plan, group_name).get(
            "AutoBossTotalRunCountLimit"
        )
        try:
            limit = int(raw or 0)
        except (TypeError, ValueError):
            limit = 0
    return {"count": counts.get(uid, 0) if uid else 0, "limit": max(0, limit)}


async def reset_boss_claim_count(
    script_id: str, user_id: str, *, group_name: str
) -> int:
    """清空某首领实例的累计成功领奖次数，返回清空前的值（幂等）。"""

    from bettergi_adapter.tools import boss_claim, one_dragon_plan

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    user_config = _bettergi_user_config(script_config, user_id)
    plan = _task_group(script_config, user_id).plan or ""
    uid = one_dragon_plan.resolve_step_uid(plan, group_name)
    if not uid:
        return 0
    counts = boss_claim.decode_claim_counts(user_config.one_dragon.boss_claim_counts)
    previous = counts.pop(uid, 0)
    user_config.one_dragon.boss_claim_counts = boss_claim.encode_claim_counts(counts)
    await user_config.commit()
    return previous


async def set_plan_steps_enabled(
    script_id: str, user_id: str, steps: Sequence[tuple[str, bool]]
) -> int:
    """批量设置步骤启用状态：整批合并成一次 Plan 写入。

    批量启停必须**单次提交**：逐条写会在中途失败时留下「界面已回滚、磁盘上一半已生效」
    的状态。这里先把所有步骤改完，再一次性 ``user_config.update``，要么全生效要么全不生效。

    返回本次真正写入的步骤数（同名步骤以最后一次为准）。
    """

    if not steps:
        return 0

    from bettergi_adapter.tools import one_dragon_plan

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    plan = one_dragon_plan.parse_one_dragon_plan(
        _task_group(script_config, user_id).plan or ""
    )
    index = {str(step.get("name") or ""): step for step in plan}
    desired: dict[str, bool] = {}
    for name, enabled in steps:
        desired[str(name)] = bool(enabled)
    for name, enabled in desired.items():
        target = index.get(name)
        if target is None:
            step = {
                "uid": uuid.uuid4().hex[:12],
                "kind": "builtin",
                "name": name,
                "enabled": enabled,
                "settings": {},
            }
            plan.append(step)
            index[name] = step
        else:
            target["enabled"] = enabled
    await _commit_task_fields(
        script_config, user_id, plan=one_dragon_plan.plan_to_json(plan)
    )
    return len(desired)


async def set_plan_step_enabled(
    script_id: str, user_id: str, *, name: str, enabled: bool
) -> None:
    """单步入口：复用批量写入，保证两条路径的行为完全一致。"""

    await set_plan_steps_enabled(script_id, user_id, [(name, enabled)])


def read_global_domain_settings(
    script_id: str, user_id: str, *, group_name: str
) -> dict:
    script_config = _bettergi_script_config(script_id)
    if user_id:
        _bettergi_user_id(script_config, user_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    data = (
        one_dragon.read_user_global_domain_settings(
            root, script_id, user_id, owner=_config_owner(script_config, user_id)
        )
        if user_id
        else one_dragon.read_global_domain_settings(root)
    )
    # 战斗4项（自动秘境）的可映射字段（领奖树脂/分解圣遗物/奖励识别等）在 Plan 中回显
    if user_id:
        data = _read_combat_from_plan(
            script_config, user_id, group_name, "globalDomain", data
        )
    return data


async def save_global_domain_settings(
    script_id: str, user_id: str | None, *, group_name: str, settings: dict
) -> None:
    """保存秘境设置，保留账号副本与原生来源的分流顺序。"""

    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    # 前端下拉可能把 int 枚举发成字符串；在任何持久化前按原生 setter 语义规整，
    # 保证 OneDragon.plan 与 owner 副本拿到同一份规范值（Plan 不能存字符串枚举）。
    settings = one_dragon.normalize_global_domain_settings(settings)
    if user_id:
        _bettergi_user_id(script_config, user_id)
        # 战斗4项（自动秘境）可映射字段同步到 Plan，全量设置仍写入副本
        native_leftover = await _commit_combat_settings(
            script_config,
            user_id,
            group=group_name,
            settings=settings,
            source="globalDomain",
        )
        if native_leftover:
            one_dragon.write_user_global_domain_settings(
                script_id,
                user_id,
                native_leftover,
                owner=_config_owner(script_config, user_id),
            )
    else:
        one_dragon.write_global_domain_settings(root, settings)


def read_global_stygian_settings(
    script_id: str, user_id: str, *, group_name: str
) -> dict:
    script_config = _bettergi_script_config(script_id)
    if user_id:
        _bettergi_user_id(script_config, user_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    data = (
        one_dragon.read_user_global_stygian_settings(
            root, script_id, user_id, owner=_config_owner(script_config, user_id)
        )
        if user_id
        else one_dragon.read_global_stygian_settings(root)
    )
    # 战斗4项（自动幽境危战）全部字段在 Plan 中回显
    if user_id:
        data = _read_combat_from_plan(
            script_config, user_id, group_name, "globalStygian", data
        )
    return data


async def save_global_stygian_settings(
    script_id: str, user_id: str | None, *, group_name: str, settings: dict
) -> None:
    """保存幽境设置，保留账号副本与原生来源的分流顺序。"""

    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    if user_id:
        _bettergi_user_id(script_config, user_id)
        # 战斗4项（自动幽境危战）设置同步到 Plan，全量设置仍写入副本
        native_leftover = await _commit_combat_settings(
            script_config,
            user_id,
            group=group_name,
            settings=settings,
            source="globalStygian",
        )
        if native_leftover:
            one_dragon.write_user_global_stygian_settings(
                script_id,
                user_id,
                native_leftover,
                owner=_config_owner(script_config, user_id),
            )
    else:
        one_dragon.write_global_stygian_settings(root, settings)


def read_domain_catalog(script_id: str) -> tuple[str, list[dict[str, Any]]]:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    source, items = one_dragon.scan_domain_catalog(root)
    return (source, items)


def read_auto_boss_catalog(script_id: str) -> tuple[str, list[dict[str, str]]]:
    """优先读取 BetterGI 原生首领路线清单，旧版回退路径资产，均不可用时回落内置清单。

    原生数据只是增强项；旧行为允许先选首领、之后才配置目录，所以这里不能走
    ``_bettergi_root`` 的「必须先设置目录」校验。
    """

    script_config = _bettergi_script_config(script_id)
    root = script_config.info.root_path
    from bettergi_adapter.tools import one_dragon

    return one_dragon.scan_auto_boss_catalog(root)


def _next_blank_group_name(desired: str, used: set[str]) -> str:
    """为空配置组选择未占用名称：原名可用则用它，否则递增末尾数字（无数字从 1 起）。"""

    if desired not in used:
        return desired
    matched = re.match(r"^(.*?)(\d+)$", desired)
    prefix = matched.group(1) if matched else desired
    number = int(matched.group(2)) + 1 if matched else 1
    while f"{prefix}{number}" in used:
        number += 1
    return f"{prefix}{number}"


def create_blank_script_group(
    script_id: str, user_id: str, *, name: str = "新建配置组"
) -> dict[str, str]:
    """在 owner 的配置组副本中新建空组，自动避让已有脚本、配置组和资源名。"""

    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    owner = _config_owner(script_config, user_id)
    desired = str(name or "").strip() or "新建配置组"
    if not one_dragon.is_file_safe_script_group_name(desired):
        raise ValueError("配置组名称包含非法字符")
    used = set(one_dragon.list_script_groups(root))
    used.update(
        one_dragon.list_user_script_group_names(script_id, user_id, owner=owner)
    )
    used.update(name for name, _ in one_dragon.list_js_scripts(root))
    keymouse = one_dragon.list_key_mouse_scripts(root)
    used.update(keymouse)
    used.update(Path(name).stem for name in keymouse)
    chosen = _next_blank_group_name(desired, used)
    one_dragon.write_user_script_group(
        root,
        script_id,
        user_id,
        chosen,
        one_dragon.make_blank_script_group(chosen),
        owner=owner,
    )
    return {"name": chosen}


def save_script_group(
    script_id: str, user_id: str, *, name: str, data: dict
) -> tuple[Path | None, int]:
    script_config = _bettergi_script_config(script_id)
    _bettergi_user_id(script_config, user_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import one_dragon

    projects = (data or {}).get("projects")
    if not isinstance(projects, list):
        raise ValueError("projects 必须为数组（按执行顺序的项目列表）")
    owner = _config_owner(script_config, user_id)
    with one_dragon.script_group_write_lock(script_id, owner, name):
        existing = one_dragon.read_user_script_group(
            root, script_id, user_id, name, owner=owner
        )
        if one_dragon.is_switch_group(name) or one_dragon.is_switch_group(
            existing.get("name", "")
        ):
            raise ValueError("切号配置组由 MAS 临时管理")
        preserved = {
            key: value
            for key, value in existing.items()
            if key not in _GROUP_EDITOR_FIELDS
        }
        out = one_dragon.write_user_script_group(
            root,
            script_id,
            user_id,
            name,
            {**preserved, **data},
            owner=owner,
        )
        return (out, len(projects))


def _apply_queue_side_effects(
    script_config: RuntimeBetterGIConfig,
    user: BetterGIUserConfig,
    patch: dict[str, Any],
    *,
    current_plan: str,
    current_groups: list[str],
) -> None:
    """队列（``Queue``）变更的保存侧效果：清理 Plan 孤儿实例 + 生成录制配置组副本。

    队列是唯一真相源：落盘 ``Queue`` 时，Plan 中不再被引用的战斗实例会残留成孤儿，
    这里顺手剪掉；队列里的录制（KeyMouse）需要提前生成 owner 配置组副本，右栏才能
    读到内容、运行时才能物化。**仅在 patch 含 Queue 时触发**，避免其它字段保存误伤；
    被关闭（enabled=false）但仍在队列的行其实例保留。

    两步都是尽力而为：失败只记日志，绝不阻断保存。
    """

    if "queue" not in patch:
        return
    try:
        from bettergi_adapter.tools import one_dragon_plan

        plan = patch.get("plan", current_plan) or ""
        groups = patch.get("groups", current_groups) or []
        new_plan = one_dragon_plan.prune_plan_to_queue(plan, patch["queue"], groups)
        if new_plan != plan:
            patch["plan"] = new_plan
    except Exception as e:  # pragma: no cover - 兜底：同步失败不应阻断保存
        import logging

        logging.getLogger(__name__).warning(
            "队列变更同步清理 Plan 孤儿实例失败（已忽略）: %s", e
        )
    try:
        from bettergi_adapter.tools import config_source
        from bettergi_adapter.tools import one_dragon as _od

        root = Path(str(script_config.info.root_path or "")).expanduser()
        queue = _od.parse_one_dragon_queue(patch["queue"])
        _od.ensure_keymouse_groups(
            root,
            str(script_config.uid),
            str(user.uid),
            [e.get("name") for e in queue if isinstance(e, dict)],
            owner=config_source.config_owner(script_config, user),
        )
    except Exception:  # pragma: no cover - 兜底：生成失败不应阻断保存
        import logging

        logging.getLogger(__name__).warning(
            "为队列中的录制生成配置组副本失败（已忽略）", exc_info=True
        )


def read_shared_fields(script_id: str, user_id: str) -> dict[str, Any]:
    """读取托管共享配置字段（账号页在 shared 来源下用它做视图投影）。"""

    from bettergi_adapter.tools import config_source

    script_config = _bettergi_script_config(script_id)
    user = _bettergi_user_config(script_config, user_id)
    if not config_source.is_shared(user):
        raise ValueError("该账号未使用托管共享配置")
    return config_source.shared_field_payload(script_config.shared)


async def save_shared_fields(
    script_id: str, user_id: str, settings: dict[str, Any]
) -> dict[str, Any]:
    """写入托管共享配置字段（只接受共享白名单，账号必须处于 shared 来源）。

    共享配置是**单一权威源**：这里直接改 ``script.shared``，所有 shared 账号立即生效；
    账号侧 ``OneDragon`` 保留不动（切回独立时仍回到自己原来的配置）。
    """

    from bettergi_adapter.tools import config_source

    script_config = _bettergi_script_config(script_id)
    user = _bettergi_user_config(script_config, user_id)
    if not config_source.is_shared(user):
        raise ValueError("该账号未使用托管共享配置")
    # 直接调用（未先打开页面）时也补一次播种，保证第一次保存不丢账号原有配置
    await config_source.ensure_shared_seed(script_config, user)
    payload = {
        key: value
        for key, value in (settings or {}).items()
        if key in config_source.SHARED_TASK_FIELDS
    }
    if not payload:
        return config_source.shared_field_payload(script_config.shared)
    shared = script_config.shared
    _apply_queue_side_effects(
        script_config,
        user,
        payload,
        current_plan=str(shared.plan or ""),
        current_groups=list(shared.groups or []),
    )
    await script_config.update(
        type(script_config).model_validate({"shared": payload}),
        check_visibility=False,
    )
    return config_source.shared_field_payload(script_config.shared)


def _flow_owner_fields(script_config: RuntimeBetterGIConfig, user: BetterGIUserConfig):
    """返回 (可写任务字段对象, 待迁移 payload)。"""

    from .tools import config_source
    from .tools import flows as flow_model

    fields = config_source.task_fields(script_config, user)
    if fields.flow_version >= flow_model.FLOW_SCHEMA_VERSION and fields.flows.strip():
        return fields, None
    return fields, fields.flow_migration_payload()


def read_flows(script_id: str, user_id: str) -> dict[str, Any]:
    """读取规范化流程配置；旧队列只在内存迁移并返回 ``needs_migration``。

    旧版 v2 配置没有 ``freeBefore`` 时，``validate_flows`` 按默认关闭且空列表补齐。
    """

    script_config = _bettergi_script_config(script_id)
    user = _bettergi_user_config(script_config, user_id)
    fields, payload = _flow_owner_fields(script_config, user)
    from .tools import flows as flow_model

    resolved = (
        flow_model.validate_flows(fields.flows)
        if payload is None
        else json.loads(payload["flows"])
    )
    raw_plan = str((payload.get("plan") if payload else fields.plan) or "")
    # 读路径也返回硬约束视图：旧账号已保存的 v2 配置没有 beforeStaminaEnabled 字段，
    # 活动步骤也可能还是 {}。前端发现 needsPolicySync 后会立即通过 save_flows 持久化。
    hardened_plan = _ensure_flow_plan_steps(raw_plan, resolved)
    return {
        "flowVersion": fields.flow_version,
        "needsMigration": payload is not None,
        "flows": resolved,
        "plan": hardened_plan,
        "needsPolicySync": payload is None and hardened_plan != raw_plan,
        "migrationPlan": payload.get("plan") if payload else None,
        "activityExecutorReady": False,
        "activityExecutorReason": "activity_executor_unavailable",
    }


def _ensure_flow_plan_steps(plan_json: str, flows: dict[str, Any]) -> str:
    """保存前确认流程引用的战斗实例都在 Plan；只补系统槽位，不篡改已有 settings。"""

    from .tools import flows as flow_model
    from .tools.one_dragon_plan import parse_one_dragon_plan

    raw = json.loads(plan_json) if plan_json.strip() else {"version": 1, "steps": []}
    if not isinstance(raw, dict):
        raw = {"version": 1, "steps": []}
    steps = raw.setdefault("steps", [])
    if not isinstance(steps, list):
        raise ValueError("Plan steps 无效")
    by_uid = {str(s.get("uid")): s for s in steps if isinstance(s, dict)}
    parsed = parse_one_dragon_plan(steps)
    parsed_by_uid = {str(s.get("uid")): s for s in parsed}
    referenced_activity = {
        kind: task["stepUid"] for kind, task in flows["activity"]["tasks"].items()
    }
    for kind in flow_model.ACTIVITY_ORDER:
        uid = referenced_activity[kind]
        if uid not in by_uid:
            fixed = flow_model.enforce_activity_fixed_settings({}, kind)
            steps.append(
                {
                    "uid": uid,
                    "kind": "builtin",
                    "name": flow_model.ACTIVITY_STEP_NAMES[kind],
                    "enabled": False,
                    "settings": fixed,
                }
            )
            by_uid[uid] = steps[-1]
        else:
            # 活动体力的次数与树脂设置不开放且必须硬生效：每次保存都覆盖回固定值，
            # 防止旧前端/手工请求留下“耗尽树脂”“用脆弱树脂”等不一致配置。
            target = by_uid[uid]
            existing_settings = target.get("settings")
            target["settings"] = flow_model.enforce_activity_fixed_settings(
                existing_settings if isinstance(existing_settings, dict) else {}, kind
            )
            target["name"] = flow_model.ACTIVITY_STEP_NAMES[kind]
    for item in flows["daily"]["staminaOrder"]:
        uid = item["uid"]
        step = parsed_by_uid.get(uid)
        if step is None:
            # 旧队列左栏的“添加/复制”允许新增体力实例；为它补一份独立 Plan 步骤，
            # 之后右侧 GroupSettings 即可按 uid → 实例名读写这份独立配置。
            used_names = {
                str(entry.get("name") or "")
                for entry in steps
                if isinstance(entry, dict)
            }
            instance = (
                item["type"]
                if item["type"] not in used_names
                else f"{item['type']}-{uid}"
            )
            new_step = {
                "uid": uid,
                "kind": "builtin",
                "name": instance,
                "enabled": bool(item.get("enabled", True)),
                "settings": {},
            }
            steps.append(new_step)
            by_uid[uid] = new_step
            parsed_by_uid[uid] = new_step
            continue
        if not str(step.get("name") or "").startswith(item["type"]):
            raise ValueError(f"体力作战实例不存在或类型不匹配：{item['type']} ({uid})")
        # 行开关是执行是否选择该实例的唯一真相；同步到 Plan 的 enabled 供旧运行兼容读取。
        if uid in by_uid:
            by_uid[uid]["enabled"] = bool(item.get("enabled", True))
    raw["steps"] = steps
    return json.dumps(raw, ensure_ascii=False)


async def save_flows(script_id: str, user_id: str, incoming: Any) -> dict[str, Any]:
    """校验并保存流程配置（shared 写共享段，independent 写账号段）。

    保存时如果旧队列尚未迁移，先把旧配置转换为 v2 并补全 Plan 默认实例；不会
    修改 BetterGI 安装目录或启动任何进程。自由流程/类型/内部资产在此再次校验，
    不依赖前端隐藏。
    """

    from .tools import config_source
    from .tools import flows as flow_model

    script_config = _bettergi_script_config(script_id)
    user = _bettergi_user_config(script_config, user_id)
    if config_source.config_base(user) == config_source.BASE_NATIVE:
        raise ValueError("原生直通模式不使用流程配置")
    fields, migration = _flow_owner_fields(script_config, user)
    validated = flow_model.validate_flows(incoming)
    base_plan = migration["plan"] if migration is not None else str(fields.plan or "")
    plan_json = _ensure_flow_plan_steps(base_plan, validated)
    payload = {
        "flow_version": flow_model.FLOW_SCHEMA_VERSION,
        "flows": flow_model.flows_json(validated),
        "plan": plan_json,
    }
    if config_source.is_shared(user):
        await script_config.update(
            type(script_config).model_validate({"shared": payload}),
            check_visibility=False,
        )
    else:
        await user.update(
            type(user).model_validate({"one_dragon": payload}),
            check_visibility=False,
        )
    return read_flows(script_id, user_id)


async def copy_task_config(script_id: str, user_id: str) -> dict[str, Any]:
    """把当前来源的任务配置复制到另一来源（shared ⇄ independent）。

    复制覆盖的是**另一侧（目标）**：先给目标侧存底（目标字段 + 目标副本 + 目标来源
    标注），存底失败就中止、不覆盖；成功后可经「配置恢复」找回目标旧值。
    ``BossClaimCounts`` 等账号私有字段不参与复制。
    """

    from bettergi_adapter.tools import backup_archive, config_source

    script_config = _bettergi_script_config(script_id)
    user = _bettergi_user_config(script_config, user_id)
    if config_source.config_base(user) == config_source.BASE_NATIVE:
        raise ValueError("原生来源没有可复制的 MAS 配置，请先切换到共享或独立配置")
    backup_archive.archive_copy_target_backup(script_id, user_id, script_config, user)
    return await config_source.copy_task_config(script_config, user)


def read_game_info(script_id: str, detect_path: str) -> dict[str, str | None]:
    script_config = _bettergi_script_config(script_id)
    root = _bettergi_root(script_config)
    from bettergi_adapter.tools import game_info

    data = game_info.read_game_info(root, detect_path)
    return data


def normalize_user_queue(user: BetterGIUserConfig, patch: dict[str, Any]) -> None:
    """保存队列时清除计划里不再被引用的战斗实例。"""
    from bettergi_adapter.tools import one_dragon_plan

    # 队列是唯一真相源；已关闭但仍在队列里的行保留其实例。
    plan = patch.get("plan", user.one_dragon.plan) or ""
    groups = patch.get("groups", user.one_dragon.groups) or []
    normalized = one_dragon_plan.prune_plan_to_queue(plan, patch["queue"], groups)
    if normalized != plan:
        patch["plan"] = normalized


def prepare_queue_recordings(
    root: Path, script_id: str, user_id: str, queue: Any
) -> dict[Path, dict[str, Any]]:
    """为已提交队列中的录制准备账号配置组，供编辑和运行时复用。"""
    from bettergi_adapter.tools import one_dragon

    entries = one_dragon.parse_one_dragon_queue(queue)
    return one_dragon.prepare_keymouse_groups(
        root,
        script_id,
        user_id,
        [entry.get("name") for entry in entries if isinstance(entry, dict)],
    )
