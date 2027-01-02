#   AUTO-MAS: A Multi-Script, Multi-Config Management and Automation Software
#   Copyright © 2025-2026 AUTO-MAS Team
#
#   This file is part of AUTO-MAS.
#
#   AUTO-MAS is free software: you can redistribute it and/or modify
#   it under the terms of the GNU Affero General Public License as published
#   by the Free Software Foundation, either version 3 of the License, or
#   (at your option) any later version.
#
#   AUTO-MAS is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. See
#   the GNU Affero General Public License for more details.
#
#   You should have received a copy of the GNU Affero General Public License
#   along with AUTO-MAS. If not, see <https://www.gnu.org/licenses/>.

"""秘境奖励：以名称为准保存，在交付 BetterGI 前换算成它的领奖序号。

BetterGI 的周日/限时奖励序号是游戏内候选列表从上到下的位置。天赋本的列表顺序由
BetterGI ``DomainCascadingItems.TalentRewardDisplays`` 按开放日排列，而不是
``tp.json`` 的 rewards 原始顺序；上游更新 tp.json 时还可能单独调整原始顺序。因此
MAS 不能再把原始数组下标直接当作 ``SundaySelectedValue``。

适配层自己的 Plan 保存奖励配置名（如 ``「慈爱」的哲学``），数字只是交付给
BetterGI 的派生值。旧版本只保存过数字：这些数字可能来自本插件当时的原始下标，
也可能来自 BetterGI 原生界面/配置序号。两种含义不一致时不能猜测，统一标为待确认，
避免升级后静默选错奖励。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .one_dragon_plan import WEEKDAY_KEYS

# 与 BetterGI ``Helpers/DomainCascadingItems.cs`` 的 TalentRewardDisplays/FormatRewards
# 对齐。值是该奖励在 BetterGI 奖励选择列表中的位置（1=周一/周四，2=周二/周五，
# 3=周三/周六）。新增天赋材料时须同步上游；未登记的名称按上游规则排在已知项之后，
# 并保持 tp.json 内的相对顺序。
TALENT_REWARD_ORDERS: dict[str, int] = {
    "「自由」的哲学": 1,
    "「抗争」的哲学": 2,
    "「诗文」的哲学": 3,
    "「繁荣」的哲学": 1,
    "「勤劳」的哲学": 2,
    "「黄金」的哲学": 3,
    "「浮世」的哲学": 1,
    "「风雅」的哲学": 2,
    "「天光」的哲学": 3,
    "「诤言」的哲学": 1,
    "「巧思」的哲学": 2,
    "「笃行」的哲学": 3,
    "「公平」的哲学": 1,
    "「正义」的哲学": 2,
    "「秩序」的哲学": 3,
    "「角逐」的哲学": 1,
    "「焚燔」的哲学": 2,
    "「纷争」的哲学": 3,
    "「月光」的哲学": 1,
    "「乐园」的哲学": 2,
    "「浪迹」的哲学": 3,
    "「慈爱」的哲学": 1,
    "「坚忍」的哲学": 2,
    "「荣光」的哲学": 3,
}

# 只存在于 MAS Plan / 编辑 payload 的奖励名称键。BGI 原生配置不认识它们，写回
# 一条龙时由 one_dragon_plan.plan_steps_to_native_settings 过滤。
REWARD_NEEDS_CONFIRM = "__mas_reward_needs_confirm__"


def ordered_rewards(rewards: Sequence[str]) -> list[str]:
    """按 BetterGI 的展示/领奖顺序返回奖励名称。

    镜像上游 ``FormatRewards``：已知天赋奖励先按登记的开日顺序排，未知奖励统一排在
    已知项后，并保持原始相对顺序。非天赋本奖励全部未登记，因此仍是原始顺序。
    """

    indexed = list(enumerate(rewards))
    ordered = sorted(
        indexed,
        key=lambda item: (TALENT_REWARD_ORDERS.get(item[1], 2**31 - 1), item[0]),
    )
    return [name for _, name in ordered]


@dataclass(frozen=True)
class _RewardField:
    """右栏平铺形态中一组“秘境 + BGI 序号 + 规范名称”字段。"""

    domain_key: str
    ordinal_key: str
    name_key: str
    fallback_domain_key: str | None = None


def _field(domain_key: str, ordinal_key: str, name_key: str) -> _RewardField:
    return _RewardField(
        domain_key,
        ordinal_key,
        name_key,
        "DomainName" if domain_key != "DomainName" else None,
    )


# 每日秘境 / 每周默认行 / 周一~周日行。名称键是适配层扩展，BGI 原生没有。
FLAT_REWARD_FIELDS: tuple[_RewardField, ...] = (
    _field("DomainName", "SundayEverySelectedValue", "SundayEverySelectedReward"),
    _field("DomainName", "SundayWeeklySelectedValue", "SundayWeeklySelectedReward"),
    *(
        _field(
            f"{day}DomainName",
            f"{day}SelectedValue",
            f"{day}SelectedReward",
        )
        for day in WEEKDAY_KEYS
    ),
)


def reward_name_key(ordinal_key: str) -> str:
    """已知右栏序号键 → 对应的适配层规范名称键。"""

    for field in FLAT_REWARD_FIELDS:
        if field.ordinal_key == ordinal_key:
            return field.name_key
    raise KeyError(ordinal_key)


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _ordinal(value: Any) -> int:
    """把 BGI 的 ``"1"`` / ``1`` 读成正整数；空、默认值 ``"0"`` 与非法值返回 0。"""

    if isinstance(value, bool):
        return 0
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return 0
    return number if number > 0 else 0


def _choice(
    raw_rewards: Sequence[str],
    ordinal_value: Any,
    name_value: Any,
    *,
    legacy_numeric: bool,
) -> tuple[str, str]:
    """规整一个奖励选择，返回 ``(BGI 序号, 规范名称)``。

    ``legacy_numeric=True`` 用于读取/运行旧 Plan：没有名称的非零数字含义不确定，
    只有原始下标与 BetterGI 序号指向同一奖励时才直接转成名称，其余标为待确认并把
    序号清零（运行层会拒绝待确认项，不能拿旧数字继续猜）。

    ``legacy_numeric=False`` 用于保存：此时数字来自 BetterGI 原生语义或本轮名称转换，
    没有名称时按 BetterGI 列表位置回推名称。
    """

    ordered = ordered_rewards(raw_rewards)
    ordinal = _ordinal(ordinal_value)
    name = _text(name_value)
    ordinal_is_blank = ordinal_value is None or (
        isinstance(ordinal_value, str) and not ordinal_value.strip()
    )

    if name == REWARD_NEEDS_CONFIRM:
        # 已明确标记待确认的旧值保持不动；用户重新选择后才写回规范名称。
        return "0", REWARD_NEEDS_CONFIRM
    if name:
        if name not in ordered:
            # 名称已失效（秘境变更/上游删除）：回到默认，避免按旧数字猜。
            return "0", ""
        return str(ordered.index(name) + 1), name
    if ordinal == 0:
        # 周表里留空表示“继承默认行”，和用户明确选“默认”写出的 "0" 不同。
        # 归一化不能把继承关系固化成显式默认，否则默认行的奖励会突然失效。
        if ordinal_is_blank:
            return "", ""
        return "0", ""
    if ordinal > len(raw_rewards):
        return "0", ""

    if legacy_numeric:
        legacy_name = raw_rewards[ordinal - 1]
        canonical_name = ordered[ordinal - 1]
        if legacy_name == canonical_name:
            return str(ordinal), canonical_name
        return "0", REWARD_NEEDS_CONFIRM

    return str(ordinal), ordered[ordinal - 1]


def _domain_rewards(
    raw_catalog: Mapping[str, Sequence[str]], domain: Any
) -> Sequence[str]:
    if not isinstance(domain, str):
        return ()
    rewards = raw_catalog.get(domain.strip())
    return rewards if isinstance(rewards, (list, tuple)) and rewards else ()


def normalize_flat_domain_rewards(
    settings: Mapping[str, Any],
    raw_catalog: Mapping[str, Sequence[str]],
    *,
    legacy_numeric: bool = True,
) -> dict[str, Any]:
    """规整右栏平铺设置里的全部秘境奖励字段。

    返回值是副本，同时写入规范名称和推导出的 BGI 序号。没有对应秘境目录（例如
    选择「根据提升指南选择秘境」）时保持原值，不假装已经识别。
    """

    out = dict(settings)
    for field in FLAT_REWARD_FIELDS:
        if field.ordinal_key not in out and field.name_key not in out:
            continue
        domain = out.get(field.domain_key)
        if (
            not isinstance(domain, str) or not domain.strip()
        ) and field.fallback_domain_key:
            domain = out.get(field.fallback_domain_key)
        raw_rewards = _domain_rewards(raw_catalog, domain)
        if not raw_rewards:
            continue
        ordinal, name = _choice(
            raw_rewards,
            out.get(field.ordinal_key),
            out.get(field.name_key),
            legacy_numeric=legacy_numeric,
        )
        out[field.ordinal_key] = ordinal
        out[field.name_key] = name
    return out


def complete_native_domain_reward_names(
    settings: Mapping[str, Any],
    raw_catalog: Mapping[str, Sequence[str]],
) -> dict[str, Any]:
    """给 BetterGI 原生配置回显补上名称，不改它的数字。

    BetterGI 原生配置（以及用户直接在 BGI 里选好的值）的数字本来就是它的列表序号；
    这类数字没有旧插件“原始下标”的第二含义，因此直接按当前 BetterGI 顺序命名。
    已经有名称（包括 Plan 的待确认标记）的字段不动。
    """

    out = dict(settings)
    for field in FLAT_REWARD_FIELDS:
        if field.name_key in out and out.get(field.name_key) != "":
            continue
        domain = out.get(field.domain_key)
        if (
            not isinstance(domain, str) or not domain.strip()
        ) and field.fallback_domain_key:
            domain = out.get(field.fallback_domain_key)
        raw_rewards = _domain_rewards(raw_catalog, domain)
        if not raw_rewards:
            continue
        ordered = ordered_rewards(raw_rewards)
        ordinal = _ordinal(out.get(field.ordinal_key))
        out[field.name_key] = (
            ordered[ordinal - 1] if 0 < ordinal <= len(ordered) else ""
        )
    return out


def _normalize_plan_settings(
    settings: Mapping[str, Any], raw_catalog: Mapping[str, Sequence[str]]
) -> dict[str, Any]:
    out = dict(settings)
    domain = out.get("domainName")
    raw_rewards = _domain_rewards(raw_catalog, domain)
    if raw_rewards and ("sundaySelectedValue" in out or "sundaySelectedReward" in out):
        ordinal, name = _choice(
            raw_rewards,
            out.get("sundaySelectedValue"),
            out.get("sundaySelectedReward"),
            legacy_numeric=True,
        )
        out["sundaySelectedValue"] = ordinal
        out["sundaySelectedReward"] = name

    weekly = out.get("weeklyDomain")
    if isinstance(weekly, dict):
        default_row = weekly.get("default")
        default_row = default_row if isinstance(default_row, dict) else {}
        normalized: dict[str, Any] = {}
        for day, row in weekly.items():
            if not isinstance(row, dict):
                normalized[day] = row
                continue
            row_out = dict(row)
            if "reward" in row_out or "rewardName" in row_out:
                row_domain = (
                    row_out.get("domainName")
                    or default_row.get("domainName")
                    or out.get("domainName")
                )
                row_rewards = _domain_rewards(raw_catalog, row_domain)
                if row_rewards:
                    ordinal, name = _choice(
                        row_rewards,
                        row_out.get("reward"),
                        row_out.get("rewardName"),
                        legacy_numeric=True,
                    )
                    row_out["reward"] = ordinal
                    row_out["rewardName"] = name
            normalized[day] = row_out
        out["weeklyDomain"] = normalized
    return out


def normalize_plan_domain_rewards(
    steps: list[dict[str, Any]],
    raw_catalog: Mapping[str, Sequence[str]],
) -> list[dict[str, Any]]:
    """运行时/读取旧 Plan 时，把自动秘境步骤里的奖励规整为“名称 + 派生序号”。

    直接就地更新传入的 steps（调用方刚解析出的运行副本）；返回同一个列表便于串联。
    """

    for step in steps:
        if not isinstance(step, dict):
            continue
        name = str(step.get("name") or "")
        if name != "自动秘境" and not name.startswith("自动秘境-"):
            continue
        settings = step.get("settings")
        if isinstance(settings, dict):
            step["settings"] = _normalize_plan_settings(settings, raw_catalog)
    return steps
