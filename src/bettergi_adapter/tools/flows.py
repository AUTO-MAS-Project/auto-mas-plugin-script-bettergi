"""流程（活动 / 自由前 / 日常 / 自由后）的纯领域模型。

本模块不读写 BetterGI 文件、不启动进程，只负责：

* 解析、校验、迁移 ``flows`` JSON；
* 从运行期活动快照判断活动流程是否应该执行；
* 生成日常流程的固定步骤顺序和两段自由流程的启用项。

运行器与界面都消费同一套纯函数，避免“界面看起来是一种顺序、执行时是另一种”。
战斗实例的深入参数仍在既有的 ``plan.steps[].settings`` / owner 副本中，本模块
只引用实例 uid；不会把整份 Plan 再复制进流程 JSON。
"""

from __future__ import annotations

import asyncio
import json
import math
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence

FLOW_SCHEMA_VERSION = 2

FLOW_ACTIVITY = "activity"
FLOW_FREE_BEFORE = "free_before"
FLOW_DAILY = "daily"
FLOW_FREE = "free"
FLOW_ORDER = (FLOW_ACTIVITY, FLOW_FREE_BEFORE, FLOW_DAILY, FLOW_FREE)

FLOW_LABELS = {
    FLOW_ACTIVITY: "活动流程",
    FLOW_FREE_BEFORE: "自由流程（日常前）",
    FLOW_DAILY: "日常流程",
    FLOW_FREE: "自由流程（日常后）",
}
"""流程的界面/报告标签；旧 ``free`` 流程在日常之后，改名为自由流程（日常后）。"""

FREE_FLOW_CONFIG_KEYS = {
    FLOW_FREE_BEFORE: "freeBefore",
    FLOW_FREE: "free",
}
"""自由流程 ID → flows JSON 字段名。日常后沿用旧 ``free`` 字段以兼容存量配置。"""

FREE_GROUP_KINDS = frozenset({"custom", "scriptgroup"})
"""自由流程中代表一个完整自定义配置组的条目类型。"""

ALL_WEEKDAYS = (1, 2, 3, 4, 5, 6, 7)
"""运行日取值：ISO 星期编号，1=周一 … 7=周日。"""

FREE_BEFORE_INSTANCE_UID_BASE = 900_000_000
"""自由流程（日常前）实例键的数字后缀起点。

实例键形如 ``{原组名}-{数字}``，沿用 ``one_dragon._instance_base_name`` 的
``组名-数字`` 约定：首次编辑可回退读取原组合内容，保存后落独立 owner 副本。
使用高位区间可避开旧 ``free`` 同组多实例的 ``组名-{小uid}`` 实例键，保证两段
自由流程引用同一来源组时仍分别读写各自副本。
"""


def free_config_key(flow: str) -> str:
    try:
        return FREE_FLOW_CONFIG_KEYS[flow]
    except KeyError:
        raise ValueError(f"不是自由流程：{flow}") from None


COMBAT_TYPES = ("自动秘境", "自动地脉花", "自动幽境危战", "自动首领讨伐")
"""体力作战允许的四种默认战斗配置组类型（与 BetterGI 内置名一致）。"""

DEFAULT_STAMINA_ORDER = ("自动幽境危战", "自动地脉花", "自动首领讨伐", "自动秘境")
"""新用户默认顺序，沿用旧前端种子中四场战斗的相对顺序。"""

DAILY_REWARD_ORDER = ("mail", "serenitea", "daily")
"""日常奖励内部固定顺序：领取邮件 → 领取尘歌壶奖励 → 领取每日奖励。"""

DAILY_REWARD_NAMES = {
    "mail": "领取邮件",
    "serenitea": "领取尘歌壶奖励",
    "daily": "领取每日奖励",
}

ACTIVITY_LEGEND = "leyline_overflow"
ACTIVITY_MATERIAL = "material_overflow"
ACTIVITY_STYGIAN = "stygian_outbreak"
ACTIVITY_ORDER = (ACTIVITY_LEGEND, ACTIVITY_MATERIAL, ACTIVITY_STYGIAN)

ACTIVITY_LABELS = {
    ACTIVITY_LEGEND: "地脉移涌",
    ACTIVITY_MATERIAL: "盛材移涌",
    ACTIVITY_STYGIAN: "幽境危战",
}

# 活动实例与日常实例分开：系统槽位不在体力作战列表中出现，也不能进入自由流程。
ACTIVITY_STEP_NAMES = {
    ACTIVITY_LEGEND: "自动地脉花-活动-地脉移涌",
    ACTIVITY_MATERIAL: "自动秘境-活动-盛材移涌",
    ACTIVITY_STYGIAN: "自动幽境危战-活动-幽境危战",
}
ACTIVITY_BASE_TYPES = {
    ACTIVITY_LEGEND: "自动地脉花",
    ACTIVITY_MATERIAL: "自动秘境",
    ACTIVITY_STYGIAN: "自动幽境危战",
}

# 活动素材只刷取 60 体力：次数与树脂不在活动面板开放，Plan 配置每次保存时强制归位。
# - 地脉花：原粹 20/次，固定 3 次；关闭树脂耗尽、自动取最小次数与脆弱/须臾树脂。
# - 秘境素材：指定次数模式，仅使用 3 次原粹树脂（20/次），其余树脂次数为 0。
ACTIVITY_FIXED_STAMINA_COST = {
    ACTIVITY_LEGEND: 60,
    ACTIVITY_MATERIAL: 60,
}
ACTIVITY_FIXED_PLAN_SETTINGS: dict[str, dict[str, Any]] = {
    ACTIVITY_LEGEND: {
        "isResinExhaustionMode": False,
        "openModeCountMin": False,
        "count": 3,
        "useFragileResin": False,
        "useTransientResin": False,
    },
    ACTIVITY_MATERIAL: {
        "specifyResinUse": True,
        "originalResinUseCount": 3,
        "condensedResinUseCount": 0,
        "transientResinUseCount": 0,
        "fragileResinUseCount": 0,
    },
}
# 右栏/原生键形态（save_one_dragon_settings 在映射到 Plan 前先锁回同一硬约束）。
ACTIVITY_FIXED_NATIVE_SETTINGS: dict[str, dict[str, Any]] = {
    ACTIVITY_LEGEND: {
        "LeyLineResinExhaustionMode": False,
        "LeyLineOpenModeCountMin": False,
        "LeyLineRunCount": 3,
        "useFragileResin": False,
        "useTransientResin": False,
    },
    ACTIVITY_MATERIAL: {
        "specifyResinUse": True,
        "originalResinUseCount": 3,
        "condensedResinUseCount": 0,
        "transientResinUseCount": 0,
        "fragileResinUseCount": 0,
    },
}


