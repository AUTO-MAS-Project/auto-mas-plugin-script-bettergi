import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from bettergi_adapter.tools import pathing_routes as routes
from bettergi_adapter.tools.one_dragon_report import parse_execution_layer_report
from bettergi_adapter.tools.push_log import step_state, steps_to_push_log


def _info_header(time: str, logger: str = "ScriptService", level: str = "INF") -> str:
    return f"[{time}] [{level}] [inst] BetterGenshinImpact.{logger}"


def _project_log(name: str, *messages: str, kind: str = "地图追踪任务") -> str:
    lines = [
        _info_header("21:00:00.000"),
        f'→ 开始执行{kind}: "{name}"',
    ]
    for index, message in enumerate(messages):
        level = "ERR" if message.startswith("错误:") else "INF"
        lines.extend(
            [
                _info_header(f"21:00:0{index + 1}.000", "TaskControl", level),
                message.removeprefix("错误:"),
            ]
        )
    lines.extend(
        [
            _info_header("21:00:09.000"),
            f'→ 脚本执行结束: "{name}", 耗时: 0分9.000秒',
        ]
    )
    return "\n".join(lines)


def _row(
    label: str,
    outcome: str,
    *,
    name: str = "路线.json",
    eligible: bool = True,
    **extra,
) -> dict:
    return {
        "index": 1,
        "total": 1,
        "task": name,
        "project_kind": "pathing",
        "ok": outcome in ("success", "partial", "skipped"),
        "outcome": outcome,
        "category_key": f"test:{label}",
        "category_label": label,
        "category_source": "layout",
        "category_eligible": eligible,
        "start": "21:03:10.000",
        "end": "21:05:42.000",
        **extra,
    }


def test_controlled_lexicon_contains_new_material_and_normalizes_aliases():
    lexicon = routes.default_lexicon()
    assert lexicon.canonical("月落银") == "月落银"
    assert lexicon.canonical("「冷鲜肉」") == "冷鲜肉"
    assert lexicon.canonical("塞西莉亚") == "塞西莉亚花"
    assert lexicon.canonical("椰枣") == "枣椰"
    assert lexicon.canonical("完全不存在") is None
    assert routes.normalize_component("  「冷鲜肉」  ") == "冷鲜肉"


def test_standard_layout_classification_is_concrete_and_mutually_exclusive():
    cases = {
        "地方特产/挪德卡莱/月落银/01-月落银-霜月之坊1-14个.json": (
            "material:月落银",
            "月落银",
            "layout",
        ),
        "食材与炼金/久雨莲/有草神@Tool_tingsu/01-久雨莲.json": (
            "material:久雨莲",
            "久雨莲",
            "layout",
        ),
        "矿物/水晶块/水晶块@忆雪晴/1.稳定/01-地下矿区.json": (
            "material:水晶块",
            "水晶块",
            "layout",
        ),
        "地方特产/璃月/石珀/石珀@烤鱼/05-石珀-2个-夜泊石-1个.json": (
            "material:石珀",
            "石珀",
            "layout",
        ),
        "食材与炼金/「冷鲜肉」/作者@某人/01.json": (
            "material:冷鲜肉",
            "冷鲜肉",
            "layout",
        ),
        "敌人与魔物/丘丘游侠/dj01.json": (
            "bucket:combat",
            "战斗锄地",
            "layout",
        ),
        "锄地专区/小怪2000@mno/0_0_飞萤/01.json": (
            "bucket:combat",
            "战斗锄地",
            "layout",
        ),
        "食材与炼金/提瓦特食材一条龙/蒙德/01.json": (
            "bucket:multi",
            "多材料/综合",
            "layout",
        ),
        "矿物/莉奈娅一条龙/F01.json": (
            "bucket:multi",
            "多材料/综合",
            "layout",
        ),
        "其他/提瓦特钓鱼指南/枫丹.json": ("bucket:fishing", "钓鱼", "layout"),
        "其他/木材伐木点/01.json": ("bucket:wood", "木材", "layout"),
        "其他/成就/天动万象/01.json": (
            "bucket:non_resource",
            "非资源路线",
            "layout",
        ),
    }
    for rel, expected in cases.items():
        category = routes.classify_route(rel)
        assert (category.key, category.label, category.source) == expected, rel
    assert routes.classify_route("其他/成就/天动万象/01.json").eligible is False


