"""三流程 v2 的真实运行事务（物化 / 清理回执 / 纯选择器）。

本模块不启动 BetterGI，也不持有 AutoProxy 的进程状态；它只把「这一次流程
要写哪些运行时文件、owner 权威配置如何只读使用、结束后如何精确恢复」做成
可离线单测的事务，供 ``AutoProxy`` 的 v2 分支调用：

* 日常：从 v2 ``daily`` + Plan 选出体力步骤 → 生成执行层段 → 一次原生
  ``startOneDragon`` 容器（树脂/邮件/壶/每日奖励 + 嵌入的体力组）；
* 自由：从 v2 ``free`` 只生成非内置自定义段 → 一次 ``--startGroups``；
* 每流程一个回执，``finally`` 恢复槽位/旁路标记/物化组/全局 config.json 叶子。

永久不变量：只读 owner 副本（``data/{script}/{owner}/OneDragon/MAS独立配置.json``），
绝不把运行时槽位或被 BGI 裁剪后的内容写回 owner。回执只比对 owner 文件摘要
（物化后一旦变化就报错），不会把它纳入清理恢复，避免覆盖用户运行期间的编辑。
"""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from auto_mas_core.host.utils import get_logger

from . import flow_runtime, flows, one_dragon, one_dragon_bridge
from .flow_materializer import materialize_daily_slot
from .one_dragon_plan import resolve_base_name

logger = get_logger("BetterGI 三流程运行器")

# 沿用既有报告解析器认识的 phase 名：日常容器日志里既有原生一条龙进度，
# 也有嵌入 MAS 体力组的 MAS_STEP_* 标记；自由流程是纯执行层自定义组。
DAILY_PHASE = "一条龙"
FREE_PHASE = "执行层"

# 自由流程允许执行层直连的非内置种类；旧 ``custom`` 与 scriptgroup 同义承载。
FREE_EXEC_KINDS = frozenset({"custom", "scriptgroup", "js", "pathing", "keymouse"})


def _sha256_file(path: Path | None) -> str:
    if path is None:
        return ""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


@dataclass
class RuntimeReceipt:
    """一次流程物化的文件/全局叶子快照，清理可重复调用且幂等。"""

    root: Path
    files_before: dict[Path, bytes | None]
    globals_before: dict[tuple[str, ...], tuple[bool, Any]] | None = None
    owner_cache_path: Path | None = None
    owner_cache_sha_before: str = ""
    cleaned: bool = False

    def owner_cache_unchanged(self) -> bool:
        if self.owner_cache_path is None:
            return True
        return _sha256_file(self.owner_cache_path) == self.owner_cache_sha_before

    def cleanup(self) -> list[str]:
        """恢复全部快照文件与全局叶子；返回清理错误（不抛出、不掩盖原异常）。"""

        if self.cleaned:
            return []
        errors: list[str] = []
        for path, data in self.files_before.items():
            try:
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
            except OSError as exc:
                errors.append(f"恢复运行时文件失败 {path}: {exc}")
        if self.globals_before is not None:
            try:
                one_dragon.restore_global_battle_config(self.root, self.globals_before)
            except Exception as exc:  # noqa: BLE001 - 清理必须尝试完所有文件
                errors.append(f"恢复全局 config.json 叶子失败: {exc}")
        for error in errors:
            logger.warning(error)
        # 清理未完全确认时不可标记为已清理：调用方需保留回执阻断后续物化，并在
        # 保证 BGI 已退出后重试。全部成功才幂等短路后续 cleanup。
        self.cleaned = not errors
        return errors

    def __enter__(self) -> "RuntimeReceipt":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.cleanup()
        return False


def _begin_receipt(
    root: Path,
    paths: Sequence[Path],
    *,
    globals_before: dict[tuple[str, ...], tuple[bool, Any]] | None = None,
    owner_cache_path: Path | None = None,
) -> RuntimeReceipt:
    files_before: dict[Path, bytes | None] = {}
    for raw in paths:
        path = Path(raw)
        if path in files_before:
            continue
        files_before[path] = path.read_bytes() if path.is_file() else None
    return RuntimeReceipt(
        root=Path(root),
        files_before=files_before,
        globals_before=globals_before,
        owner_cache_path=owner_cache_path,
        owner_cache_sha_before=_sha256_file(owner_cache_path),
    )


@dataclass
class DailyRun:
    receipt: RuntimeReceipt
    slot: str
    tasks: list[str]
    task_descriptors: list[dict[str, str]]
    task_order: list[str]
    created_groups: list[Path]

    def cleanup(self) -> list[str]:
        return self.receipt.cleanup()


@dataclass
class FreeRun:
    receipt: RuntimeReceipt
    created_groups: list[Path]

    @property
    def group_names(self) -> list[str]:
        return [path.stem for path in self.created_groups]

    def cleanup(self) -> list[str]:
        return self.receipt.cleanup()


# ───────────────────────── 纯选择器（v2 是唯一真相源） ─────────────────────────