def enforce_activity_fixed_settings(
    settings: Mapping[str, Any] | None, kind: str
) -> dict[str, Any]:
    """返回带活动硬约束的 Plan 设置副本；不改动用户可配置的其他字段。"""

    clean = deepcopy(dict(settings or {}))
    clean.update(deepcopy(ACTIVITY_FIXED_PLAN_SETTINGS.get(kind, {})))
    return clean


# 自由流程禁止的默认组与运行期内部资产。自由流程只允许用户自己的非内置内容。
RUNTIME_GROUP_NAMES = frozenset(
    {
        "MAS切换账号",
        "MAS一条龙",
        "MAS独立配置",
        "MAS共享配置",
        "MASOneDragon",
    }
)

_NAMESPACE = uuid.UUID("6f7fba6e-5e85-4d8c-9e5a-2f4b8c4d2e31")


def _uid(key: str) -> str:
    return uuid.uuid5(_NAMESPACE, key).hex


def activity_step_uid(kind: str) -> str:
    return _uid(f"activity:{kind}")


def _daily_step_uid(kind: str, occurrence: int) -> str:
    return _uid(f"daily:{kind}:{occurrence}")


def _json_obj(raw: Any, default: Any) -> Any:
    if isinstance(raw, str):
        if not raw.strip():
            return deepcopy(default)
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return deepcopy(default)
    if raw is None:
        return deepcopy(default)
    return deepcopy(raw)


def _bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        if value.strip().lower() in ("true", "1", "yes", "on"):
            return True
        if value.strip().lower() in ("false", "0", "no", "off"):
            return False
    return default


def new_activity_tasks() -> dict[str, dict[str, Any]]:
    return {
        kind: {"enabled": False, "stepUid": activity_step_uid(kind)}
        for kind in ACTIVITY_ORDER
    }


def default_flow_config() -> dict[str, Any]:
    """新用户的 v2 默认：活动开但三任务未配置、日常开、两段自由流程都关。"""

    return {
        "version": FLOW_SCHEMA_VERSION,
        "activity": {"enabled": True, "tasks": new_activity_tasks()},
        "freeBefore": {"enabled": False, "items": []},
        "daily": {
            "enabled": True,
            "staminaOrder": [
                {
                    "uid": _daily_step_uid(kind, 0),
                    "type": kind,
                    "enabled": True,
                }
                for kind in DEFAULT_STAMINA_ORDER
            ],
            # 两个日常任务互不影响：普通合成树脂（体力后）与战前合成树脂各有开关/配置。
            "resin": {"enabled": True, "beforeStaminaEnabled": False},
            "rewards": {"mail": True, "serenitea": True, "daily": True},
        },
        "free": {"enabled": False, "items": []},
    }


def _parse_json(raw: Any) -> Any:
    if isinstance(raw, str):
        if not raw.strip():
            return []
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return []
    if raw is None:
        return []
    return raw


def _legacy_rows(
    queue_raw: Any,
    groups: list[str],
    custom_groups_raw: Any,
    if_use_custom_groups: bool,
) -> list[dict[str, Any]]:
    raw_queue = _parse_json(queue_raw)
    rows = (
        [dict(x) for x in raw_queue if isinstance(x, dict)]
        if isinstance(raw_queue, list)
        else []
    )
    selected = {str(x) for x in (groups or [])}
    if not rows:
        # 旧运行时 queue 为空时沿用原生 TaskOrder；模板/前端的八项顺序如下。
        order = (
            "领取邮件",
            "领取尘歌壶奖励",
            "合成树脂",
            "自动幽境危战",
            "自动地脉花",
            "自动首领讨伐",
            "自动秘境",
            "领取每日奖励",
        )
        rows = [
            {"kind": "builtin", "name": name, "enabled": name in selected}
            for name in order
        ]
        customs = _parse_json(custom_groups_raw)
        if if_use_custom_groups and isinstance(customs, list):
            for item in customs:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                if name and name not in order:
                    rows.append(
                        {
                            "kind": "custom",
                            "name": name,
                            "enabled": _bool(item.get("enabled"), True),
                        }
                    )
    return rows