def test_metadata_and_manual_mapping_override_layout():
    path = "敌人与魔物/丘丘游侠/dj01.json"
    single = routes.classify_route(
        path, metadata={"info": {"items": [{"material": " 月落银 "}]}}
    )
    assert (single.key, single.label, single.source) == (
        "material:月落银",
        "月落银",
        "metadata",
    )
    multi = routes.classify_route(
        "任意目录/任意文件.json",
        metadata={
            "info": {
                "items": [
                    {"material": "夜泊石", "monster": "不参与"},
                    {"material": "石珀"},
                    {"material": "石珀"},
                ]
            }
        },
    )
    assert multi.key == "bucket:multi:夜泊石|石珀"
    assert multi.label == "多材料（夜泊石、石珀）"
    assert multi.source == "metadata"
    placeholders = routes.classify_route(
        "食材与炼金/久雨莲/01.json",
        metadata={"info": {"items": [{"material": "未知"}, {"material": "N/A"}]}},
    )
    assert placeholders.label == "久雨莲"
    mapped = routes.classify_route(
        path,
        metadata={"info": {"items": [{"material": "石珀"}]}},
        overrides={"敌人与魔物\\丘丘游侠\\dj01.json": "月落银"},
    )
    assert (mapped.label, mapped.source) == ("月落银", "manual")
    excluded = routes.classify_route(path, overrides={path: "非资源路线"})
    assert (excluded.label, excluded.source, excluded.eligible) == (
        "非资源路线",
        "manual",
        False,
    )


def test_lexicon_native_type_and_unknown_fallbacks():
    custom = routes.classify_route("我的自建目录/采集/月落银/01.json")
    assert (custom.key, custom.label, custom.source) == (
        "material:月落银",
        "月落银",
        "lexicon",
    )
    prefixed = routes.classify_route("自定义/月落银@作者/01.json")
    assert prefixed.label == "月落银"
    relative = routes.classify_route("我的自建目录/采矿/01.json")
    assert (relative.label, relative.source, relative.eligible) == (
        "未分类",
        "unknown",
        True,
    )
    # 标准目录中的未知大类名（如角色名目录）不能直接冒充材料。
    character = routes.classify_route("食材与炼金/爱可菲/爱可菲做菜.json")
    assert (character.label, character.source) == ("未分类", "unknown")
    multi = routes.classify_route("混合/月落银/夜泊石/01.json")
    assert multi.label == "多材料（夜泊石、月落银）"
    assert multi.source == "lexicon"
    native = routes.classify_route(
        "自定义/清理/01.json", metadata={"info": {"type": "farming"}}
    )
    assert (native.label, native.source) == ("战斗锄地", "native_type")
    counted = routes.classify_route(
        "自定义/清怪/01.json",
        metadata={
            "info": {"type": "collect"},
            "farming_info": {"allow_farming_count": True},
        },
    )
    assert (counted.label, counted.source) == ("战斗锄地", "native_type")
    assert routes.classify_route(None).label == "未分类"


