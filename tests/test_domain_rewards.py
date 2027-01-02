"""秘境奖励按名称规范化，并按 BetterGI 的开日顺序派生领奖序号。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from bettergi_adapter import api_service
from bettergi_adapter.tools import domain_rewards, one_dragon, one_dragon_plan

SERE = "荒坠的圣迹"
RAW_SERE = ["「坚忍」的哲学", "「慈爱」的哲学", "「荣光」的哲学"]
ORDERED_SERE = ["「慈爱」的哲学", "「坚忍」的哲学", "「荣光」的哲学"]
CURRENT = "苍白的遗荣"
RAW_CURRENT = ["「公平」的哲学", "「正义」的哲学", "「秩序」的哲学"]


def _catalog() -> dict[str, list[str]]:
    return {SERE: RAW_SERE, CURRENT: RAW_CURRENT}


def test_talent_rewards_mirror_bettergi_open_day_order_and_unknown_fallback():
    assert domain_rewards.ordered_rewards(RAW_SERE) == ORDERED_SERE
    # 与 BGI FormatRewards 相同：已登记项先按 Order 排，未知项保持原相对顺序排在其后。
    assert domain_rewards.ordered_rewards(
        ["未知甲", "「荣光」的哲学", "未知乙", "「慈爱」的哲学"]
    ) == ["「慈爱」的哲学", "「荣光」的哲学", "未知甲", "未知乙"]
    # 非天赋本没有登记项，顺序不变。
    assert domain_rewards.ordered_rewards(["套装甲", "套装乙"]) == ["套装甲", "套装乙"]


def test_tp_catalog_returns_bettergi_order_while_raw_loader_keeps_source_order(
    tmp_path,
):
    asset = tmp_path / "GameTask" / "AutoTrackPath" / "Assets" / "tp.json"
    asset.parent.mkdir(parents=True)
    asset.write_text(
        json.dumps(
            {
                "data": [
                    {
                        "points": [
                            {
                                "type": "MasteryDomain",
                                "name": SERE,
                                "country": "至冬",
                                "rewards": RAW_SERE,
                            }
                        ]
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    _source, items = one_dragon.scan_domain_catalog(tmp_path)

    assert items == [
        {
            "name": SERE,
            "region": "至冬",
            "category": "MasteryDomain",
            "rewards": ORDERED_SERE,
        }
    ]
    assert one_dragon.load_raw_domain_rewards(tmp_path) == {SERE: RAW_SERE}


def test_legacy_numeric_is_not_guessed_when_raw_and_bettergi_positions_disagree():
    settings = {
        "DomainName": SERE,
        "SundayEverySelectedValue": "1",
        "SundayEverySelectedReward": "",
        "MondayDomainName": SERE,
        "MondaySelectedValue": "3",
    }

    out = domain_rewards.normalize_flat_domain_rewards(settings, _catalog())

    # 荒坠旧原始下标 1=坚忍，但 BGI 序号 1=慈爱；数字没有名称时无法知道来源。
    assert out["SundayEverySelectedValue"] == "0"
    assert out["SundayEverySelectedReward"] == domain_rewards.REWARD_NEEDS_CONFIRM
    # 双方位置 3 都指向荣光，可以无歧义迁移为规范名称。
    assert out["MondaySelectedValue"] == "3"
    assert out["MondaySelectedReward"] == "「荣光」的哲学"
    # 输入不被就地改写。
    assert settings["SundayEverySelectedValue"] == "1"
    assert "MondaySelectedReward" not in settings


def test_legacy_numeric_already_agreeing_with_bettergi_is_named():
    out = domain_rewards.normalize_flat_domain_rewards(
        {"DomainName": CURRENT, "SundayEverySelectedValue": 2}, _catalog()
    )

    assert out["SundayEverySelectedValue"] == "2"
    assert out["SundayEverySelectedReward"] == "「正义」的哲学"


def test_saved_name_wins_over_stale_numeric_and_derives_current_bettergi_ordinal():
    out = domain_rewards.normalize_flat_domain_rewards(
        {
            "DomainName": SERE,
            # 旧界面选慈爱时写入的是原始下标 2；名称必须把它纠正为 BGI 序号 1。
            "SundayWeeklySelectedValue": "2",
            "SundayWeeklySelectedReward": "「慈爱」的哲学",
        },
        _catalog(),
        legacy_numeric=False,
    )

    assert out["SundayWeeklySelectedValue"] == "1"
    assert out["SundayWeeklySelectedReward"] == "「慈爱」的哲学"
    assert (
        domain_rewards.normalize_flat_domain_rewards(
            {"DomainName": SERE, "SundayWeeklySelectedValue": "0"},
            _catalog(),
            legacy_numeric=False,
        )["SundayWeeklySelectedReward"]
        == ""
    )


def test_native_bettergi_numeric_is_named_as_already_canonical():
    out = domain_rewards.complete_native_domain_reward_names(
        {"DomainName": SERE, "SundayEverySelectedValue": "1"}, _catalog()
    )

    # 原生配置的 1 本来就是 BGI 的第一个（慈爱），没有旧插件原始下标这一层含义。
    assert out["SundayEverySelectedValue"] == "1"
    assert out["SundayEverySelectedReward"] == "「慈爱」的哲学"


def test_blank_weekly_cell_keeps_inheritance_but_explicit_zero_is_a_default_choice():
    base = {"DomainName": SERE, "MondayDomainName": SERE}

    blank = domain_rewards.normalize_flat_domain_rewards(
        {**base, "MondaySelectedValue": "", "MondaySelectedReward": ""},
        _catalog(),
    )
    assert blank["MondaySelectedValue"] == ""
    assert blank["MondaySelectedReward"] == ""
    # 读取旧配置和再次保存都必须保留空单元格，不能固化成显式 0 而挡住默认行。
    assert (
        domain_rewards.normalize_flat_domain_rewards(
            blank, _catalog(), legacy_numeric=False
        )["MondaySelectedValue"]
        == ""
    )

    explicit = domain_rewards.normalize_flat_domain_rewards(
        {**base, "MondaySelectedValue": "0", "MondaySelectedReward": ""},
        _catalog(),
        legacy_numeric=False,
    )
    assert explicit["MondaySelectedValue"] == "0"
    assert explicit["MondaySelectedReward"] == ""


def test_weekday_reward_falls_back_to_default_domain_and_sentinel_stays_safe():
    out = domain_rewards.normalize_flat_domain_rewards(
        {
            "DomainName": SERE,
            "SundayEverySelectedReward": domain_rewards.REWARD_NEEDS_CONFIRM,
            "SundayEverySelectedValue": "1",
            "TuesdaySelectedValue": "1",
        },
        _catalog(),
    )

    assert out["TuesdaySelectedValue"] == "0"
    assert out["TuesdaySelectedReward"] == domain_rewards.REWARD_NEEDS_CONFIRM
    # 再次保存（包含待确认占位）不能把占位名称误当作真实奖励或恢复旧数字。
    again = domain_rewards.normalize_flat_domain_rewards(
        out, _catalog(), legacy_numeric=False
    )
    assert again["SundayEverySelectedValue"] == "0"
    assert again["SundayEverySelectedReward"] == domain_rewards.REWARD_NEEDS_CONFIRM


def test_invalid_or_removed_reward_name_returns_to_default():
    out = domain_rewards.normalize_flat_domain_rewards(
        {
            "DomainName": SERE,
            "SundayEverySelectedValue": "2",
            "SundayEverySelectedReward": "已删除的奖励",
        },
        _catalog(),
        legacy_numeric=False,
    )

    assert out["SundayEverySelectedValue"] == "0"
    assert out["SundayEverySelectedReward"] == ""


def test_plan_roundtrip_keeps_names_and_derives_bettergi_ordinals():
    normalized = domain_rewards.normalize_flat_domain_rewards(
        {
            "DomainName": SERE,
            "SundayEverySelectedValue": "2",
            "SundayEverySelectedReward": "「慈爱」的哲学",
            "SundayWeeklySelectedValue": "2",
            "SundayWeeklySelectedReward": "「慈爱」的哲学",
            "MondayDomainName": SERE,
            "MondaySelectedValue": "2",
            "MondaySelectedReward": "「慈爱」的哲学",
        },
        _catalog(),
        legacy_numeric=False,
    )
    extra = one_dragon_plan.extract_weekly_struct("自动秘境", normalized)

    plan = one_dragon_plan.merge_rightbar_into_plan(
        "", "自动秘境", normalized, extra=extra
    )
    steps = one_dragon_plan.parse_one_dragon_plan(plan)
    settings = steps[0]["settings"]

    assert settings["sundaySelectedValue"] == "1"
    assert settings["sundaySelectedReward"] == "「慈爱」的哲学"
    assert settings["weeklyDomain"]["default"]["reward"] == "1"
    assert settings["weeklyDomain"]["default"]["rewardName"] == "「慈爱」的哲学"
    assert settings["weeklyDomain"]["Monday"]["reward"] == "1"
    assert settings["weeklyDomain"]["Monday"]["rewardName"] == "「慈爱」的哲学"
    assert (
        one_dragon_plan.extract_rightbar_from_plan(plan, "自动秘境")[
            "SundayEverySelectedReward"
        ]
        == "「慈爱」的哲学"
    )
    assert one_dragon_plan.flatten_weekly_struct("自动秘境", settings) == {
        "SundayWeeklySelectedValue": "1",
        "SundayWeeklySelectedReward": "「慈爱」的哲学",
        "DomainName": SERE,
        "MondayDomainName": SERE,
        "MondaySelectedValue": "1",
        "MondaySelectedReward": "「慈爱」的哲学",
    }

    native = one_dragon_plan.plan_steps_to_native_settings(steps)["自动秘境"]
    assert native == {
        "SundayEverySelectedValue": "1",
        "SundayWeeklySelectedValue": "1",
        "MondaySelectedValue": "1",
        "DomainName": SERE,
        "MondayDomainName": SERE,
    }
    assert not any(key.endswith("SelectedReward") for key in native)


def test_runtime_plan_normalization_corrects_name_and_stops_ambiguous_legacy_digits():
    steps = [
        {
            "name": "自动秘境",
            "settings": {
                "domainName": SERE,
                # 名称权威：旧数字错成 2 也要按慈爱重新算出 BGI 的 1。
                "sundaySelectedValue": "2",
                "sundaySelectedReward": "「慈爱」的哲学",
                "weeklyDomain": {
                    "default": {
                        "domainName": SERE,
                        "reward": "3",
                        "rewardName": "「荣光」的哲学",
                    },
                    "Monday": {"domainName": SERE, "reward": "1"},
                },
            },
        },
        {"name": "自动地脉花", "settings": {"reward": "1"}},
    ]

    domain_rewards.normalize_plan_domain_rewards(steps, _catalog())

    domain = steps[0]["settings"]
    assert domain["sundaySelectedValue"] == "1"
    assert domain["sundaySelectedReward"] == "「慈爱」的哲学"
    assert domain["weeklyDomain"]["default"] == {
        "domainName": SERE,
        "reward": "3",
        "rewardName": "「荣光」的哲学",
    }
    assert domain["weeklyDomain"]["Monday"] == {
        "domainName": SERE,
        "reward": "0",
        "rewardName": domain_rewards.REWARD_NEEDS_CONFIRM,
    }
    assert steps[1]["settings"] == {"reward": "1"}


def test_plan_roundtrip_keeps_blank_cell_for_default_row_inheritance():
    normalized = domain_rewards.normalize_flat_domain_rewards(
        {
            "DomainName": SERE,
            "SundayWeeklySelectedValue": "3",
            "SundayWeeklySelectedReward": "「荣光」的哲学",
            "MondayDomainName": SERE,
            "MondaySelectedValue": "",
            "MondaySelectedReward": "",
        },
        _catalog(),
        legacy_numeric=False,
    )
    extra = one_dragon_plan.extract_weekly_struct("自动秘境", normalized)
    steps = one_dragon_plan.parse_one_dragon_plan(
        one_dragon_plan.merge_rightbar_into_plan(
            "", "自动秘境", normalized, extra=extra
        )
    )

    domain_rewards.normalize_plan_domain_rewards(steps, _catalog())

    weekly = steps[0]["settings"]["weeklyDomain"]
    assert weekly["default"] == {
        "domainName": SERE,
        "reward": "3",
        "rewardName": "「荣光」的哲学",
    }
    assert weekly["Monday"] == {
        "domainName": SERE,
        "reward": "",
        "rewardName": "",
    }
    native = one_dragon_plan.plan_steps_to_native_settings(steps)["自动秘境"]
    assert native["SundayWeeklySelectedValue"] == "3"
    assert "MondaySelectedValue" not in native

    old_steps = [
        {
            "name": "自动秘境",
            "settings": {
                "domainName": SERE,
                "weeklyDomain": {
                    "default": {"reward": "3"},
                    "Monday": {"reward": ""},
                },
            },
        }
    ]
    domain_rewards.normalize_plan_domain_rewards(old_steps, _catalog())
    old_weekly = old_steps[0]["settings"]["weeklyDomain"]
    assert old_weekly["default"] == {
        "reward": "3",
        "rewardName": "「荣光」的哲学",
    }
    assert old_weekly["Monday"] == {"reward": "", "rewardName": ""}


def _write_tp(root: Path) -> None:
    asset = root / "GameTask" / "AutoTrackPath" / "Assets" / "tp.json"
    asset.parent.mkdir(parents=True, exist_ok=True)
    asset.write_text(
        json.dumps(
            {
                "data": [
                    {
                        "points": [
                            {
                                "type": "MasteryDomain",
                                "name": SERE,
                                "country": "至冬",
                                "rewards": RAW_SERE,
                            },
                            {
                                "type": "MasteryDomain",
                                "name": CURRENT,
                                "country": "枫丹",
                                "rewards": RAW_CURRENT,
                            },
                        ]
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_read_api_uses_canonical_plan_name_and_marks_ambiguous_old_digit(
    monkeypatch, tmp_path
):
    _write_tp(tmp_path)
    plan = {
        "version": 1,
        "steps": [
            {
                "name": "自动秘境",
                "settings": {
                    "domainName": SERE,
                    "sundaySelectedValue": "2",
                    "sundaySelectedReward": "「慈爱」的哲学",
                    "weeklyDomain": {
                        "Monday": {"domainName": SERE, "reward": "1"},
                    },
                },
            }
        ],
    }
    monkeypatch.setattr(api_service, "_bettergi_root", lambda _config: tmp_path)
    monkeypatch.setattr(
        api_service,
        "_task_group",
        lambda _config, _user: SimpleNamespace(
            plan=json.dumps(plan, ensure_ascii=False)
        ),
    )

    out = api_service._read_combat_from_plan(
        object(),
        "user",
        "自动秘境",
        "dragon",
        {
            "DomainName": SERE,
            "SundayEverySelectedValue": "1",
            "SundayWeeklySelectedValue": "1",
            "MondaySelectedValue": "1",
        },
    )

    # Plan 名称权威：旧数字 2 被纠为慈爱对应的 BGI 序号 1。
    assert out["SundayEverySelectedValue"] == "1"
    assert out["SundayEverySelectedReward"] == "「慈爱」的哲学"
    # 旧 Plan 行只有原始下标 1，不能猜成慈爱或坚忍，前端会要求重选。
    assert out["MondaySelectedValue"] == "0"
    assert out["MondaySelectedReward"] == domain_rewards.REWARD_NEEDS_CONFIRM
    # 没有 Plan 覆盖的原生字段按 BetterGI 自己的序号补名称。
    assert out["SundayWeeklySelectedValue"] == "1"
    assert out["SundayWeeklySelectedReward"] == "「慈爱」的哲学"


def test_read_api_native_only_numbers_are_interpreted_as_bettergi_ordinals(
    monkeypatch, tmp_path
):
    _write_tp(tmp_path)
    monkeypatch.setattr(api_service, "_bettergi_root", lambda _config: tmp_path)
    monkeypatch.setattr(
        api_service, "_task_group", lambda _config, _user: SimpleNamespace(plan="")
    )

    out = api_service._read_combat_from_plan(
        object(),
        "user",
        "自动秘境",
        "dragon",
        {"DomainName": SERE, "SundayEverySelectedValue": "1"},
    )

    # 用户直接在 BetterGI 原生界面选的值本来就是 BGI 序号，不能误判为旧插件原始下标。
    assert out["SundayEverySelectedValue"] == "1"
    assert out["SundayEverySelectedReward"] == "「慈爱」的哲学"


async def test_save_normalizes_names_to_bettergi_ordinals_before_plan_and_native(
    monkeypatch, tmp_path
):
    _write_tp(tmp_path)
    monkeypatch.setattr(api_service, "_bettergi_root", lambda _config: tmp_path)
    captured: dict = {}

    def fake_route(_config, _user, *, group, settings, source):
        captured.update(group=group, settings=settings, source=source)
        return settings, None

    monkeypatch.setattr(api_service, "_route_combat_to_plan", fake_route)

    native = await api_service._commit_combat_settings(
        object(),
        "user",
        group="自动秘境",
        source="dragon",
        settings={
            "DomainName": SERE,
            "SundayWeeklySelectedValue": "2",
            "SundayWeeklySelectedReward": "「慈爱」的哲学",
            "MondayDomainName": SERE,
            "MondaySelectedValue": "",
            "MondaySelectedReward": "",
        },
    )

    assert captured["settings"]["SundayWeeklySelectedValue"] == "1"
    assert captured["settings"]["SundayWeeklySelectedReward"] == "「慈爱」的哲学"
    assert native["SundayWeeklySelectedValue"] == "1"
    # 未编辑的留空单元格仍然写空，不能因为经过一次保存就变成显式默认 0。
    assert captured["settings"]["MondaySelectedValue"] == ""
    assert captured["settings"]["MondaySelectedReward"] == ""
    assert native["MondaySelectedValue"] == ""
