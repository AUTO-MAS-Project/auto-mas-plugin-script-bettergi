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


def inject_into_slot(slot: Mapping[str, Any], plan: DailyContainerPlan) -> dict[str, Any]:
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
    try:
        config["NextTaskId"] = max(int(config.get("NextTaskId") or 0), 0) + len(order)
    except (TypeError, ValueError):
        pass
    return config
