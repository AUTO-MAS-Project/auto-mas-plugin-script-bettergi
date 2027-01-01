#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team
#
#   This file is part of AUTO-MAS.
#
#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as
#   published by the Free Software Foundation, either version 3 of the
#   License, or (at your option) any later version.

"""大地图路线任务（锄大地）的归类、聚合与文字播报。

分类围绕真实路线文件而非队列显示名：元数据、标准目录布局与受控词表按
固定优先级给出互斥类别。每次路线尝试只进入一个类别；没有可靠证据时归
“未分类”，不根据显示名或文件名猜测材料。
"""

from __future__ import annotations

import json
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

ROUTE_REPORT_MODES: tuple[str, ...] = ("跟随通用", "无", "简洁", "详细")
DEFAULT_ROUTE_REPORT_MODE = "跟随通用"

_AGGREGATE_EXACT = frozenset({"综合", "合集", "多材料", "全材料", "综合材料"})
_PLACEHOLDER_MATERIALS = frozenset(
    {"-", "—", "未知", "无", "无材料", "待补充", "暂无", "null", "none", "n/a"}
)
_QUOTE_PAIRS = (
    ("「", "」"),
    ("『", "』"),
    ("【", "】"),
    ('"', '"'),
    ("“", "”"),
    ("'", "'"),
)


@dataclass(frozen=True)
class RouteCategory:
    """互斥的路线分组结果；key 用于聚合，label 用于展示。"""

    key: str
    label: str
    source: str
    eligible: bool = True


def normalize_component(value: Any) -> str:
    """NFC、去首尾空白及成对外层引号、折叠内部空白。"""

    text = unicodedata.normalize("NFC", str(value or "")).strip()
    while len(text) > 2:
        for left, right in _QUOTE_PAIRS:
            if text.startswith(left) and text.endswith(right):
                text = text[len(left) : len(text) - len(right)].strip()
                break
        else:
            break
    return " ".join(text.split())


class MaterialLexicon:
    """版本化的受控材料词表，规范名与目录别名都映射到规范展示名。"""

    def __init__(self, entries: Iterable[Mapping[str, Any]]) -> None:
        self._by_name: dict[str, str] = {}
        for entry in entries:
            name = normalize_component(entry.get("name"))
            if not name:
                continue
            self._by_name[name.casefold()] = name
            for alias in entry.get("aliases") or ():
                cleaned = normalize_component(alias)
                if cleaned:
                    self._by_name.setdefault(cleaned.casefold(), name)

    def canonical(self, value: Any) -> str | None:
        cleaned = normalize_component(value)
        return self._by_name.get(cleaned.casefold()) if cleaned else None


@lru_cache(maxsize=1)
def default_lexicon() -> MaterialLexicon:
    path = Path(__file__).resolve().parents[1] / "resources" / "pathing_materials.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return MaterialLexicon(data.get("materials") or ())


def _material(name: str, source: str) -> RouteCategory:
    cleaned = normalize_component(name)
    return RouteCategory(
        key=f"material:{cleaned.casefold()}", label=cleaned, source=source
    )


def _bucket(
    key: str, label: str, source: str, *, eligible: bool = True
) -> RouteCategory:
    return RouteCategory(
        key=f"bucket:{key}", label=label, source=source, eligible=eligible
    )


def _multiple(names: list[str], source: str) -> RouteCategory:
    ordered = sorted(names, key=str.casefold)
    joined = "|".join(name.casefold() for name in ordered)
    return RouteCategory(
        key=f"bucket:multi:{joined}",
        label=f"多材料（{'、'.join(ordered)}）",
        source=source,
    )


def _is_aggregate_dir(name: str) -> bool:
    return name in _AGGREGATE_EXACT or "一条龙" in name


def _route_parts(route_rel: str | Path | None) -> list[str]:
    if route_rel is None:
        return []
    raw = str(route_rel).replace("\\", "/").strip("/")
    parts = []
    for part in raw.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            return []
        cleaned = normalize_component(part)
        if cleaned:
            parts.append(cleaned)
    return parts


def normalize_route_key(route_rel: str | Path | None) -> str:
    return "/".join(_route_parts(route_rel)).casefold()