def migrate_legacy_task_fields(
    *,
    queue: Any,
    plan: Any,
    groups: Any,
    custom_groups: Any = "[]",
    if_use_custom_groups: bool = False,
) -> tuple[dict[str, Any], str]:
    """把旧的单一自由队列迁移为 v2。

    返回 ``(flows, plan_json)``。Plan 只补充缺失的默认战斗实例，原有实例 uid、
    settings 与孤儿步骤都原样保留。迁移是确定性的（固定 uuid5），重复调用结果相同。
    """

    from .one_dragon_plan import parse_one_dragon_plan

    groups_list = [str(x) for x in (groups or [])]
    selected = set(groups_list)
    plan_steps = parse_one_dragon_plan(plan)
    plan_dict = _json_obj(plan, {"version": 1, "steps": []})
    if not isinstance(plan_dict, dict):
        plan_dict = {"version": 1, "steps": []}
    if not isinstance(plan_dict.get("steps"), list):
        plan_dict["steps"] = []
    plan_changed = False
    steps = plan_dict["steps"]
    # normalize only in memory; append missing steps to raw dict for round-trip.
    existing_steps = [s for s in plan_steps if isinstance(s, dict)]

    rows = _legacy_rows(
        queue, groups_list, custom_groups, _bool(if_use_custom_groups, False)
    )

    combat_seen: dict[str, int] = {}
    used_plan: set[str] = set()
    stamina: list[dict[str, Any]] = []
    free_items: list[dict[str, Any]] = []
    resin_enabled = False
    reward_enabled = {key: False for key in DAILY_REWARD_ORDER}
    custom_state = {
        str(item.get("name") or "").strip(): _bool(item.get("enabled"), True)
        for item in _parse_json(custom_groups)
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    }

    ordered_plan = list(existing_steps)
    by_uid = {str(s.get("uid")): s for s in ordered_plan if s.get("uid")}

    def _find_step(row: dict[str, Any], base: str, index: int) -> dict[str, Any] | None:
        quid = str(row.get("planUid") or "")
        if quid and quid in by_uid and quid not in used_plan:
            return by_uid[quid]
        for candidate in ordered_plan:
            name = str(candidate.get("name") or "")
            if (
                str(candidate.get("uid")) not in used_plan
                and name == str(row.get("step") or row.get("name") or "")
                and name.startswith(base)
            ):
                return candidate
        for candidate in ordered_plan:
            name = str(candidate.get("name") or "")
            if (
                str(candidate.get("uid")) not in used_plan
                and (name == base or name.startswith(base + "-"))
                and name not in ACTIVITY_STEP_NAMES.values()
            ):
                return candidate
        return None

    for row in rows:
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        if name in COMBAT_TYPES:
            occurrence = combat_seen.get(name, 0)
            combat_seen[name] = occurrence + 1
            step = _find_step(row, name, occurrence)
            effective = name in selected and _bool(row.get("enabled"), True)
            if step is not None and "enabled" in step:
                effective = effective and _bool(step.get("enabled"), True)
            if step is None:
                uid = _daily_step_uid(name, occurrence)
                step_name = name if occurrence == 0 else f"{name}-{uid}"
                # 若旧 Plan 已意外占用该 uid，则换确定性后缀避免碰撞。
                salt = 0
                while uid in by_uid:
                    salt += 1
                    uid = _daily_step_uid(name, occurrence + salt * 1000)
                step = {
                    "version": 1,
                    "kind": "builtin",
                    "name": step_name,
                    "enabled": effective,
                    "settings": {},
                }
                # parse_one_dragon_plan 只保留 uid 等规范键；写入原始 Plan 时补 uid。
                raw_step = {
                    "uid": uid,
                    "kind": "builtin",
                    "name": step_name,
                    "enabled": effective,
                    "settings": {},
                }
                steps.append(raw_step)
                ordered_plan.append(step)
                by_uid[uid] = step
                plan_changed = True
                stamina_uid = uid
            else:
                stamina_uid = str(step.get("uid") or "")
                if not stamina_uid:
                    stamina_uid = _daily_step_uid(name, occurrence)
                used_plan.add(stamina_uid)
            stamina.append(
                {"uid": stamina_uid, "type": name, "enabled": bool(effective)}
            )
        elif name == "合成树脂":
            resin_enabled = name in selected
        elif name == "领取邮件":
            reward_enabled["mail"] = name in selected
        elif name == "领取尘歌壶奖励":
            reward_enabled["serenitea"] = name in selected
        elif name == "领取每日奖励":
            reward_enabled["daily"] = name in selected
        else:
            # 非内置：保留原行的全部可持久化字段（包括显示名/后缀/启用）。
            item = {
                k: deepcopy(v)
                for k, v in row.items()
                if k
                in (
                    "uid",
                    "kind",
                    "name",
                    "displayName",
                    "suffix",
                    "planUid",
                    "step",
                    "enabled",
                )
            }
            item.setdefault("kind", "custom")
            if "enabled" not in item:
                item["enabled"] = custom_state.get(name, True)
            free_items.append(item)

    # 活动专用实例（默认未配置/关闭）。仅补缺失，不改已有活动配置。
    raw_steps = steps
    for kind in ACTIVITY_ORDER:
        uid = activity_step_uid(kind)
        if not any(
            str(s.get("uid") or "") == uid for s in raw_steps if isinstance(s, dict)
        ):
            raw_steps.append(
                {
                    "uid": uid,
                    "kind": "builtin",
                    "name": ACTIVITY_STEP_NAMES[kind],
                    "enabled": False,
                    "settings": enforce_activity_fixed_settings({}, kind),
                }
            )
            plan_changed = True

    free_enabled = bool(free_items) and (
        _bool(if_use_custom_groups, False)
        or any(_bool(x.get("enabled"), True) for x in free_items)
    )
    flows = {
        "version": FLOW_SCHEMA_VERSION,
        "activity": {"enabled": True, "tasks": new_activity_tasks()},
        # 旧自由队列迁移到日常之后（原 free 字段）；新增的日常前流程默认关闭且为空。
        "freeBefore": {"enabled": False, "items": []},
        "daily": {
            "enabled": True,
            "staminaOrder": stamina,
            "resin": {"enabled": bool(resin_enabled), "beforeStaminaEnabled": False},
            "rewards": reward_enabled,
        },
        "free": {"enabled": free_enabled, "items": free_items},
    }
    if not plan_changed and isinstance(plan, str):
        plan_json = plan
    else:
        plan_json = json.dumps(plan_dict, ensure_ascii=False)
    return flows, plan_json


