"""三流程日常容器的独立物化组件（P2）。

只从只读种子生成运行配置，禁止把中间结果回写账号 owner 缓存。
本模块不启动 BGI；P0 实机验证通过前不由生产 AutoProxy 调用。
"""

from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class DailyContainerPlan:
    """与 BGI 无关的容器任务顺序；原生名称和合成分组名分开表述。"""

    items: tuple[tuple[str, str], ...]
    before_resin: bool

    def names(self) -> list[str]:
        return [name for _, name in self.items]


def build_daily_plan(orders: Mapping[str, Any]) -> DailyContainerPlan:
    """严格按 R1 生成一次原生容器中的任务顺序。"""
    items: list[tuple[str, str]] = []
    if orders.get("before_resin"):
        items.append(("native", "合成树脂"))
    for group in orders.get("stamina_groups") or []:
        items.append(("custom", str(group)))
    if orders.get("normal_resin"):
        items.append(("native", "合成树脂"))
    for name in orders.get("rewards") or []:
        items.append(("native", str(name)))
    return DailyContainerPlan(tuple(items), bool(orders.get("before_resin")))


def inject_into_slot(
    slot: Mapping[str, Any], plan: DailyContainerPlan
) -> dict[str, Any]:
    """把计划写入一份独立原生槽位副本；不改入参、不触碰任何文件。"""
    config = copy.deepcopy(dict(slot))
    defs = config.get("TaskDefinitions")
    if not isinstance(defs, dict):
        raise ValueError("原生槽位缺少 TaskDefinitions")
    existing = {name: uid for uid, name in reversed(list(defs.items()))}
    order: list[str] = []
    enabled: dict[str, bool] = {}
    resin_used = False
    for kind, name in plan.items:
        if kind == "native":
            uid = existing.get(name)
            if name == "合成树脂" and resin_used:
                uid = None
            if uid is not None:
                if uid in order:
                    uid = None
            if uid is None:
                uid = str(uuid.uuid4())
                defs[uid] = name
            if name == "合成树脂":
                resin_used = True
        else:
            uid = str(uuid.uuid4())
            defs[uid] = name
        order.append(uid)
        enabled[uid] = True
    config["TaskOrder"] = order
    config["TaskEnabledList"] = enabled
    config["Name"] = config.get("Name") or "MAS独立配置"
    # BGI 的 NextTaskId 是“从此任务 Id 开始执行”的字符串任务 Id（见 0.68
    # OneDragonFlowConfig / OneDragonTask.SkipToStartTask），不是数字序号。
    # 运行时容器必须从头按 TaskOrder 执行，写数字只会触发“未找到标记的任务”告警。
    config["NextTaskId"] = ""
    # 三流程由 MAS 自己管理游戏生命周期；原生容器绝不能顺手关闭游戏/软件。
    config["CompletionAction"] = "无"
    return config


def materialize_daily_slot(
    root_path: Any,
    *,
    script_id: str,
    user_id: str,
    owner: str,
    native_groups: list[str],
    queue: list[dict[str, Any]],
    orders: Mapping[str, Any],
    party_name: str = "",
    daily_reward_party_name: str = "",
    auto_boss_strategy_name: str = "",
    stamina_segments: list[dict[str, Any]] | None = None,
    settings: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """只读种子物化原生日常槽位，再插入独立容器计划。

    返回本次运行诊断（槽位名、任务顺序）。不读取或回写账号 owner 的
    ``MAS独立配置`` 缓存；只写 BGI 运行时槽位，由现有清理流程恢复。
    该入口仍须由隔离 P0 验证后才能接入生产 AutoProxy。
    """
    from . import one_dragon

    seed = one_dragon.load_seed_template()
    if not isinstance(seed, dict) or not seed:
        raise RuntimeError("无法读取只读原生种子模板")
    # 原生右栏设置（合成树脂国家/保留数、尘歌壶购买、每日奖励队伍等）仍以只读
    # owner 副本为权威源；只拷贝白名单设置叶子，绝不把任务列表/启用表带进种子。
    if settings:
        allowed = one_dragon._ONE_DRAGON_SETTING_SET
        for key, value in settings.items():
            if key in allowed:
                seed[key] = copy.deepcopy(value)
    seed["CompletionAction"] = "无"
    # 原生容器只负责树脂和领奖；战斗体力由独立 MAS 组在 TaskOrder 中承载。
    native_names = {"合成树脂", "领取邮件", "领取尘歌壶奖励", "领取每日奖励"}
    native_queue = [
        r for r in queue if r.get("kind") == "builtin" and r.get("name") in native_names
    ]
    one_dragon.write_user_one_dragon(
        root_path,
        script_id,
        user_id,
        [g for g in native_groups if g in native_names],
        daily_reward_party_name=daily_reward_party_name,
        party_name=party_name,
        auto_boss_strategy_name=auto_boss_strategy_name,
        custom_groups=[],
        manage_custom_groups=False,
        queue=native_queue,
        exclude_task_names=[],
        materialize_custom_groups=False,
        owner=owner,
        seed_config=seed,
        persist_owner=False,
    )
    slot_name = one_dragon.launch_slot_name()
    native_slot = one_dragon.load_one_dragon(root_path, slot_name)
    created_groups: list[str] = []
    effective_orders = dict(orders)
    if stamina_segments:
        from . import one_dragon_bridge

        paths = one_dragon_bridge.write_execution_groups(
            root_path, user_id, stamina_segments
        )
        created_groups = [str(p) for p in paths]
        # 同一物化事务中实际生成的组名覆盖调用方预填的名称，避免两处漂移。
        effective_orders["stamina_groups"] = [p.stem for p in paths]
    plan = build_daily_plan(effective_orders)
    container = inject_into_slot(native_slot, plan)
    one_dragon.write_one_dragon(root_path, slot_name, container)
    task_descriptors: list[dict[str, str]] = []
    seen: dict[str, int] = {}
    for kind, name in plan.items:
        role = "native" if kind == "native" else "embedded_group"
        identity = f"{role}:{name}"
        seen[identity] = seen.get(identity, 0) + 1
        descriptor = {
            "kind": role,
            "name": name,
            "display_name": name if role == "native" else "日常体力作战",
            "key": f"{identity}:{seen[identity]}",
        }
        task_descriptors.append(descriptor)
    return {
        "slot": slot_name,
        "tasks": plan.names(),
        "taskDescriptors": task_descriptors,
        "taskOrder": list(container["TaskOrder"]),
        "createdGroups": created_groups,
    }