def _declared_materials(
    metadata: Mapping[str, Any] | None, lexicon: MaterialLexicon
) -> list[str]:
    info = metadata.get("info") if isinstance(metadata, Mapping) else None
    items = info.get("items") if isinstance(info, Mapping) else None
    found: dict[str, str] = {}
    for item in items if isinstance(items, list) else ():
        if not isinstance(item, Mapping):
            continue
        cleaned = normalize_component(item.get("material"))
        if not cleaned or cleaned.casefold() in _PLACEHOLDER_MATERIALS:
            continue
        canonical = lexicon.canonical(cleaned) or cleaned
        found.setdefault(canonical.casefold(), canonical)
    return list(found.values())


def _manual_category(label: str, *, lexicon: MaterialLexicon) -> RouteCategory | None:
    cleaned = normalize_component(label)
    if not cleaned:
        return None
    if cleaned == "非资源路线":
        return _bucket("non_resource", cleaned, "manual", eligible=False)
    if cleaned == "战斗锄地":
        return _bucket("combat", cleaned, "manual")
    if cleaned == "多材料/综合":
        return _bucket("multi", cleaned, "manual")
    if cleaned == "未分类":
        return _bucket("unclassified", cleaned, "manual")
    return _material(lexicon.canonical(cleaned) or cleaned, "manual")


def _layout_category(
    dirs: list[str], *, lexicon: MaterialLexicon
) -> RouteCategory | None:
    if not dirs:
        return None
    top = dirs[0]
    if top == "地方特产":
        if len(dirs) < 3:
            return None
        candidate = dirs[2]
        if "@" in candidate:
            return None
        if _is_aggregate_dir(candidate):
            return _bucket("multi", "多材料/综合", "layout")
        canonical = lexicon.canonical(candidate)
        return _material(canonical, "layout") if canonical else None
    if top in ("食材与炼金", "矿物"):
        if len(dirs) < 2:
            return None
        candidate = dirs[1]
        if "@" in candidate:
            return None
        if _is_aggregate_dir(candidate):
            return _bucket("multi", "多材料/综合", "layout")
        canonical = lexicon.canonical(candidate)
        return _material(canonical, "layout") if canonical else None
    if top in ("敌人与魔物", "锄地专区"):
        return _bucket("combat", "战斗锄地", "layout")
    if top == "其他" and len(dirs) >= 2:
        if dirs[1] == "提瓦特钓鱼指南":
            return _bucket("fishing", "钓鱼", "layout")
        if dirs[1] == "木材伐木点":
            return _bucket("wood", "木材", "layout")
        if dirs[1] == "成就":
            return _bucket("non_resource", "非资源路线", "layout", eligible=False)
    return None


def _lexicon_category(
    dirs: list[str], *, lexicon: MaterialLexicon
) -> RouteCategory | None:
    found: dict[str, str] = {}
    for part in dirs:
        base = normalize_component(part.split("@", 1)[0])
        canonical = lexicon.canonical(base)
        if canonical:
            found.setdefault(canonical.casefold(), canonical)
    names = list(found.values())
    if len(names) == 1:
        return _material(names[0], "lexicon")
    if len(names) > 1:
        return _multiple(names, "lexicon")
    return None


def classify_route(
    route_rel: str | Path | None,
    *,
    metadata: Mapping[str, Any] | None = None,
    overrides: Mapping[str, str] | None = None,
    lexicon: MaterialLexicon | None = None,
) -> RouteCategory:
    """按“用户映射 → 元数据 → 标准布局 → 词表 → 原生类型 → 未分类”归类。"""

    lexicon = lexicon or default_lexicon()
    parts = _route_parts(route_rel)
    route_key = "/".join(parts).casefold()
    if parts and overrides:
        for raw_key, raw_label in overrides.items():
            if normalize_route_key(raw_key) == route_key:
                category = _manual_category(str(raw_label), lexicon=lexicon)
                if category is not None:
                    return category

    declared = _declared_materials(metadata, lexicon)
    if len(declared) == 1:
        return _material(declared[0], "metadata")
    if len(declared) > 1:
        return _multiple(declared, "metadata")

    dirs = parts[:-1] if parts else []
    category = _layout_category(dirs, lexicon=lexicon)
    if category is not None:
        return category
    category = _lexicon_category(dirs, lexicon=lexicon)
    if category is not None:
        return category

    info = metadata.get("info") if isinstance(metadata, Mapping) else None
    farming = metadata.get("farming_info") if isinstance(metadata, Mapping) else None
    native_farming = (
        isinstance(info, Mapping)
        and str(info.get("type") or "").casefold() == "farming"
    )
    counts_fights = isinstance(farming, Mapping) and (
        farming.get("allow_farming_count") is True
    )
    if native_farming or counts_fights:
        return _bucket("combat", "战斗锄地", "native_type")
    return _bucket("unclassified", "未分类", "unknown")