def validate_free_item(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise ValueError("自由流程项必须是对象")
    name = str(item.get("name") or "").strip()
    if not name:
        raise ValueError("自由流程项缺少名称")
    if name in COMBAT_TYPES or name in {
        "领取邮件",
        "合成树脂",
        "领取尘歌壶奖励",
        "领取每日奖励",
    }:
        raise ValueError(f"自由流程不能添加默认配置组：{name}")
    if name in RUNTIME_GROUP_NAMES or name.startswith("MAS-"):
        raise ValueError(f"自由流程不能添加 MAS 运行期资产：{name}")
    if name in ACTIVITY_STEP_NAMES.values():
        raise ValueError(f"自由流程不能添加活动专用实例：{name}")
    kind = str(item.get("kind") or "custom").strip()
    if kind not in ("custom", "js", "pathing", "scriptgroup", "keymouse"):
        raise ValueError(f"自由流程项类型无效：{kind}")
    out = deepcopy(item)
    out["name"] = name
    out["kind"] = kind
    out["enabled"] = _bool(item.get("enabled"), True)
    # 运行日只属于自由流程里的自定义配置组条目：缺省=每天，显式空数组=每天都不运行。
    # 它不进入组文件，因此不会与项目、战斗策略或行走设置互相覆盖。
    if kind in FREE_GROUP_KINDS and "runWeekdays" in item:
        raw_days = item.get("runWeekdays")
        if not isinstance(raw_days, list):
            raise ValueError("自由流程运行日必须是星期编号数组")
        if any(type(day) is not int or day not in ALL_WEEKDAYS for day in raw_days):
            raise ValueError("自由流程运行日只能包含 1（周一）至 7（周日）")
        if len(set(raw_days)) != len(raw_days):
            raise ValueError("自由流程运行日不能重复")
        out["runWeekdays"] = sorted(raw_days)
    else:
        # JS/路径/录制等独立项没有组级运行日；清理手编残留，避免留下看似生效的字段。
        out.pop("runWeekdays", None)
    return out


def _free_row_uid(item: Mapping[str, Any], index: int) -> int:
    """与前端 ``freeInstance`` 的 rowUid 同口径（数字 uid 取绝对值，否则用位置回退）。"""

    raw = item.get("uid")
    if isinstance(raw, bool):
        raw = int(raw)
    elif raw is None:
        raw = 0
    elif isinstance(raw, str):
        try:
            raw = float(raw) if raw.strip() else 0.0
        except ValueError:
            return 900_000 + index
    if isinstance(raw, (int, float)) and math.isfinite(raw):
        return abs(int(raw))
    return 900_000 + index


def _free_before_instance_names(
    rows: Sequence[Mapping[str, Any]],
    reserved: Sequence[str] = (),
) -> list[str]:
    """为日常前的自由项分配/保留稳定实例键；已有且不冲突的规范实例键原样保留。"""

    used = {str(name) for name in reserved if str(name)}
    used.update(str(row.get("name") or "") for row in rows)
    names: list[str] = []
    for index, row in enumerate(rows):
        name = str(row.get("name") or "")
        current = str(row.get("step") or "").strip()
        prefix = f"{name}-"
        tail = current[len(prefix) :] if current.startswith(prefix) else ""
        is_canonical_key = tail.isdigit() and int(tail) >= FREE_BEFORE_INSTANCE_UID_BASE
        if is_canonical_key and current not in used:
            names.append(current)
            used.add(current)
            continue
        suffix = FREE_BEFORE_INSTANCE_UID_BASE + _free_row_uid(row, index)
        candidate = f"{name}-{suffix}"
        while candidate in used:
            suffix += 1
            candidate = f"{name}-{suffix}"
        names.append(candidate)
        used.add(candidate)
    return names


def free_instance_names(flow: str, items: Sequence[Mapping[str, Any]]) -> list[str]:
    """返回某段自由流程每个条目在 owner 副本/执行层使用的实例名（与前端同口径）。

    * 旧 ``free``（日常后）：保持既有实例键语义——显式 ``step`` 优先；否则同组
      最小 uid 用基名，其余用 ``基名-uid``。
    * 新 ``free_before``（日常前）：一律使用独立实例键（持久化在 ``step``）；
      缺省时按高位数字后缀确定性补齐，不与旧 ``free`` 的基名/实例键冲突。
    """

    free_config_key(flow)
    rows = [item for item in items if isinstance(item, Mapping)]
    if flow == FLOW_FREE_BEFORE:
        return _free_before_instance_names(rows)
    ids = [_free_row_uid(row, index) for index, row in enumerate(rows)]
    names: list[str] = []
    for index, row in enumerate(rows):
        explicit = str(row.get("step") or "").strip()
        if explicit:
            names.append(explicit)
            continue
        name = str(row.get("name") or "")
        first = min(
            ids[other]
            for other, candidate in enumerate(rows)
            if candidate.get("kind") == row.get("kind")
            and candidate.get("name") == row.get("name")
        )
        names.append(name if ids[index] == first else f"{name}-{ids[index]}")
    return names


def validate_flows(raw: Any) -> dict[str, Any]:
    """严格校验已保存的 v2；非法配置拒绝运行/保存，不猜测修复成某个任务。"""

    data = _json_obj(raw, {})
    if not isinstance(data, dict):
        raise ValueError("flows 必须是 JSON 对象")
    if data.get("version") != FLOW_SCHEMA_VERSION:
        raise ValueError("flows.version 必须为 2；旧配置请先迁移")
    activity = data.get("activity")
    daily = data.get("daily")
    free = data.get("free")
    # freeBefore 是后加的字段：旧配置缺失时按默认（关闭 + 空列表）补齐，不报错。
    free_before = data.get("freeBefore")
    if free_before is None:
        free_before = {"enabled": False, "items": []}
    if not all(isinstance(x, dict) for x in (activity, daily, free, free_before)):
        raise ValueError("flows 缺少 activity/daily/free，或 freeBefore 不是对象")
    tasks = activity.get("tasks")
    if not isinstance(tasks, dict):
        raise ValueError("activity.tasks 必须是对象")
    clean_tasks: dict[str, dict[str, Any]] = {}
    for kind in ACTIVITY_ORDER:
        task = tasks.get(kind)
        if not isinstance(task, dict):
            raise ValueError(f"缺少活动任务配置：{kind}")
        uid = str(task.get("stepUid") or "").strip()
        if uid != activity_step_uid(kind):
            raise ValueError(f"活动任务 {kind} 的实例 uid 无效")
        clean_tasks[kind] = {
            "enabled": _bool(task.get("enabled"), False),
            "stepUid": uid,
        }
    for kind in tasks:
        if kind not in ACTIVITY_ORDER:
            raise ValueError(f"未支持的活动类型：{kind}")

    stamina = daily.get("staminaOrder")
    if not isinstance(stamina, list):
        raise ValueError("daily.staminaOrder 必须是列表")
    clean_stamina: list[dict[str, Any]] = []
    seen_uids: set[str] = set()
    for item in stamina:
        if not isinstance(item, dict):
            raise ValueError("体力作战项必须是对象")
        kind = str(item.get("type") or "")
        if kind not in COMBAT_TYPES:
            raise ValueError(f"体力作战只能添加四种战斗默认配置组：{kind or '空'}")
        uid = str(item.get("uid") or "").strip()
        if not uid or uid in seen_uids:
            raise ValueError(f"体力作战项 uid 缺失或重复：{uid or kind}")
        seen_uids.add(uid)
        clean_item = {
            "uid": uid,
            "type": kind,
            "enabled": _bool(item.get("enabled"), True),
        }
        for label_key in ("displayName", "suffix"):
            value = item.get(label_key)
            if isinstance(value, str) and value.strip():
                clean_item[label_key] = value.strip()
        clean_stamina.append(clean_item)
    resin = daily.get("resin")
    rewards = daily.get("rewards")
    if not isinstance(resin, dict) or not isinstance(rewards, dict):
        raise ValueError("daily.resin/rewards 必须是对象")
    clean_rewards = {}
    for key in DAILY_REWARD_ORDER:
        clean_rewards[key] = _bool(rewards.get(key), False)
    items = free.get("items")
    if not isinstance(items, list):
        raise ValueError("free.items 必须是列表")
    clean_items = [validate_free_item(item) for item in items]
    before_items = free_before.get("items")
    if not isinstance(before_items, list):
        raise ValueError("freeBefore.items 必须是列表")
    clean_before_items = [validate_free_item(item) for item in before_items]
    # 新流程为每个条目分配稳定独立实例键；旧 free 的键/回退规则保持不变，仅把
    # 其已占用的名称列为保留项，避免两段流程引用同一来源组时撞到同一 owner 副本。
    reserved = {
        str(item.get("name") or "")
        for item in clean_items
        if str(item.get("name") or "")
    }
    reserved.update(free_instance_names(FLOW_FREE, clean_items))
    for item, instance in zip(
        clean_before_items,
        _free_before_instance_names(clean_before_items, sorted(reserved)),
    ):
        item["step"] = instance
    return {
        "version": FLOW_SCHEMA_VERSION,
        "activity": {
            "enabled": _bool(activity.get("enabled"), True),
            "tasks": clean_tasks,
        },
        "freeBefore": {
            "enabled": _bool(free_before.get("enabled"), False),
            "items": clean_before_items,
        },
        "daily": {
            "enabled": _bool(daily.get("enabled"), True),
            "staminaOrder": clean_stamina,
            "resin": {
                "enabled": _bool(resin.get("enabled"), True),
                # v2 早期数据只有一个“战前合成”联动开关；读到它时等价迁移为独立的
                # 战前任务开关，普通任务保持原开关。两个任务分别启停，但共用同一份
                # 合成树脂参数（OneDragon 原生任务没有 per-entry 设置）。
                "beforeStaminaEnabled": (
                    _bool(resin.get("beforeStaminaEnabled"), False)
                    if "beforeStaminaEnabled" in resin
                    else _bool(resin.get("enabled"), True)
                    and _bool(resin.get("craftBeforeStamina"), False)
                ),
            },
            "rewards": clean_rewards,
        },
        "free": {
            "enabled": _bool(free.get("enabled"), False),
            "items": clean_items,
        },
    }


def parse_flows(raw: Any, *, strict: bool = True) -> dict[str, Any]:
    if isinstance(raw, str) and not raw.strip():
        return default_flow_config()
    return validate_flows(raw) if strict else _json_obj(raw, default_flow_config())


def flows_json(flows: Mapping[str, Any]) -> str:
    return json.dumps(flows, ensure_ascii=False, separators=(",", ":"))


# ───────────────────────── 运行计划（纯函数） ─────────────────────────


def _bool_enabled(value: Any, default: bool = True) -> bool:
    return value if isinstance(value, bool) else default


def plan_daily(flows: Mapping[str, Any]) -> list[dict[str, Any]]:
    """返回日常流程的有序执行项；外层顺序不受 staminaOrder 之外的字段影响。"""

    daily = flows.get("daily") or {}
    if not _bool_enabled(daily.get("enabled"), True):
        return []
    stamina = [
        item
        for item in (daily.get("staminaOrder") or [])
        if isinstance(item, dict)
        and item.get("type") in COMBAT_TYPES
        and _bool_enabled(item.get("enabled"), True)
    ]
    resin = daily.get("resin") or {}
    rewards = daily.get("rewards") or {}
    steps: list[dict[str, Any]] = []
    resin_enabled = _bool_enabled(resin.get("enabled"), True)
    # 战前合成是独立任务，不再依赖普通合成树脂的开关；没有实际体力项时不会白跑前置。
    before_resin_enabled = _bool_enabled(resin.get("beforeStaminaEnabled"), False)
    if before_resin_enabled and stamina:
        steps.append({"kind": "resin", "position": "before_stamina"})
    for item in stamina:
        steps.append(
            {
                "kind": "stamina",
                "type": item["type"],
                "uid": item["uid"],
            }
        )
    if resin_enabled:
        steps.append({"kind": "resin", "position": "after_stamina"})
    for key in DAILY_REWARD_ORDER:
        if _bool_enabled(rewards.get(key), False):
            steps.append({"kind": "reward", "reward": key})
    return steps


def plan_free(flows: Mapping[str, Any], flow: str = FLOW_FREE) -> list[dict[str, Any]]:
    """返回某个自由流程的启用项；``flow`` 为 ``free``（日常后）或 ``free_before``（日常前）。

    返回副本带规范化后的 ``step`` 实例名，执行层 ``free_queue`` 与右栏编辑读取同一
    解析结果，避免同名来源组在两段流程里共用一份 owner 副本。
    """

    free = flows.get(free_config_key(flow)) or {}
    if not _bool_enabled(free.get("enabled"), False):
        return []
    raw_items = [item for item in (free.get("items") or []) if isinstance(item, dict)]
    instances = free_instance_names(flow, raw_items)
    out: list[dict[str, Any]] = []
    for item, instance in zip(raw_items, instances):
        if not _bool_enabled(item.get("enabled"), True):
            continue
        cleaned = validate_free_item(item)
        cleaned["step"] = instance
        out.append(cleaned)
    return out


# ───────────────────────── 活动快照与决策 ─────────────────────────

_UTC8 = timezone(timedelta(hours=8))
_WINDOW_DRIFT = "window_rule_drift"


def _parse_time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_UTC8)
    return parsed.astimezone(_UTC8)


