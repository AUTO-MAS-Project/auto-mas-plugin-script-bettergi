"""自动首领讨伐的首领目录：优先原生路线清单，兼容新旧路径资产并兜底内置清单。

BetterGI 0.69 起在 ``GameTask/AutoBoss/Assets/AutoBossRoutes.json`` 中直接声明首领名
与地区；旧版只有 ``Pathing/{首领}前往.json`` 等扁平资产。测试同时覆盖两代原生布局。
"""

import json
from pathlib import Path

from bettergi_adapter.tools import one_dragon

PATHING_REL = Path("GameTask") / "AutoBoss" / "Assets" / "Pathing"
ROUTES_REL = Path("GameTask") / "AutoBoss" / "Assets" / "AutoBossRoutes.json"


def _assets(root: Path, *file_names: str) -> Path:
    """在临时 BetterGI 根目录里造一份旧版顶层路径资产目录。"""
    pathing = root / PATHING_REL
    pathing.mkdir(parents=True, exist_ok=True)
    for file_name in file_names:
        (pathing / file_name).write_text("{}", encoding="utf-8")
    return pathing


def _routes(root: Path, bosses: list[object]) -> Path:
    """写入新版原生路线清单，返回清单路径。"""
    routes = root / ROUTES_REL
    routes.parent.mkdir(parents=True, exist_ok=True)
    routes.write_text(
        json.dumps({"bosses": bosses}, ensure_ascii=False), encoding="utf-8"
    )
    return routes


def _categorized_assets(root: Path, *relative_paths: str) -> Path:
    """在 0.69+ 的 Pathing/{走法}/{首领}.json 子目录里写入资产。"""
    pathing = root / PATHING_REL
    for relative in relative_paths:
        asset = pathing / relative
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.write_text("{}", encoding="utf-8")
    return pathing


def _builtin_names() -> list[str]:
    """内置清单（地区 → 首领）按声明顺序展开。"""
    return [name for names in one_dragon._AUTO_BOSS_REGIONS.values() for name in names]


def test_native_routes_include_new_boss_with_country_and_manifest_order(tmp_path):
    routes = _routes(
        tmp_path,
        [
            {
                "name": "嵌合海盘兽",
                "country": "至冬",
                "approach": [{"type": "pathing"}],
            },
            {"name": "急冻树", "country": "蒙德"},
            {"name": "某新地区首领", "country": "新地区"},
        ],
    )
    # 新版原生资产与路线清单同时存在时必须走清单，不能继续按静态地区表重排。
    _categorized_assets(tmp_path, "normal/嵌合海盘兽.json", "normal/急冻树.json")

    source, items = one_dragon.scan_auto_boss_catalog(tmp_path)

    assert source == str(routes)
    assert items == [
        {"name": "嵌合海盘兽", "region": "至冬"},
        {"name": "急冻树", "region": "蒙德"},
        {"name": "某新地区首领", "region": "新地区"},
    ]
    assert items == one_dragon.scan_auto_boss_catalog(tmp_path)[1]


def test_native_routes_skip_invalid_entries_and_duplicates(tmp_path):
    _routes(
        tmp_path,
        [
            {"name": " 急冻树 ", "country": " 蒙德 "},
            {"name": "急冻树", "country": "重复项"},
            {"name": "无地区首领"},
            {"name": 123, "country": "数值名"},
            {"name": "   ", "country": "空白名"},
            "not-an-object",
            {"name": "嵌合海盘兽", "country": "至冬"},
        ],
    )

    _source, items = one_dragon.scan_auto_boss_catalog(tmp_path)

    assert items == [
        {"name": "急冻树", "region": "蒙德"},
        {"name": "无地区首领", "region": one_dragon._AUTO_BOSS_UNGROUPED_REGION},
        {"name": "嵌合海盘兽", "region": "至冬"},
    ]


def test_broken_native_routes_fall_back_to_categorized_pathing(tmp_path):
    routes = tmp_path / ROUTES_REL
    routes.parent.mkdir(parents=True, exist_ok=True)
    routes.write_text("{broken", encoding="utf-8")
    pathing = _categorized_assets(
        tmp_path,
        "normal/急冻树.json",
        "normal/纯水精灵.json",
        "force_tp/蕴光月守宫.json",
        "km/蕴光月守宫.json",
        "after_fight/重拳出击鸭.json",
        "normal/嵌合海盘兽.json",
        "normal/README.txt",
    )

    source, items = one_dragon.scan_auto_boss_catalog(tmp_path)

    assert source == str(pathing)
    assert items == [
        {"name": "急冻树", "region": "蒙德"},
        {"name": "纯水精灵", "region": "璃月"},
        {"name": "蕴光月守宫", "region": "挪德卡莱"},
        {"name": "重拳出击鸭", "region": "挪德卡莱"},
        {"name": "嵌合海盘兽", "region": one_dragon._AUTO_BOSS_UNGROUPED_REGION},
    ]