class RouteCatalog:
    """本次运行相关 ScriptGroup 中的 Pathing 项目 → 路线相对路径目录。

    BGI 项目日志只打印项目名，不含目录；同名路线可能位于不同目录。目录按
    组文件与项目顺序登记，解析同名项目时按出现顺序轮转，唯一名称直接命中。
    """

    def __init__(
        self,
        group_files: Iterable[str | Path] = (),
        *,
        root: str | Path | None = None,
    ) -> None:
        self.root = Path(root) if root is not None else None
        by_name: dict[str, list[str]] = defaultdict(list)
        for group_file in group_files:
            try:
                group = json.loads(Path(group_file).read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                continue
            for project in group.get("projects") or ():
                if not isinstance(project, Mapping):
                    continue
                if str(project.get("type") or "").casefold() != "pathing":
                    continue
                name = str(project.get("name") or "").strip()
                if not name:
                    continue
                folder = str(project.get("folderName") or "").replace("\\", "/")
                rel = f"{folder.strip('/')}/{name}" if folder.strip("/") else name
                key = normalize_route_key(rel)
                if key and key not in {
                    normalize_route_key(existing) for existing in by_name[name]
                }:
                    by_name[name].append(rel)
        self._by_name = dict(by_name)
        self._used: dict[str, int] = defaultdict(int)
        self._metadata: dict[str, dict[str, Any]] = {}

    def resolve(self, project_name: str) -> str | None:
        candidates = self._by_name.get(project_name) or ()
        if not candidates:
            return None
        index = self._used[project_name]
        self._used[project_name] = index + 1
        return candidates[index % len(candidates)]

    def reset_resolution(self) -> None:
        """新一轮重试从同名项目登记顺序的第一项重新解析。"""

        self._used.clear()

    def metadata(self, route_rel: str | None) -> dict[str, Any]:
        if not route_rel or self.root is None:
            return {}
        key = normalize_route_key(route_rel)
        if key in self._metadata:
            return self._metadata[key]
        result: dict[str, Any] = {}
        try:
            route_root = (self.root / "User" / "AutoPathing").resolve()
            path = (
                route_root / Path(*route_rel.replace("\\", "/").split("/"))
            ).resolve()
            path.relative_to(route_root)
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                result = loaded
        except (OSError, ValueError, TypeError):
            pass
        self._metadata[key] = result
        return result

    def freeze(self) -> "RouteCatalog":
        """把分类所需的路线元数据预先读入内存，之后不依赖临时组/晚到文件。"""

        for candidates in self._by_name.values():
            for route_rel in candidates:
                self.metadata(route_rel)
        return self


def is_pathing_step(step: Mapping[str, Any]) -> bool:
    return step.get("project_kind") == "pathing"


def enrich_route_steps(
    steps: Iterable[dict[str, Any]],
    *,
    catalog: RouteCatalog | None = None,
    overrides: Mapping[str, str] | None = None,
    lexicon: MaterialLexicon | None = None,
) -> list[dict[str, Any]]:
    """给地图追踪项目节点附加路线身份、互斥类别与归一后的 outcome。"""

    enriched: list[dict[str, Any]] = []
    for step in steps:
        if not is_pathing_step(step):
            continue
        route_rel = catalog.resolve(str(step.get("task") or "")) if catalog else None
        metadata = catalog.metadata(route_rel) if catalog else {}
        category = classify_route(
            route_rel,
            metadata=metadata,
            overrides=overrides,
            lexicon=lexicon,
        )
        step["route_relative_path"] = route_rel or ""
        step["category_key"] = category.key
        step["category_label"] = category.label
        step["category_source"] = category.source
        step["category_eligible"] = category.eligible
        if not step.get("outcome"):
            if step.get("skipped"):
                step["outcome"] = "skipped"
            elif not step.get("ok"):
                step["outcome"] = "failed"
            elif step.get("warning_text"):
                step["outcome"] = "partial"
            else:
                step["outcome"] = "success"
        enriched.append(step)
    return enriched


def _duration(step: Mapping[str, Any]) -> str:
    try:
        start = str(step.get("start") or "").split(".")[0]
        end = str(step.get("end") or "").split(".")[0]
        a = datetime.strptime(start, "%H:%M:%S")
        b = datetime.strptime(end, "%H:%M:%S")
    except (ValueError, TypeError):
        return "—"
    total = int((b - a).total_seconds())
    if total < 0:
        total += 86400
    return f"{total}秒" if total < 60 else f"{total // 60}分{total % 60}秒"


def _short(text: Any, limit: int = 140) -> str:
    cleaned = " ".join(str(text or "").split())
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1] + "…"