def select_daily_stamina_steps(
    flow_config: Mapping[str, Any], plan_steps: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """按 v2 体力作战顺序/开关，用 uid 从 Plan 取实例设置，返回运行期步骤副本。

    不读取旧 ``queue/groups/plan`` 的启停与顺序；Plan 只提供实例设置。
    行开关是唯一真相：v2 启用则运行期 ``enabled=True``，v2 关闭则完全不出现在结果里。
    引用缺失或类型不匹配 fail-closed，绝不静默丢步。
    """

    daily = (flow_config or {}).get("daily") or {}
    by_uid: dict[str, Mapping[str, Any]] = {}
    for raw in plan_steps or []:
        if isinstance(raw, Mapping):
            uid = str(raw.get("uid") or "").strip()
            if uid and uid not in by_uid:
                by_uid[uid] = raw
    out: list[dict[str, Any]] = []
    for item in daily.get("staminaOrder") or []:
        if not isinstance(item, Mapping) or item.get("enabled") is False:
            continue
        kind = str(item.get("type") or "")
        uid = str(item.get("uid") or "").strip()
        if kind not in flows.COMBAT_TYPES or not uid:
            raise ValueError(f"体力作战项无效：{kind or '空'} ({uid or '缺少 uid'})")
        step = by_uid.get(uid)
        if step is None:
            raise ValueError(f"体力作战实例在 Plan 中不存在：{kind} ({uid})")
        base = resolve_base_name(str(step.get("name") or ""))
        if base != kind:
            raise ValueError(
                f"体力作战实例类型不匹配：{kind} ({uid}) 指向的 Plan 步骤是 {step.get('name')}"
            )
        runtime = copy.deepcopy(dict(step))
        runtime["uid"] = uid
        runtime["enabled"] = True
        out.append(runtime)
    return out


def daily_stamina_queue(steps: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """把已选出的体力 Plan 步骤转成 ``build_execution_segments`` 需要的运行时队列。"""

    return [
        {
            "kind": "builtin",
            "name": str(step.get("name") or ""),
            "enabled": True,
            "planUid": str(step.get("uid") or ""),
        }
        for step in steps or []
        if isinstance(step, Mapping) and step.get("name")
    ]


def free_queue_plan(
    flow_config: Mapping[str, Any],
    flow: str = flows.FLOW_FREE,
    *,
    now: datetime | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """把一段自由流程拆成本次可运行行与因运行日跳过项。

    只对 ``custom`` / ``scriptgroup`` 条目应用组级运行日；缺省为每天，显式空数组
    表示每天都不运行。JS、路径、录制等独立项保持原行为。同一批只取一次游戏日，
    两段自由流程分别调用本函数，因此各自在启动前重新判断。
    """

    weekday = flow_runtime.game_weekday(now)
    rows: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for item in flows.plan_free(flow_config, flow=flow):
        kind = str(item.get("kind") or "custom")
        if kind in flows.FREE_GROUP_KINDS:
            days = item.get("runWeekdays", flows.ALL_WEEKDAYS)
            if weekday not in days:
                skipped.append(item)
                continue
        row: dict[str, Any] = {
            "kind": kind,
            "name": str(item.get("name") or ""),
            "enabled": True,
        }
        for key in ("step", "uid", "planUid", "displayName", "suffix"):
            value = item.get(key)
            if value not in (None, ""):
                row[key] = copy.deepcopy(value)
        rows.append(row)
    return rows, skipped


def free_queue(
    flow_config: Mapping[str, Any],
    flow: str = flows.FLOW_FREE,
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """从 v2 的 ``free``（日常后）或 ``freeBefore``（日常前）生成本次执行层队列行。

    仅包含已启用、非内置且当前游戏日允许运行的项。``step`` 使用
    ``flows.plan_free`` 规范化的实例名：日常前恒为独立键，旧 free 保持既有实例键；
    物化时据此定位各自的 owner 副本。
    """

    return free_queue_plan(flow_config, flow, now=now)[0]


def daily_orders_from_steps(
    daily_steps: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """把 ``flows.plan_daily`` 的有序步骤折成物化器 orders（固定外层顺序）。"""

    before = any(
        step.get("kind") == "resin" and step.get("position") == "before_stamina"
        for step in daily_steps or []
    )
    normal = any(
        step.get("kind") == "resin" and step.get("position") == "after_stamina"
        for step in daily_steps or []
    )
    rewards: list[str] = []
    for step in daily_steps or []:
        if step.get("kind") != "reward":
            continue
        key = str(step.get("reward") or "")
        name = flows.DAILY_REWARD_NAMES.get(key)
        if not name:
            raise ValueError(f"未知日常奖励步骤：{key or '空'}")
        rewards.append(name)
    return {
        "before_resin": bool(before),
        "stamina_groups": [],
        "normal_resin": bool(normal),
        "rewards": rewards,
    }


def native_task_names_from_orders(orders: Mapping[str, Any]) -> list[str]:
    """原生容器内需要定义的内置任务名（唯一、按计划首次出现顺序）。"""

    names: list[str] = []
    if orders.get("before_resin"):
        names.append("合成树脂")
    if orders.get("normal_resin"):
        names.append("合成树脂")
    names.extend(str(name) for name in orders.get("rewards") or [])
    return list(dict.fromkeys(names))


# ───────────────────────── 事务性物化 ─────────────────────────


def prepare_daily_run(
    root: Path,
    *,
    script_id: str,
    user_id: str,
    owner: str,
    daily_steps: Sequence[Mapping[str, Any]],
    stamina_segments: Sequence[Mapping[str, Any]] | None = None,
    native_settings: Mapping[str, Any] | None = None,
    party_name: str = "",
    daily_reward_party_name: str = "",
    auto_boss_strategy_name: str = "",
    drop_statistics_enabled: bool = False,
    apply_globals: bool = True,
) -> DailyRun:
    """一次事务完成日常容器物化：全局叶子 → 原生槽位 → 体力组 → 校验 owner。

    返回的 ``DailyRun.receipt.cleanup()`` 会恢复槽位/旁路标记/物化组与全局
    config.json 叶子。任何一步失败都会立刻清理后重新抛出。
    """

    root = Path(root)
    orders = daily_orders_from_steps(daily_steps)
    native_names = native_task_names_from_orders(orders)
    native_queue = [
        {"kind": "builtin", "name": name, "enabled": True} for name in native_names
    ]
    segments = [dict(segment) for segment in (stamina_segments or [])]
    slot_paths = one_dragon.runtime_slot_paths(root, script_id)
    group_paths = one_dragon_bridge.execution_group_paths(root, user_id, len(segments))
    owner_cache_path = one_dragon.per_owner_one_dragon_path(
        script_id, owner or user_id, one_dragon.launch_slot_name()
    )
    globals_before = (
        one_dragon.snapshot_global_battle_config(root) if apply_globals else None
    )
    receipt = _begin_receipt(
        root,
        [
            slot_paths["slot"],
            slot_paths["owner"],
            slot_paths["backup"],
            *group_paths,
        ],
        globals_before=globals_before,
        owner_cache_path=owner_cache_path,
    )
    try:
        if apply_globals:
            one_dragon.apply_global_battle_team(root, party_name)
            one_dragon.apply_global_battle_strategy(root, auto_boss_strategy_name)
            one_dragon.apply_user_global_stygian_settings(
                root, script_id, user_id, owner=owner
            )
            one_dragon.apply_user_global_domain_settings(
                root, script_id, user_id, owner=owner
            )
            if drop_statistics_enabled:
                one_dragon.apply_global_reward_recognition(root)
        result = materialize_daily_slot(
            root,
            script_id=script_id,
            user_id=user_id,
            owner=owner,
            native_groups=native_names,
            queue=native_queue,
            orders=orders,
            party_name=party_name,
            daily_reward_party_name=daily_reward_party_name,
            auto_boss_strategy_name=auto_boss_strategy_name,
            stamina_segments=segments,
            settings=native_settings,
        )
        if not receipt.owner_cache_unchanged():
            raise RuntimeError("日常物化意外改写了 owner 缓存 MAS独立配置.json")
    except BaseException:
        receipt.cleanup()
        raise
    return DailyRun(
        receipt=receipt,
        slot=str(result["slot"]),
        tasks=[str(name) for name in result.get("tasks") or []],
        task_descriptors=[
            dict(descriptor) for descriptor in result.get("taskDescriptors") or []
        ],
        task_order=[str(uid) for uid in result.get("taskOrder") or []],
        created_groups=[Path(path) for path in result.get("createdGroups") or []],
    )


def write_free_run(
    root: Path, user_id: str, segments: Sequence[Mapping[str, Any]]
) -> FreeRun:
    """一次事务写入自由流程执行层组；失败时恢复既有文件后重新抛出。"""

    root = Path(root)
    paths = one_dragon_bridge.execution_group_paths(root, user_id, len(segments))
    receipt = _begin_receipt(root, paths)
    try:
        created = one_dragon_bridge.write_execution_groups(
            root, user_id, [dict(segment) for segment in segments]
        )
        if len(created) != len(segments):
            raise RuntimeError("自由流程序列化段数与写入配置组数量不一致")
    except BaseException:
        receipt.cleanup()
        raise
    return FreeRun(receipt=receipt, created_groups=[Path(path) for path in created])


__all__ = [
    "DAILY_PHASE",
    "FREE_PHASE",
    "FREE_EXEC_KINDS",
    "RuntimeReceipt",
    "DailyRun",
    "FreeRun",
    "select_daily_stamina_steps",
    "daily_stamina_queue",
    "free_queue",
    "daily_orders_from_steps",
    "native_task_names_from_orders",
    "prepare_daily_run",
    "write_free_run",
]