def test_scan_groups_by_region_in_declaration_order(tmp_path):
    pathing = _assets(
        tmp_path,
        "急冻树前往.json",
        "重拳出击鸭战斗后快速前往.json",
        "游雪的护刃前往.json",
    )

    source, items = one_dragon.scan_auto_boss_catalog(tmp_path)

    assert source == str(pathing)
    # 顺序跟地区声明顺序（蒙德 → 挪德卡莱 → 至冬），不是文件名字典序
    assert [(item["name"], item["region"]) for item in items] == [
        ("急冻树", "蒙德"),
        ("重拳出击鸭", "挪德卡莱"),
        ("游雪的护刃", "至冬"),
    ]


def test_scan_merges_variants_and_lists_unknown_bosses(tmp_path):
    _assets(
        tmp_path,
        "蕴光月守宫强制传送.json",
        "蕴光月守宫键鼠前往.json",
        "某新首领前往.json",
        "另一新首领.json",  # 后缀不认识，猜不出首领名
    )

    _source, items = one_dragon.scan_auto_boss_catalog(tmp_path)
    names = [item["name"] for item in items]
    regions = {item["name"]: item["region"] for item in items}

    # 同一首领的多套走法只列一次
    assert names.count("蕴光月守宫") == 1
    assert regions["蕴光月守宫"] == "挪德卡莱"
    # 未收录的新首领照样列出（BGI 升级后无需改代码）
    assert regions["某新首领"] == one_dragon._AUTO_BOSS_UNGROUPED_REGION
    # 后缀不认识时宁可漏列，也不造出 BGI 认不得的名字
    assert "另一新首领" not in names


def test_scan_falls_back_to_builtin_list_without_assets(tmp_path):
    for root in (tmp_path, tmp_path / "empty"):
        root.mkdir(exist_ok=True)
        source, items = one_dragon.scan_auto_boss_catalog(root)

        assert source == ""
        assert [item["name"] for item in items] == _builtin_names()
        assert all(item["region"] for item in items)


def test_scan_falls_back_when_every_asset_suffix_is_unknown(tmp_path):
    # 目录在、但一个名字都认不出来：回落内置清单，否则「选择首领」会整块空掉
    _assets(tmp_path, "另一新首领.json")

    source, items = one_dragon.scan_auto_boss_catalog(tmp_path)

    assert source == ""
    assert [item["name"] for item in items] == _builtin_names()


def test_scan_falls_back_to_builtin_list_without_root():
    source, items = one_dragon.scan_auto_boss_catalog(None)

    assert source == ""
    assert [item["name"] for item in items] == _builtin_names()
    assert all(item["region"] for item in items)


def test_read_auto_boss_catalog_falls_back_when_root_unset(monkeypatch):
    from types import SimpleNamespace

    from bettergi_adapter import api_service

    script_config = SimpleNamespace(info=SimpleNamespace(root_path=None))
    monkeypatch.setattr(
        api_service, "_bettergi_script_config", lambda _sid: script_config
    )

    source, items = api_service.read_auto_boss_catalog("script-id")

    assert source == ""
    assert [item["name"] for item in items] == _builtin_names()


def test_builtin_boss_picker_labels_have_locales():
    """The API/asset name stays Chinese, but each known label must resolve in the picker."""
    _, bosses = one_dragon.scan_auto_boss_catalog(None)
    locale_dir = Path(one_dragon.__file__).resolve().parents[1] / "i18n"
    for path in sorted(locale_dir.glob("*.json")):
        messages = json.loads(path.read_text(encoding="utf-8"))
        for row in bosses:
            raw = f"{row['name']}-{row['region']}"
            key = f"plugins.bettergi_adapter.panel.editor.setting.{raw}"
            label = messages[key]
            assert label.strip(), (path.stem, key)
            if path.stem == "en-US":
                assert row["name"] not in label and row["region"] not in label, key
