"""自由流程自定义配置组的每周运行日：保存、游戏日与执行队列。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from bettergi_adapter.tools import flow_runner, flow_runtime, flows

CST = timezone(timedelta(hours=8))


def _config(*items):
    cfg = flows.default_flow_config()
    cfg["free"] = {"enabled": True, "items": list(items)}
    return cfg


def _group(uid=1, name="周本组", **extra):
    return {"uid": uid, "kind": "scriptgroup", "name": name, **extra}


def test_run_weekdays_optional_defaults_to_every_day_and_empty_means_never():
    legacy = flows.validate_flows(_config(_group()))
    assert "runWeekdays" not in legacy["free"]["items"][0]
    # 缺省字段按每天处理，且旧配置往返不会凭空多写字段。
    assert flows.validate_flows(legacy) == legacy

    picked = flows.validate_flows(_config(_group(runWeekdays=[5, 1, 3])))
    assert picked["free"]["items"][0]["runWeekdays"] == [1, 3, 5]
    never = flows.validate_flows(_config(_group(runWeekdays=[])))
    assert never["free"]["items"][0]["runWeekdays"] == []


@pytest.mark.parametrize(
    "days",
    [
        None,
        "1",
        1,
        [0],
        [8],
        [True],
        ["1"],
        [1.0],
        [1, 1],
    ],
)
def test_run_weekdays_rejects_non_iso_weekday_lists(days):
    cfg = _config(_group(runWeekdays=days))
    with pytest.raises(ValueError, match="运行日"):
        flows.validate_flows(cfg)


def test_standalone_free_items_have_no_group_run_weekday_setting():
    cfg = _config(
        {
            "uid": 1,
            "kind": "js",
            "name": "独立脚本",
            "enabled": True,
            "runWeekdays": [1],
        },
        {"uid": 2, "kind": "custom", "name": "旧名称自定义组", "runWeekdays": [2]},
    )
    validated = flows.validate_flows(cfg)
    script, group = validated["free"]["items"]
    assert "runWeekdays" not in script
    assert group["runWeekdays"] == [2]


@pytest.mark.parametrize(
    ("now", "weekday"),
    [
        # 周一 03:59 仍是周日的游戏日，04:00 才切换为周一。
        (datetime(2027, 1, 4, 3, 59, 59, tzinfo=CST), 7),
        (datetime(2027, 1, 4, 4, 0, 0, tzinfo=CST), 1),
        (datetime(2027, 1, 5, 2, 30, tzinfo=CST), 1),
        (datetime(2027, 1, 5, 4, 0, tzinfo=CST), 2),
        # UTC 输入与无时区输入都按北京时间游戏日换算。
        (datetime(2027, 1, 4, 20, 0, tzinfo=timezone.utc), 2),
        (datetime(2027, 1, 4, 4, 0), 1),
    ],
)
def test_game_weekday_reuses_utc8_0400_day_boundary(now, weekday):
    assert flow_runtime.game_weekday(now) == weekday
    assert (
        flow_runtime.game_weekday(now)
        == datetime.fromisoformat(flow_runtime.game_day(now)).isoweekday()
    )


def test_free_queue_filters_whole_groups_but_not_standalone_items():
    cfg = flows.validate_flows(
        _config(
            _group(1, "仅周一", runWeekdays=[1]),
            _group(2, "周二周三", runWeekdays=[2, 3]),
            _group(3, "全天旧组"),
            _group(4, "全部取消", runWeekdays=[]),
            _group(5, "已关闭组", enabled=False, runWeekdays=[1]),
            {
                "uid": 6,
                "kind": "pathing",
                "name": "独立路线",
                "enabled": True,
                "runWeekdays": [2],
            },
        )
    )
    monday = datetime(2027, 1, 4, 4, 0, tzinfo=CST)
    tuesday = datetime(2027, 1, 5, 4, 0, tzinfo=CST)

    rows, skipped = flow_runner.free_queue_plan(cfg, now=monday)
    assert [row["name"] for row in rows] == ["仅周一", "全天旧组", "独立路线"]
    assert [item["name"] for item in skipped] == ["周二周三", "全部取消"]
    assert all("runWeekdays" not in row for row in rows)
    assert [row["name"] for row in flow_runner.free_queue(cfg, now=monday)] == [
        row["name"] for row in rows
    ]

    rows, skipped = flow_runner.free_queue_plan(cfg, now=tuesday)
    assert [row["name"] for row in rows] == ["周二周三", "全天旧组", "独立路线"]
    assert [item["name"] for item in skipped] == ["仅周一", "全部取消"]


def test_two_free_flows_decide_independently_at_their_own_start_day():
    cfg = flows.default_flow_config()
    cfg["freeBefore"] = {
        "enabled": True,
        "items": [_group(1, "同一来源组", runWeekdays=[1])],
    }
    cfg["free"] = {
        "enabled": True,
        "items": [_group(1, "同一来源组", runWeekdays=[1])],
    }
    validated = flows.validate_flows(cfg)
    monday = datetime(2027, 1, 4, 23, 58, tzinfo=CST)
    tuesday = datetime(2027, 1, 5, 4, 15, tzinfo=CST)

    before, before_skipped = flow_runner.free_queue_plan(
        validated, flows.FLOW_FREE_BEFORE, now=monday
    )
    after, after_skipped = flow_runner.free_queue_plan(
        validated, flows.FLOW_FREE, now=tuesday
    )
    assert [row["name"] for row in before] == ["同一来源组"]
    assert not before_skipped
    # 两段各自判断：日常后启动时游戏日已切到周二，同一份周一设置在这一段被跳过。
    assert not after
    assert [item["name"] for item in after_skipped] == ["同一来源组"]


def test_disabled_free_flow_does_not_report_schedule_skip():
    cfg = _config(_group(runWeekdays=[]))
    cfg["free"]["enabled"] = False
    validated = flows.validate_flows(cfg)
    rows, skipped = flow_runner.free_queue_plan(
        validated, now=datetime(2027, 1, 4, 4, 0, tzinfo=CST)
    )
    assert rows == [] and skipped == []
