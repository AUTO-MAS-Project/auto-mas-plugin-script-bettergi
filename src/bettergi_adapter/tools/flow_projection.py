"""把已保存的 v2 三流程投影成旧 BetterGI 运行器可消费的本次运行视图。

仅用于生产 AutoProxy 的过渡桥：不再从持久化的旧 queue/groups/plan 决定跑什么。
返回的投影只存在于内存，不修改用户保存的旧字段，也不提供任何旧队列编辑入口。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from . import flows as flow_model


@dataclass(frozen=True)
class RuntimeProjection:
    fields: Any
    warnings: list[str]
    activity_skipped: list[str]


class _ProjectedFields:
    def __init__(self, base: Any, overrides: Mapping[str, Any]):
        self._base = base
        self._overrides = dict(overrides)

    def __getattr__(self, name: str) -> Any:
        if name in self._overrides:
            return self._overrides[name]
        return getattr(self._base, name)


def _load_steps(plan_raw: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    import json

    raw = json.loads(plan_raw) if isinstance(plan_raw, str) and plan_raw.strip() else {}
    if not isinstance(raw, dict):
        raw = {}
    steps = raw.get("steps")
    if not isinstance(steps, list):
        steps = []
    return raw, [dict(s) for s in steps if isinstance(s, dict)]


def project_runtime_fields(od_fields: Any) -> RuntimeProjection | None:
    """v2 存在时只从新流程投影；尚未迁移的旧账号仍由一次性迁移兜底。"""

    import json

    if int(getattr(od_fields, "flow_version", 0) or 0) < flow_model.FLOW_SCHEMA_VERSION:
        return None
    try:
        cfg = flow_model.validate_flows(getattr(od_fields, "flows", ""))
    except (ValueError, TypeError):
        # 配置损坏时绝不退回旧队列：抛出明确错误，让运行在启动任何进程前中止。
        raise ValueError("三流程配置无效，已中止运行；不会再使用旧队列")
    queue: list[dict[str, Any]] = []
    warnings: list[str] = []
    activity = [k for k, t in cfg["activity"]["tasks"].items() if t["enabled"]]
    if cfg["activity"]["enabled"] and activity:
        # 严格活动执行器尚未交付：禁止把这些任务误映射成普通战斗。
        warnings.append("活动流程启用任务保持安全跳过（原生严格活动执行器未就绪）")
    if cfg["daily"]["enabled"]:
        daily = cfg["daily"]
        stamina = [x for x in daily["staminaOrder"] if x["enabled"]]
        resin = daily["resin"]
        if resin["beforeStaminaEnabled"] and stamina:
            # 运行时当前只能分阶段跑“执行层 → 原生”；在接入前置原生阶段前，
            # 宁可明确不执行，也不把战前合成错误挪到战斗之后。
            warnings.append("战前合成树脂已启用，但当前运行器尚不支持在作战前单独执行原生任务；本次跳过该前置步骤")
        for item in stamina:
            queue.append({"kind": "builtin", "name": item["type"], "uid": item.get("uid"), "planUid": item["uid"], "enabled": True})
        if resin["enabled"]:
            queue.append({"kind": "builtin", "name": "合成树脂", "uid": "daily-resin"})
        for key in flow_model.DAILY_REWARD_ORDER:
            if daily["rewards"][key]:
                queue.append({"kind": "builtin", "name": flow_model.DAILY_REWARD_NAMES[key], "uid": f"daily-{key}"})
    if cfg["free"]["enabled"]:
        for item in cfg["free"]["items"]:
            if item.get("enabled", True):
                queue.append(dict(item))
    builtin_groups: list[str] = []
    for row in queue:
        if row.get("kind") == "builtin" and row.get("name") not in builtin_groups:
            builtin_groups.append(row["name"])
    custom = [item for item in cfg["free"]["items"] if cfg["free"]["enabled"] and item.get("enabled", True) and item.get("kind") in ("custom", "scriptgroup")]
    raw_plan, steps = _load_steps(getattr(od_fields, "plan", ""))
    by_uid = {str(s.get("uid")): s for s in steps}
    projected_steps: list[dict[str, Any]] = []
    for item in cfg["daily"]["staminaOrder"]:
        source = by_uid.get(item["uid"])
        if source is None or not str(source.get("name", "")).startswith(item["type"]):
            raise ValueError(f"体力作战实例缺少 Plan 配置：{item['type']}")
        step = json.loads(json.dumps(source, ensure_ascii=False))
        step["enabled"] = bool(item["enabled"])
        projected_steps.append(step)
    plan = {"version": raw_plan.get("version", 1), "steps": projected_steps}
    overrides = {
        "queue": json.dumps(queue, ensure_ascii=False),
        "groups": builtin_groups,
        "if_use_custom_groups": bool(cfg["free"]["enabled"] and cfg["free"]["items"]),
        "custom_groups": json.dumps([{"name": x["name"], "enabled": True} for x in custom], ensure_ascii=False),
        "plan": json.dumps(plan, ensure_ascii=False),
        "use_execution_layer": True,
    }
    return RuntimeProjection(_ProjectedFields(od_fields, overrides), warnings, activity)