def classify_activity(name: Any) -> str | None:
    """只识别需求范围内的三类活动；文案别名集中在这里，未知一律不猜。"""

    text = str(name or "").strip()
    if not text:
        return None
    if "地脉移涌" in text:
        return ACTIVITY_LEGEND
    if "盛材移涌" in text or "精通移涌" in text:
        return ACTIVITY_MATERIAL
    if "幽境危战" in text:
        return ACTIVITY_STYGIAN
    return None


def effective_activity_window(
    kind: str,
    start: Any,
    end: Any,
    *,
    outbreak_start: Any = None,
    outbreak_end: Any = None,
) -> tuple[datetime, datetime] | None:
    """返回某类活动的“可消耗树脂”半开窗口 ``[start,end)``。

    地脉/盛材用整个活动窗口。幽境必须用紊乱爆发期：上游若显式给出
    ``outbreakStart/outbreakEnd`` 优先使用；否则仅接受已核对的 10:00 开启
    规则并推导到开启日后第 10 个自然日 04:00（即公告的 03:59 结束）。
    规则漂移返回 None，由上层 fail-closed，不拿整体活动时间凑合。
    """

    start_dt, end_dt = _parse_time(start), _parse_time(end)
    if start_dt is None or end_dt is None or end_dt <= start_dt:
        return None
    if kind != ACTIVITY_STYGIAN:
        return (start_dt, end_dt) if kind in ACTIVITY_ORDER else None
    explicit_start, explicit_end = (
        _parse_time(outbreak_start),
        _parse_time(outbreak_end),
    )
    if explicit_start is not None and explicit_end is not None:
        if explicit_end <= explicit_start or explicit_start < start_dt - timedelta(
            hours=1
        ):
            return None
        return explicit_start, min(explicit_end, end_dt)
    if explicit_start is not None or explicit_end is not None:
        return None
    if (start_dt.hour, start_dt.minute, start_dt.second, start_dt.microsecond) != (
        10,
        0,
        0,
        0,
    ):
        return None
    # 开启日 D 的 10:00 → D+10 日的 04:00（公告显示 D+10 03:59 结束）。
    derived_end = datetime.combine(
        start_dt.date() + timedelta(days=10), datetime.min.time(), tzinfo=_UTC8
    ) + timedelta(hours=4)
    if derived_end <= start_dt:
        return None
    return start_dt, min(derived_end, end_dt)