def test_route_catalog_resolves_duplicate_names_in_order_and_reads_metadata(tmp_path):
    root = tmp_path
    auto = root / "User" / "AutoPathing"
    a = auto / "地方特产" / "挪德卡莱" / "月落银" / "同名.json"
    b = auto / "自定义" / "石珀" / "同名.json"
    for path in (a, b):
        path.parent.mkdir(parents=True)
    a.write_text(
        json.dumps({"info": {"items": [{"material": "月落银"}]}}, ensure_ascii=False),
        encoding="utf-8",
    )
    b.write_text('{"info":{"items":[]}}', encoding="utf-8")
    g1 = tmp_path / "g1.json"
    g2 = tmp_path / "g2.json"
    g1.write_text(
        json.dumps(
            {
                "projects": [
                    {"type": "Javascript", "name": "脚本", "folderName": "dir"},
                    {
                        "type": "Pathing",
                        "name": "同名.json",
                        "folderName": "地方特产/挪德卡莱/月落银",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    g2.write_text(
        json.dumps(
            {
                "projects": [
                    {
                        "type": "Pathing",
                        "name": "同名.json",
                        "folderName": "自定义/石珀",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    catalog = routes.RouteCatalog([g1, g2], root=root)
    first = catalog.resolve("同名.json")
    second = catalog.resolve("同名.json")
    assert first.endswith("地方特产/挪德卡莱/月落银/同名.json")
    assert second.endswith("自定义/石珀/同名.json")
    assert catalog.resolve("不存在.json") is None
    assert catalog.metadata(first)["info"]["items"][0]["material"] == "月落银"
    assert catalog.metadata(second) == {"info": {"items": []}}
    assert catalog.metadata("../../outside.json") == {}


def test_worker_catalog_collects_materialized_groups_and_native_references(tmp_path):
    from bettergi_adapter.AutoProxy import AutoProxyTask

    groups = tmp_path / "User" / "ScriptGroup"
    groups.mkdir(parents=True)
    (groups / "材料组.json").write_text(
        json.dumps(
            {
                "projects": [
                    {
                        "type": "Pathing",
                        "name": "月落银.json",
                        "folderName": "地方特产/挪德卡莱/月落银",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    materialized = tmp_path / "materialized.json"
    materialized.write_text(
        json.dumps(
            {
                "projects": [
                    {
                        "type": "Pathing",
                        "name": "自建.json",
                        "folderName": "自定义/月落银",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    config_dir = tmp_path / "User" / "OneDragon"
    config_dir.mkdir(parents=True)
    (config_dir / "原生.json").write_text(
        json.dumps(
            {
                "TaskOrder": ["a", "b"],
                "TaskDefinitions": {"a": "领取邮件", "b": "材料组"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    worker = object.__new__(AutoProxyTask)
    worker.script_root_path = tmp_path
    worker.launch_config_name = "原生"
    worker._materialized_exec_groups = []
    worker._materialized_script_groups = [materialized]

    catalog = worker._build_route_catalog()

    assert catalog.resolve("月落银.json").endswith(
        "地方特产/挪德卡莱/月落银/月落银.json"
    )
    assert catalog.resolve("自建.json").endswith("自定义/月落银/自建.json")
    assert catalog.resolve("领取邮件") is None


def test_worker_route_report_mode_defaults_and_ignores_invalid_value():
    from bettergi_adapter.AutoProxy import AutoProxyTask

    worker = object.__new__(AutoProxyTask)
    worker.cur_user_config = SimpleNamespace(notify=SimpleNamespace())
    worker._reset_route_reporting()
    assert worker.route_report_mode == "跟随通用"
    assert worker.route_report_lines == []
    worker.cur_user_config = SimpleNamespace(
        notify=SimpleNamespace(route_report_mode="未知模式")
    )
    worker._reset_route_reporting()
    assert worker.route_report_mode == "跟随通用"
    worker.cur_user_config = SimpleNamespace(
        notify=SimpleNamespace(route_report_mode="简洁")
    )
    worker._reset_route_reporting()
    assert worker.route_report_mode == "简洁"


def test_worker_collects_route_attempts_across_mas_retry_rounds(tmp_path):
    from bettergi_adapter.AutoProxy import AutoProxyTask

    group = tmp_path / "materialized.json"
    group.write_text(
        json.dumps(
            {
                "projects": [
                    {
                        "type": "Pathing",
                        "name": "月落银.json",
                        "folderName": "地方特产/挪德卡莱/月落银",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    worker = object.__new__(AutoProxyTask)
    worker.script_root_path = tmp_path
    worker.launch_config_name = ""
    worker._materialized_exec_groups = []
    worker._materialized_script_groups = [group]
    runs = [
        SimpleNamespace(
            content=[_project_log("月落银.json", "此追踪脚本未正常走完！")]
        ),
        SimpleNamespace(content=[_project_log("月落银.json", "地图追踪正常结束")]),
    ]

    attempts = worker._collect_route_attempts(runs)

    assert [(step["outcome"], step["category_label"]) for step in attempts] == [
        ("failed", "月落银"),
        ("success", "月落银"),
    ]
    assert routes.route_report_lines(attempts, "简洁") == [
        "【大地图路线】",
        "月落银：1/2",
    ]
    detail = "\n".join(routes.route_report_lines(attempts, "详细"))
    assert "✗ 月落银 · 月落银.json · 失败" in detail
    assert "✓ 月落银 · 月落银.json · 成功" in detail


def test_same_named_routes_resolve_per_round_before_retry_aggregation(tmp_path):
    """首轮只跑到同名 A、重试从头又跑到 A：两次都必须归 A，不能轮转给 B。"""

    from bettergi_adapter.AutoProxy import AutoProxyTask

    group = tmp_path / "duplicates.json"
    group.write_text(
        json.dumps(
            {
                "projects": [
                    {
                        "type": "Pathing",
                        "name": "同名.json",
                        "folderName": "地方特产/挪德卡莱/月落银",
                    },
                    {
                        "type": "Pathing",
                        "name": "同名.json",
                        "folderName": "地方特产/璃月/夜泊石",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    worker = object.__new__(AutoProxyTask)
    worker.script_root_path = tmp_path
    worker.launch_config_name = ""
    worker._materialized_exec_groups = []
    worker._materialized_script_groups = [group]
    runs = [
        SimpleNamespace(content=[_project_log("同名.json", "此追踪脚本未正常走完！")]),
        SimpleNamespace(content=[_project_log("同名.json", "地图追踪正常结束")]),
    ]

    attempts = worker._collect_route_attempts(runs)

    assert [(step["outcome"], step["category_label"]) for step in attempts] == [
        ("failed", "月落银"),
        ("success", "月落银"),
    ]
    assert all("月落银" in step["route_relative_path"] for step in attempts)
    assert routes.route_report_lines(attempts, "简洁")[-1] == "月落银：1/2"


def test_enrich_steps_and_selection_for_each_report_mode():
    steps = [
        {"task": "领取邮件", "ok": True, "outcome": "success"},
        _row("月落银", "success", name="月落银甲.json"),
        _row("月落银", "failed", name="月落银乙.json", issue_text="未正常走完"),
        _row(
            "战斗锄地",
            "partial",
            warning_text="部分完成：战斗次数已达标，但路径未完全走完",
        ),
    ]
    catalog = routes.RouteCatalog()
    enrich_input = [_row("临时", "success")]
    enriched = routes.enrich_route_steps(enrich_input, catalog=catalog)
    assert len(enriched) == 1
    assert enriched[0]["category_label"] == "未分类"
    assert enriched[0]["category_source"] == "unknown"

    for mode in ("跟随通用",):
        display, lines = routes.select_route_reporting(steps, mode)
        assert display == steps
        assert lines == []
    for mode in ("无", "简洁", "详细"):
        display, lines = routes.select_route_reporting(steps, mode)
        assert display == [steps[0]]
    assert routes.route_report_lines(steps, "无") == []

    lines = routes.route_report_lines(steps, "简洁")
    assert lines == [
        "【大地图路线】",
        "月落银：1/2",
        "战斗锄地：0/1",
        "部分完成：1 次",
    ]
    detail = "\n".join(routes.route_report_lines(steps, "详细"))
    assert (
        "✓ 月落银 · 月落银甲.json · 成功 · 21:03:10.000 → 21:05:42.000（2分32秒）"
        in detail
    )
    assert "✗ 月落银 · 月落银乙.json · 失败 · 未正常走完" in detail
    assert "◐ 战斗锄地 · 路线.json · 部分完成（战斗次数已达标" in detail
    assert "领取邮件" not in detail


def test_concise_excludes_skipped_from_denominator_and_non_resource():
    steps = [
        _row("月落银", "success"),
        _row("月落银", "success"),
        _row("月落银", "failed"),
        _row("月落银", "skipped", skip_text="今日上限"),
        _row("成就", "success", eligible=False),
    ]
    assert routes.route_report_lines(steps, "简洁") == [
        "【大地图路线】",
        "月落银：2/3",
        "跳过：1 次",
    ]
    detail = "\n".join(routes.route_report_lines(steps, "详细"))
    assert "⏭ 月落银 · 路线.json · 跳过（今日上限）" in detail
    assert "成就" not in detail


def test_pathing_incomplete_warning_is_failed_not_laundered_by_end_line():
    steps = parse_execution_layer_report(
        _project_log("月落银.json", "此追踪脚本未正常走完！")
    )
    assert len(steps) == 1
    step = steps[0]
    assert step["project_kind"] == "pathing"
    assert step["ok"] is False
    assert step["outcome"] == "failed"
    assert step["issue_text"] == "此追踪脚本未正常走完！"
    assert not step.get("warning_text")
    assert steps_to_push_log(steps)[0][1] == "❌ 失败: 月落银.json"
    assert (
        steps_to_push_log(steps)[1][1]
        == "⚠ 异常: 月落银.json（此追踪脚本未正常走完！）"
    )


def test_pathing_normal_success_and_combat_shortfall():
    success = parse_execution_layer_report(_project_log("正常.json", "地图追踪结束"))[0]
    assert (success["ok"], success["outcome"]) == (True, "success")
    steps = parse_execution_layer_report(
        _project_log(
            "战斗.json",
            "此追踪脚本未正常走完！",
            "实际战斗次数(1)<预期战斗次数（5），判定失败，此次不纳入成功锄地规划的统计上限！",
        )
    )
    failed = steps[0]
    assert (failed["ok"], failed["outcome"]) == (False, "failed")
    assert "实际战斗次数" in failed["issue_text"]
    # 非地图追踪项目里的同名字样不参与路线三态。
    js = parse_execution_layer_report(
        _project_log("日常.js", "此追踪脚本未正常走完！", kind="JS脚本")
    )[0]
    assert js["project_kind"] == "js"
    assert (js["ok"], js["outcome"]) == (True, "success")


def test_pathing_progress_after_incomplete_is_partial_not_success():
    steps = parse_execution_layer_report(
        _project_log(
            "战斗达标部分.json",
            "此追踪脚本未正常走完！",
            "锄地进度:[小怪:8/2000,精英:0/400]",
        )
    )
    partial = steps[0]
    assert (partial["ok"], partial["outcome"]) == (True, "partial")
    assert partial["warning_text"] == "部分完成：战斗次数已达标，但路径未完全走完"
    assert step_state(partial) == "succeeded"
    node = steps_to_push_log(steps)[0][1]
    assert node.startswith("⚠ 异常: 战斗达标部分.json（部分完成：")
    from bettergi_adapter.report import _render_one_dragon_steps

    text = _render_one_dragon_steps(steps)
    assert "◐ 1/1 战斗达标部分.json 部分完成 · 战斗次数已达标，但路径未完全走完" in text


def test_pathing_error_and_missing_end_are_failed_even_with_progress():
    error = parse_execution_layer_report(
        _project_log(
            "异常.json",
            "错误:执行脚本时发生异常: 识别失败",
            "锄地进度:[小怪:8/2000,精英:0/400]",
        )
    )[0]
    assert (error["ok"], error["outcome"]) == (False, "failed")
    assert "识别失败" in error["issue_text"]
    interrupted = parse_execution_layer_report(
        "\n".join(
            [
                _info_header("21:00:00.000"),
                '→ 开始执行地图追踪任务: "中断.json"',
                "[21:00:02.000] [WRN] [inst] Logger",
                "此追踪脚本未正常走完！",
            ]
        )
    )[0]
    assert (interrupted["ok"], interrupted["outcome"]) == (False, "failed")


async def test_statistics_payload_puts_route_block_in_full_and_compact_text():
    from bettergi_adapter.report import build_statistics_payload

    route_lines = ["【大地图路线】", "月落银：5/10"]
    payload = build_statistics_payload(
        title="测试",
        message={
            "user_info": "账号A",
            "start_time": "2026-12-21 21:00:00",
            "end_time": "2026-12-21 21:10:00",
            "user_result": "代理流程完成（有警告）",
            "route_report_text": "\n".join(route_lines),
        },
    )
    assert "\n".join(route_lines) in payload.summary.text
    assert "\n".join(route_lines) in payload.text
    assert payload.text.count("月落银：5/10") == 1
    assert payload.summary.text.count("月落银：5/10") == 1


async def test_proxy_report_appends_route_block_independently_of_push_log_mode(
    monkeypatch,
):
    from contextlib import ExitStack

    from bettergi_adapter import manager

    uid = uuid4()
    expander = object.__new__(manager.BetterGIExpander)
    expander.task_info = SimpleNamespace(mode=manager.TaskMode.AUTO_PROXY)
    expander._ran_account = True
    expander._failed_execution_users = set()
    expander._reports = {uid: ("关闭", ())}
    expander._error_screenshot_reports = {}
    expander._route_reports = {uid: ["【大地图路线】", "月落银：5/10"]}
    expander._update_root = None
    expander.begin_time = "2026-01-01 12:00:00"
    expander._install_access = ExitStack()
    expander.script_info = SimpleNamespace(
        name="测试托管",
        log="",
        set_log=AsyncMock(),
        user_list=[
            SimpleNamespace(
                uid=uid,
                name="账号A",
                status="完成",
                result="代理任务全部完成",
                info=SimpleNamespace(name="账号A", result="代理任务全部完成"),
            )
        ],
    )
    send = AsyncMock()
    monkeypatch.setattr(manager.Notify, "push_proxy_result", send)

    await expander.finish()

    report = send.await_args.kwargs["report"]
    assert report.result.splitlines() == [
        "账号A: 代理任务全部完成",
        "【大地图路线】",
        "月落银：5/10",
    ]