def _span(step: Mapping[str, Any]) -> str:
    start, end = step.get("start") or "", step.get("end") or ""
    if not start or not end:
        return ""
    return f"{start} → {end}（{_duration(step)}）"


def route_report_lines(
    steps: Iterable[Mapping[str, Any]],
    mode: str,
    *,
    include_flow: bool = False,
) -> list[str]:
    """按账号级路线策略排版【大地图路线】；跟随通用／无返回空列表。"""

    if mode not in ("简洁", "详细"):
        return []
    attempts = [
        step
        for step in steps
        if is_pathing_step(step) and step.get("category_eligible", True)
    ]
    if not attempts:
        return []
    if mode == "简洁":
        stats: dict[str, dict[str, int]] = {}
        for step in attempts:
            label = str(step.get("category_label") or "未分类")
            item = stats.setdefault(
                label,
                {"total": 0, "success": 0, "partial": 0, "skipped": 0, "uncertain": 0},
            )
            outcome = step.get("outcome") or "uncertain"
            if outcome == "skipped":
                item["skipped"] += 1
                continue
            item["total"] += 1
            if outcome == "partial":
                item["partial"] += 1
            elif outcome in ("success", "uncertain"):
                item[outcome] += 1
        lines = ["【大地图路线】"]
        for label, item in sorted(
            stats.items(), key=lambda pair: (-pair[1]["total"], pair[0].casefold())
        ):
            if item["total"]:
                lines.append(f"{label}：{item['success']}/{item['total']}")
        partial = sum(item["partial"] for item in stats.values())
        skipped = sum(item["skipped"] for item in stats.values())
        uncertain = sum(item["uncertain"] for item in stats.values())
        notes = []
        if partial:
            notes.append(f"部分完成：{partial} 次")
        if uncertain:
            notes.append(f"未确认：{uncertain} 次")
        if skipped:
            notes.append(f"跳过：{skipped} 次")
        if notes:
            lines.append("；".join(notes))
        return lines

    lines = ["【大地图路线】"]
    for step in attempts:
        label = str(step.get("category_label") or "未分类")
        name = _short(step.get("task") or "未知路线", 100)
        flow_label = ""
        if include_flow:
            flow_label = {
                "activity": "【活动】",
                "free_before": "【自由（日常前）】",
                "daily": "【日常】",
                "free": "【自由（日常后）】",
            }.get(str(step.get("flow_id") or ""), "")
        outcome = step.get("outcome") or "uncertain"
        span = _span(step)
        tail = f" · {span}" if span else ""
        if outcome == "success":
            lines.append(f"✓ {flow_label}{label} · {name} · 成功{tail}")
        elif outcome == "partial":
            reason = _short(
                step.get("warning_text")
                or step.get("issue_text")
                or "目标已达成，但路径未完全走完"
            )
            if reason.startswith("部分完成："):
                reason = reason[len("部分完成：") :]
            lines.append(f"◐ {flow_label}{label} · {name} · 部分完成（{reason}）{tail}")
        elif outcome == "skipped":
            reason = _short(
                step.get("skip_text") or step.get("warning_text") or "未进入执行"
            )
            lines.append(f"⏭ {flow_label}{label} · {name} · 跳过（{reason}）{tail}")
        elif outcome == "failed":
            reason = _short(
                step.get("issue_text") or step.get("warning_text") or "未正常完成"
            )
            lines.append(f"✗ {flow_label}{label} · {name} · 失败 · {reason}{tail}")
        else:
            reason = _short(
                step.get("warning_text") or step.get("issue_text") or "缺少终态证据"
            )
            lines.append(f"? {flow_label}{label} · {name} · 未确认 · {reason}{tail}")
    return lines


def select_route_reporting(
    steps: list[dict[str, Any]] | None, mode: str
) -> tuple[list[dict[str, Any]] | None, list[str]]:
    """返回通用分步表与路线专区行。

    跟随通用：原样返回全部分步，专区为空；显式无／简洁／详细：所有 Pathing
    行从通用表剔除，后两者再生成互斥的专用区块。非 Pathing 步骤始终保留。
    """

    if mode == "跟随通用":
        return steps, []
    non_pathing = [step for step in steps or [] if not is_pathing_step(step)] or None
    return non_pathing, route_report_lines(steps or [], mode)