def _snapshot_status(
    snapshot: Mapping[str, Any] | None, now: datetime | None = None
) -> tuple[str, str]:
    if not isinstance(snapshot, Mapping):
        return "unavailable", "calendar_unavailable"
    if not _bool(snapshot.get("enabled"), False):
        return "disabled", "calendar_disabled"
    expires = _parse_time(snapshot.get("expires_at") or snapshot.get("expiresAt"))
    if expires is not None and now is not None and now >= expires:
        return "stale", "calendar_unavailable"
    status = str(snapshot.get("status") or "unavailable").strip().lower()
    if status != "ready":
        return status or "unavailable", "calendar_unavailable"
    if not isinstance(snapshot.get("activities"), list):
        return "unavailable", "calendar_unavailable"
    return "ready", ""


def decide_activity(
    flows: Mapping[str, Any],
    snapshot: Mapping[str, Any] | None,
    now: datetime,
) -> dict[str, Any]:
    """决定本次账号运行活动流程做什么。

    输出 ``action``：

    * ``skip``：不启动活动流程（带机器可读 ``reason``）；
    * ``run``：只选出一个活动任务，``activityKind``/``stepUid``/``task``。

    这只是前置日历门控。真正支付前仍由 BGI 原生活动识别/预算复核；本函数
    不因日历命中就声称可以安全消耗树脂。
    """

    activity = flows.get("activity") or {}
    if not _bool_enabled(activity.get("enabled"), True):
        return {"action": "skip", "reason": "flow_disabled"}
    now_dt = _parse_time(now)
    if now_dt is None:
        return {"action": "skip", "reason": "clock_invalid"}
    _, status_reason = _snapshot_status(snapshot, now_dt)
    if status_reason:
        return {"action": "skip", "reason": status_reason}
    assert snapshot is not None
    active: set[str] = set()
    diagnostics: list[dict[str, Any]] = []
    for entry in snapshot.get("activities") or []:
        if not isinstance(entry, Mapping):
            continue
        kind = entry.get("kind") or entry.get("activityKind")
        kind = str(kind).strip() if kind else classify_activity(entry.get("name"))
        if kind not in ACTIVITY_ORDER:
            continue
        window = effective_activity_window(
            kind,
            entry.get("start") or entry.get("startTime"),
            entry.get("end") or entry.get("endTime"),
            outbreak_start=entry.get("outbreakStart") or entry.get("outbreak_start"),
            outbreak_end=entry.get("outbreakEnd") or entry.get("outbreak_end"),
        )
        if window is None:
            diagnostics.append(
                {
                    "kind": kind,
                    "name": str(entry.get("name") or ""),
                    "status": _WINDOW_DRIFT,
                }
            )
            continue
        start_dt, end_dt = window
        if start_dt <= now_dt < end_dt:
            active.add(kind)
        diagnostics.append(
            {
                "kind": kind,
                "name": str(entry.get("name") or ""),
                "effectiveStart": start_dt.isoformat(),
                "effectiveEnd": end_dt.isoformat(),
                "status": "active"
                if start_dt <= now_dt < end_dt
                else ("upcoming" if now_dt < start_dt else "ended"),
            }
        )
    if not active:
        reason = (
            "calendar_window_unknown"
            if any(d["status"] == _WINDOW_DRIFT for d in diagnostics)
            and not any(
                d["status"] in ("upcoming", "ended", "active") for d in diagnostics
            )
            else "no_active_activity"
        )
        return {"action": "skip", "reason": reason, "diagnostics": diagnostics}
    if len(active) > 1:
        return {
            "action": "skip",
            "reason": "activity_conflict",
            "candidates": sorted(active),
            "diagnostics": diagnostics,
        }
    kind = next(iter(active))
    task = (activity.get("tasks") or {}).get(kind) or {}
    if not _bool(task.get("enabled"), False):
        return {
            "action": "skip",
            "reason": "task_disabled",
            "activityKind": kind,
            "diagnostics": diagnostics,
        }
    uid = str(task.get("stepUid") or "").strip()
    if not uid:
        return {
            "action": "skip",
            "reason": "not_configured",
            "activityKind": kind,
            "diagnostics": diagnostics,
        }
    return {
        "action": "run",
        "activityKind": kind,
        "activityLabel": ACTIVITY_LABELS[kind],
        "stepUid": uid,
        "task": ACTIVITY_BASE_TYPES[kind],
        "diagnostics": diagnostics,
    }


def activity_execution_capability(
    capabilities: Mapping[str, Any] | None,
) -> tuple[bool, str]:
    """原生严格活动执行器是否可用（由 BGI 能力探测结果提供）。

    默认没有能力：在未确认原生 ResinPlan 严格“仅活动/未知次数不支付”入口前，
    绝不把决策为 run 的请求交给普通 Auto* 任务。这是安全降级，不是遗漏。
    """

    caps = capabilities or {}
    if caps.get("activity_only_resin_plan") is not True:
        return False, "activity_executor_unavailable"
    if caps.get("requires_known_event_claims") is not True:
        return False, "activity_executor_not_strict"
    return True, ""


def build_run_plan(
    flows_cfg: Mapping[str, Any],
    snapshot: Mapping[str, Any] | None = None,
    now: datetime | None = None,
    capabilities: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """把有效配置/日历/能力折成一次账号运行的计划（不触碰进程）。

    每个流程都有明确的 action 和 reason。活动门控命中但原生严格执行器未就绪
    时安全降级为 skip；这不会阻止自由前/日常/自由后流程。此处输出的计划由
    FlowRunner 执行，报告/界面也可以用同一份结果解释“为什么没跑”。
    """

    cfg = validate_flows(flows_cfg)
    now = now or datetime.now(tz=_UTC8)
    if now.tzinfo is None:
        now = now.replace(tzinfo=_UTC8)

    activity = decide_activity(cfg, snapshot, now)
    if activity["action"] == "run":
        ready, reason = activity_execution_capability(capabilities)
        if not ready:
            activity = {
                **activity,
                "action": "skip",
                "reason": reason,
                "plannedActivityKind": activity["activityKind"],
            }
        else:
            activity["engine"] = "native_resin_plan_activity_only"
    daily_steps = plan_daily(cfg)
    daily = (
        {"action": "run", "engine": "native_daily_container", "steps": daily_steps}
        if daily_steps
        else {
            "action": "skip",
            "reason": "flow_disabled"
            if not cfg["daily"]["enabled"]
            else "no_runnable_steps",
        }
    )

    def _free_plan(flow: str) -> dict[str, Any]:
        items = plan_free(cfg, flow)
        if items:
            return {"action": "run", "engine": "mas_execution_layer", "items": items}
        config_key = free_config_key(flow)
        enabled = bool((cfg.get(config_key) or {}).get("enabled"))
        return {
            "action": "skip",
            "reason": "no_runnable_items" if enabled else "flow_disabled",
        }

    free_before = _free_plan(FLOW_FREE_BEFORE)
    free = _free_plan(FLOW_FREE)
    return {
        "version": 1,
        "flows": {
            "activity": activity,
            "free_before": free_before,
            "daily": daily,
            "free": free,
        },
        "normalBgiLaunches": sum(
            1 for f in (activity, free_before, daily, free) if f["action"] == "run"
        ),
    }


# ───────────────────────── 流程结果模型 ─────────────────────────

FLOW_TERMINAL_STATUSES = frozenset(
    {"completed", "partial", "skipped", "failed", "cancelled", "blocked"}
)


def make_flow_result(
    flow: str,
    status: str,
    *,
    attempt_id: str = "",
    engine: str = "",
    launches: int = 0,
    steps: list[dict[str, Any]] | None = None,
    reasons: list[str] | None = None,
    warnings: list[str] | None = None,
    operational_issues: list[str] | None = None,
    resource_possible: bool = False,
) -> dict[str, Any]:
    """构造一个流程结果；运行器只通过这个结构向历史和报告汇报。"""

    if flow not in FLOW_ORDER:
        raise ValueError(f"未知流程：{flow}")
    if status not in FLOW_TERMINAL_STATUSES:
        raise ValueError(f"未知流程状态：{status}")
    if launches < 0:
        raise ValueError("launches 不能为负数")
    return {
        "flow": flow,
        "attempt_id": attempt_id,
        "status": status,
        "engine": engine,
        "launches": launches,
        "steps": deepcopy(steps or []),
        "reasons": list(dict.fromkeys(reasons or [])),
        "warnings": list(dict.fromkeys(warnings or [])),
        "operational_issues": list(dict.fromkeys(operational_issues or [])),
        "resource_possible": bool(resource_possible),
    }


def result_from_plan_skip(flow: str, plan_entry: Mapping[str, Any]) -> dict[str, Any]:
    """把活动/日常/自由计划中的 skip 转成可显示结果，不记失败也不计启动。"""

    if plan_entry.get("action") != "skip":
        raise ValueError("只接受 skip 计划")
    return make_flow_result(
        flow,
        "skipped",
        engine=str(plan_entry.get("engine") or ""),
        reasons=[str(plan_entry.get("reason") or "skipped")],
    )


def aggregate_account_status(results: list[dict[str, Any]]) -> str:
    """由已实际尝试的流程汇合账号状态（跳过不算异常）。"""

    attempted = [r for r in results if r.get("status") not in ("skipped",)]
    if not attempted:
        return "skipped"
    statuses = {r.get("status") for r in attempted}
    if "cancelled" in statuses:
        return "cancelled"
    if statuses <= {"completed"}:
        return "completed"
    if "failed" in statuses or "blocked" in statuses:
        if "completed" in statuses or "partial" in statuses:
            return "partial"
        return "failed"
    if "partial" in statuses:
        return "partial"
    return "failed"


def total_normal_launches(results: list[dict[str, Any]]) -> int:
    return sum(int(r.get("launches") or 0) for r in results)


class FlowRunCancelled(asyncio.CancelledError):
    """真实协程取消（总时限、task.cancel）穿透状态机时携带已完成结果。

    显式用户停止走 ``is_cancelled`` 门控并正常返回 cancelled 汇总；这里的异常只用于
    外层硬取消，必须继续向上传播让 ``asyncio.timeout`` 能转换为 TimeoutError。
    """

    def __init__(self, results: list[dict[str, Any]]):
        super().__init__()
        self.results = results


async def execute_flow_plan(
    plan: Mapping[str, Any],
    runners: Mapping[str, Any],
    *,
    is_cancelled: Any = None,
) -> list[dict[str, Any]]:
    """按活动→自由（日常前）→日常→自由（日常后）顺序执行 FlowRunPlan 的异步状态机。

    ``runners[flow](entry) -> FlowResult`` 由引擎适配器提供。状态机只负责：
    跳过项不调用执行器；每项正常最多一次启动；取消/阻断后剩余流程记 blocked，
    不继续调用；任何执行器异常收敛成 failed 并保留未知资源消耗标记。
    生产适配器应在内部记录详细日志，这里保留 message 供结果/测试。
    """

    results: list[dict[str, Any]] = []
    stopped: str | None = None
    entries = plan.get("flows") or {}
    for flow in FLOW_ORDER:
        entry = entries.get(flow) or {"action": "skip", "reason": "missing_plan"}
        if stopped is not None:
            results.append(
                make_flow_result(
                    flow,
                    "blocked",
                    reasons=[stopped],
                )
            )
            continue
        if is_cancelled is not None and is_cancelled():
            stopped = "cancelled"
            results.append(make_flow_result(flow, "cancelled", reasons=[stopped]))
            continue
        if entry.get("action") != "run":
            results.append(result_from_plan_skip(flow, entry))
            continue
        runner = runners.get(flow)
        if runner is None:
            results.append(
                make_flow_result(
                    flow,
                    "blocked",
                    reasons=["no_flow_runner"],
                    operational_issues=["此流程未注册执行器，已停止且未启动 BGI"],
                )
            )
            stopped = "no_flow_runner"
            continue
        try:
            result = await runner(entry)
        except asyncio.CancelledError:
            results.append(
                make_flow_result(
                    flow, "cancelled", reasons=["cancelled"], resource_possible=True
                )
            )
            # 不能把协程取消当普通结果吞掉：外层 asyncio.timeout 依赖 CancelledError
            # 转换为 TimeoutError，否则总时限会静默变成“用户取消—正常返回”。
            raise FlowRunCancelled(results) from None
        except Exception as exc:  # 适配器应自行清理；状态机仍继续隔离后续流程
            results.append(
                make_flow_result(
                    flow,
                    "failed",
                    reasons=["runner_exception"],
                    operational_issues=[f"{type(exc).__name__}: {exc}"],
                    resource_possible=True,
                )
            )
            continue
        if not isinstance(result, Mapping) or result.get("flow") != flow:
            results.append(
                make_flow_result(
                    flow,
                    "failed",
                    reasons=["runner_result_invalid"],
                    resource_possible=True,
                )
            )
            continue
        normalized = make_flow_result(
            flow,
            str(result.get("status") or "failed"),
            attempt_id=str(result.get("attempt_id") or ""),
            engine=str(result.get("engine") or ""),
            launches=int(result.get("launches") or 0),
            steps=list(result.get("steps") or []),
            reasons=list(result.get("reasons") or []),
            warnings=list(result.get("warnings") or []),
            operational_issues=list(result.get("operational_issues") or []),
            resource_possible=bool(result.get("resource_possible", False)),
        )
        results.append(normalized)
        if normalized["status"] in ("cancelled", "blocked"):
            stopped = normalized["status"]
    return results
