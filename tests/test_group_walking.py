"""自定义 ScriptGroup 地图追踪行走配置：原生字段、owner 副本、校验与运行时收口。"""

from __future__ import annotations

import copy
import json
import uuid
from pathlib import Path

import pytest

from bettergi_adapter import api_service
from bettergi_adapter.tools import (
    autofight,
    group_walking,
    one_dragon,
    one_dragon_bridge,
)


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _ids():
    return str(uuid.uuid4()), str(uuid.uuid4())


def _native_group(root: Path, name: str = "walk", **pathing_updates):
    pathing = {
        "enabled": True,
        "autoPickEnabled": True,
        "partyName": "",
        "recoverTiming": 0,
        "onlyInTeleportRecover": False,
        "autoFightEnabled": True,
        "autoFightConfig": {"timeout": 120, "unknownFight": "keep"},
        "unknownWalkingKey": {"keep": True},
    }
    pathing.update(pathing_updates)
    group = {
        "name": name,
        "index": 3,
        "upstreamExtension": {"keep": True},
        "config": {
            "pathingConfig": pathing,
            "shellConfig": {"timeout": 60},
            "enableShellConfig": False,
        },
        "projects": [
            {"name": "route.json", "folderName": "routes", "type": "Pathing"},
            {
                "name": "demo",
                "folderName": "Demo",
                "type": "Javascript",
                "jsScriptSettingsObject": {"x": True},
            },
        ],
    }
    _write_json(root / "User" / "ScriptGroup" / f"{name}.json", group)
    return group


def _owner_path(tmp_path: Path, sid: str, owner: str, name: str) -> Path:
    return (
        tmp_path
        / "data"
        / sid
        / owner
        / "ScriptGroup"
        / f"{one_dragon.per_user_copy_name(name)}.json"
    )


def test_view_defaults_capabilities_and_no_write_on_read(tmp_path):
    sid, uid = _ids()
    route = tmp_path / "User" / "AutoPathing" / "routes" / "daily.json"
    _write_json(route, {"positions": []})
    js = tmp_path / "User" / "JsScript" / "Demo" / "main.js"
    js.parent.mkdir(parents=True)
    js.write_text("// demo", encoding="utf-8")
    (js.parent / "manifest.json").write_text(
        '{"name":"Demo","main":"main.js"}', encoding="utf-8"
    )

    view = group_walking.read_group_walking(tmp_path, sid, uid, "routes/daily")
    assert view["source"] == "synthetic"
    assert view["editable"] is True
    assert view["autoFightEnabled"] is True
    assert view["capabilities"]["hasPathing"] is True
    assert view["capabilities"]["hasJavascript"] is False
    assert view["invalidFields"] == {}
    assert (
        view["values"]["enabled"] is False
    )  # 直接路径行默认跟随原生独立运行的全局回退
    assert view["values"]["distance"] == 45
    assert view["values"]["approachStopDistance"] == 25
    assert view["values"]["hurryOnAvatar"] == ""
    assert view["values"]["travelMode"] == "精准靠近"
    assert view["values"]["recoverTiming"] == 0
    assert (view["values"]["teamMode"], view["values"]["teamName"]) == ("native", "")
    assert list((tmp_path / "data").rglob("*.json")) == []

    js_view = group_walking.read_group_walking(tmp_path, sid, uid, "Demo")
    assert js_view["source"] == "synthetic"
    assert js_view["capabilities"] == {
        "hasPathing": False,
        "hasJavascript": True,
        "hasKeyMouse": False,
        "hasShell": False,
    }
    assert js_view["values"]["enabled"] is True
    assert list((tmp_path / "data").rglob("*.json")) == []


def test_native_view_uses_real_native_shape_and_reports_invalid_without_rewriting(
    tmp_path,
):
    sid, uid = _ids()
    _native_group(
        tmp_path,
        distance=60,
        approachStopDistance=30,
        mainAvatarIndex="1",
        guardianAvatarIndex="4",
        guardianElementalSkillSecondInterval="13.5",
        guardianElementalSkillLongPress=True,
        hurryOnAvatar="自动",
        hurryOnFrameInterval=80,
        travelMode="连续赶路",
        autoRunEnabled=False,
        unknownWalkingKey={"keep": True},
    )
    native = tmp_path / "User" / "ScriptGroup" / "walk.json"
    before = native.read_bytes()
    view = group_walking.read_group_walking(tmp_path, sid, uid, "walk")
    assert view["source"] == "native"
    assert view["values"]["distance"] == 60
    assert view["values"]["mainAvatarIndex"] == "1"
    assert view["values"]["guardianElementalSkillSecondInterval"] == "13.5"
    assert view["values"]["hurryOnAvatar"] == "自动"
    assert view["values"]["travelMode"] == "连续赶路"
    assert view["values"]["autoRunEnabled"] is False
    assert view["values"]["recoverTiming"] == 0
    assert view["capabilities"]["hasPathing"] is True
    assert view["capabilities"]["hasJavascript"] is True
    assert view["invalidFields"] == {}
    assert list((tmp_path / "data").rglob("*.json")) == []
    assert native.read_bytes() == before

    _native_group(
        tmp_path,
        name="broken",
        mainAvatarIndex="9",
        travelMode="飞过去",
        recoverTiming=7,
    )
    broken = group_walking.read_group_walking(tmp_path, sid, uid, "broken")
    assert {"mainAvatarIndex", "travelMode", "recoverTiming"} <= set(
        broken["invalidFields"]
    )
    assert broken["values"]["distance"] == 45


def test_recover_timing_migrates_legacy_and_write_mirrors_legacy_bool(tmp_path):
    sid, uid = _ids()
    _native_group(
        tmp_path, name="legacy", recoverTiming=None, onlyInTeleportRecover=True
    )
    # None 等同缺失/null：回读由旧布尔迁移，不因读取写盘。
    path = tmp_path / "User" / "ScriptGroup" / "legacy.json"
    before = path.read_bytes()
    view = group_walking.read_group_walking(tmp_path, sid, uid, "legacy")
    assert view["values"]["recoverTiming"] == 1
    assert path.read_bytes() == before

    saved = group_walking.write_group_walking(
        tmp_path, sid, uid, "legacy", {"recoverTiming": "Never"}
    )
    assert saved["values"]["recoverTiming"] == 2
    owner = _read_json(_owner_path(tmp_path, sid, uid, "legacy"))
    assert owner["config"]["pathingConfig"]["recoverTiming"] == 2
    assert owner["config"]["pathingConfig"]["onlyInTeleportRecover"] is False

    # 新枚举存在时必须优先于旧布尔（即使二者被外部工具写成冲突值）。
    saved = group_walking.write_group_walking(
        tmp_path, sid, uid, "legacy", {"recoverTiming": 1}
    )
    owner = _read_json(_owner_path(tmp_path, sid, uid, "legacy"))
    owner["config"]["pathingConfig"]["onlyInTeleportRecover"] = False
    _write_json(_owner_path(tmp_path, sid, uid, "legacy"), owner)
    assert (
        group_walking.read_group_walking(tmp_path, sid, uid, "legacy")["values"][
            "recoverTiming"
        ]
        == 1
    )
    assert saved["values"]["recoverTiming"] == 1


def test_partial_save_creates_only_owner_copy_and_preserves_everything_else(tmp_path):
    sid, uid = _ids()
    native_group = _native_group(tmp_path, partyName="原生队")
    native = tmp_path / "User" / "ScriptGroup" / "walk.json"
    before = native.read_bytes()
    read_view = group_walking.read_group_walking(tmp_path, sid, uid, "walk")
    assert read_view["source"] == "native"
    assert read_view["values"]["teamMode"] == "fixed"
    assert read_view["values"]["teamName"] == "原生队"

    saved = group_walking.write_group_walking(
        tmp_path,
        sid,
        uid,
        "walk",
        {
            "distance": 80,
            "hurryOnAvatar": "玛薇卡",
            "mwkJumpFlyEnabled": True,
            "autoPickEnabled": False,
            "unknownInput": "ignored",
        },
        expected_revision=read_view["revision"],
    )
    assert saved["source"] == "owner"
    assert saved["revision"] != read_view["revision"]
    assert saved["values"]["distance"] == 80
    assert saved["values"]["approachStopDistance"] == 25
    assert saved["values"]["mwkJumpFlyDistance"] == 81
    assert saved["values"]["autoPickEnabled"] is False
    assert native.read_bytes() == before
    owner = _read_json(_owner_path(tmp_path, sid, uid, "walk"))
    pathing = owner["config"]["pathingConfig"]
    assert pathing["distance"] == 80
    # approach 的原生默认 25 不大于新 distance=80：不凭空补写这个缺失键。
    assert "approachStopDistance" not in pathing
    assert pathing["mwkJumpFlyDistance"] == 81
    assert pathing["unknownWalkingKey"] == {"keep": True}
    assert "unknownInput" not in pathing
    assert pathing["autoFightConfig"] == {
        "timeout": 120,
        "unknownFight": "keep",
    }
    assert owner["upstreamExtension"] == {"keep": True}
    assert owner["config"]["shellConfig"] == {"timeout": 60}
    assert owner["projects"] == native_group["projects"]
    # 没提交的字段保持原值/原缺失状态，不用适配层模板回填全表。
    assert "autoSkipEnabled" not in pathing
    assert "jsScriptUseEnabled" not in pathing
    assert "TaskCycleConfig" not in pathing


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"enabled": "maybe"}, "enabled"),
        ({"mainAvatarIndex": "5"}, "mainAvatarIndex"),
        ({"guardianAvatarIndex": 0}, "guardianAvatarIndex"),
        ({"travelMode": "飞过去"}, "travelMode"),
        ({"hurryOnAvatar": "未知角色"}, "hurryOnAvatar"),
        (
            {"guardianElementalSkillSecondInterval": "abc"},
            "guardianElementalSkillSecondInterval",
        ),
        (
            {"guardianElementalSkillSecondInterval": -1},
            "guardianElementalSkillSecondInterval",
        ),
        ({"mwkJumpFlyIntervalSeconds": 0}, "mwkJumpFlyIntervalSeconds"),
        ({"mwkJumpFlyIntervalSeconds": float("inf")}, "mwkJumpFlyIntervalSeconds"),
        ({"useGadgetIntervalMs": -1}, "useGadgetIntervalMs"),
        ({"distance": -1}, "distance"),
        ({"hurryOnFrameInterval": 151}, "hurryOnFrameInterval"),
        ({"mwkJumpFlySprintCount": -1}, "mwkJumpFlySprintCount"),
        ({"recoverTiming": 3}, "recoverTiming"),
        ({"recoverTiming": True}, "recoverTiming"),
        ({"approachStopDistance": 46}, "approachStopDistance"),
        ({"mwkJumpFlyDistance": 45}, "mwkJumpFlyDistance"),
        ({"teamMode": "rainbow"}, "teamMode"),
        ({"teamMode": "fixed", "teamName": "   "}, "teamName"),
        ({"teamName": 9}, "teamName"),
    ],
)
def test_invalid_settings_are_rejected_atomically(tmp_path, patch, message):
    sid, uid = _ids()
    _native_group(tmp_path)
    native = tmp_path / "User" / "ScriptGroup" / "walk.json"
    before = native.read_bytes()
    # 同时带一个合法改动，确认失败时不会留下部分写入。
    with pytest.raises(ValueError, match=message):
        group_walking.write_group_walking(tmp_path, sid, uid, "walk", patch)
    assert native.read_bytes() == before
    assert list((tmp_path / "data").rglob("*.json")) == []


def test_distance_relationships_auto_adjust_like_native_and_explicit_values_stay_strict(
    tmp_path,
):
    sid, uid = _ids()
    _native_group(tmp_path)
    saved = group_walking.write_group_walking(
        tmp_path, sid, uid, "walk", {"distance": 20}
    )
    assert saved["values"]["distance"] == 20
    assert saved["values"]["approachStopDistance"] == 20
    assert saved["values"]["mwkJumpFlyDistance"] == 75
    saved = group_walking.write_group_walking(
        tmp_path, sid, uid, "walk", {"distance": 90}
    )
    assert saved["values"]["mwkJumpFlyDistance"] == 91
    assert saved["values"]["approachStopDistance"] == 20
    saved = group_walking.write_group_walking(
        tmp_path,
        sid,
        uid,
        "walk",
        {"distance": 50, "approachStopDistance": 40, "mwkJumpFlyDistance": 60},
    )
    assert saved["values"]["approachStopDistance"] == 40
    assert saved["values"]["mwkJumpFlyDistance"] == 60
    with pytest.raises(ValueError, match="approachStopDistance"):
        group_walking.write_group_walking(
            tmp_path, sid, uid, "walk", {"approachStopDistance": 51}
        )
    with pytest.raises(ValueError, match="mwkJumpFlyDistance"):
        group_walking.write_group_walking(
            tmp_path, sid, uid, "walk", {"mwkJumpFlyDistance": 50}
        )


def test_all_first_release_fields_roundtrip_and_hidden_values_are_preserved(tmp_path):
    sid, uid = _ids()
    _native_group(tmp_path)
    settings = {
        "enabled": True,
        "autoPickEnabled": False,
        "useGadgetIntervalMs": 1500,
        "recoverTiming": 1,
        "autoRunEnabled": False,
        "autoSkipEnabled": False,
        "isVisitStatueBeforeSwitchParty": True,
        "mainAvatarIndex": "2",
        "guardianAvatarIndex": "4",
        "guardianElementalSkillSecondInterval": 12.5,
        "guardianElementalSkillLongPress": True,
        "travelMode": "连续赶路",
        "distance": 70,
        "approachStopDistance": 33,
        "hurryOnAvatar": "闲云",
        "hurryOnFrameInterval": 90,
        "switchToWalkEnabled": True,
        "mwkJumpFlyEnabled": False,
        "mwkJumpFlyDistance": 88,
        "mwkJumpFlyIntervalSeconds": 0.75,
        "mwkDisableSprintEnabled": True,
        "mwkJumpFlySprintCount": 3,
    }
    saved = group_walking.write_group_walking(tmp_path, sid, uid, "walk", settings)
    values = saved["values"]
    for key, expected in settings.items():
        if key == "guardianElementalSkillSecondInterval":
            assert values[key] == "12.5"
        else:
            assert values[key] == expected
    assert saved["invalidFields"] == {}

    # 切换到空赶路角色不会擦除隐藏的玛薇卡/闲云专用值。
    group_walking.write_group_walking(tmp_path, sid, uid, "walk", {"hurryOnAvatar": ""})
    raw = _read_json(_owner_path(tmp_path, sid, uid, "walk"))["config"]["pathingConfig"]
    assert raw["hurryOnAvatar"] == ""
    assert raw["mwkJumpFlyDistance"] == 88
    assert raw["mwkJumpFlyIntervalSeconds"] == 0.75
    assert raw["switchToWalkEnabled"] is True


def test_revision_rejects_stale_edit_and_lock_is_reentrant(tmp_path):
    sid, uid = _ids()
    _native_group(tmp_path)
    first = group_walking.read_group_walking(tmp_path, sid, uid, "walk")
    second = copy.deepcopy(first)
    saved = group_walking.write_group_walking(
        tmp_path,
        sid,
        uid,
        "walk",
        {"distance": 50},
        expected_revision=first["revision"],
    )
    before = _owner_path(tmp_path, sid, uid, "walk").read_bytes()
    with pytest.raises(ValueError, match="重新加载"):
        group_walking.write_group_walking(
            tmp_path,
            sid,
            uid,
            "walk",
            {"distance": 55},
            expected_revision=second["revision"],
        )
    assert _owner_path(tmp_path, sid, uid, "walk").read_bytes() == before
    assert saved["values"]["distance"] == 50
    lock = one_dragon.script_group_write_lock(sid, uid, "walk")
    with lock:
        with lock:  # RLock：组合入口可重入，不会自锁死。
            pass


def test_instance_and_owner_scopes_do_not_leak(tmp_path):
    sid, uid = _ids()
    other_uid = str(uuid.uuid4())
    _native_group(tmp_path, name="regular")
    native = tmp_path / "User" / "ScriptGroup" / "regular.json"
    before = native.read_bytes()

    inherited = group_walking.read_group_walking(
        tmp_path, sid, uid, "regular-49", source_name="regular"
    )
    assert inherited["source"] == "native"
    assert inherited["values"]["distance"] == 45
    group_walking.write_group_walking(
        tmp_path, sid, uid, "regular-49", {"distance": 66}, source_name="regular"
    )
    assert native.read_bytes() == before
    assert not _owner_path(tmp_path, sid, uid, "regular").exists()
    assert _owner_path(tmp_path, sid, uid, "regular-49").is_file()
    assert (
        _read_json(_owner_path(tmp_path, sid, uid, "regular-49"))["name"]
        == "regular-49"
    )
    assert (
        group_walking.read_group_walking(
            tmp_path, sid, uid, "regular", source_name="regular"
        )["values"]["distance"]
        == 45
    )

    group_walking.write_group_walking(
        tmp_path,
        sid,
        uid,
        "regular",
        {"distance": 51},
        owner="Default",
    )
    assert _owner_path(tmp_path, sid, "Default", "regular").is_file()
    assert (
        _read_json(_owner_path(tmp_path, sid, "Default", "regular"))["config"][
            "pathingConfig"
        ]["distance"]
        == 51
    )
    assert (
        group_walking.read_group_walking(
            tmp_path, sid, other_uid, "regular", owner=other_uid
        )["values"]["distance"]
        == 45
    )
    assert not _owner_path(tmp_path, sid, other_uid, "regular").exists()
    assert native.read_bytes() == before


def test_direct_route_alias_write_read_and_legacy_js_default_are_stable(tmp_path):
    sid, uid = _ids()
    route_name = "矿物/测试路线/富集.json"
    route = tmp_path / "User" / "AutoPathing" / "矿物" / "测试路线" / "富集.json"
    _write_json(route, {"positions": []})
    js = tmp_path / "User" / "JsScript" / "Demo" / "main.js"
    js.parent.mkdir(parents=True)
    js.write_text("// demo", encoding="utf-8")
    (js.parent / "manifest.json").write_text('{"name":"Demo"}', encoding="utf-8")
    native = tmp_path / "User" / "AutoPathing" / "route.json"
    _write_json(native, {"positions": []})

    view = group_walking.read_group_walking(tmp_path, sid, uid, route_name)
    assert view["source"] == "synthetic"
    assert view["values"]["enabled"] is False
    saved = group_walking.write_group_walking(
        tmp_path, sid, uid, route_name, {"enabled": True, "distance": 66}
    )
    alias = one_dragon.per_user_copy_name(route_name)
    assert alias.startswith("MAS-路径-")
    assert _owner_path(tmp_path, sid, uid, route_name).is_file()
    assert saved["source"] == "owner"
    assert saved["values"]["distance"] == 66
    assert _read_json(native) == {"positions": []}
    assert _read_json(route) == {"positions": []}

    # 已有 JS 单项目模版（含旧 AutoFight 默认）保持原样，避免改变存量 JS 行的行为。
    js_view = group_walking.read_group_walking(tmp_path, sid, uid, "Demo")
    assert js_view["values"]["enabled"] is True
    assert js_view["autoFightEnabled"] is True

    with pytest.raises(ValueError, match="不存在"):
        group_walking.read_group_walking(tmp_path, sid, uid, "missing")
    with pytest.raises(ValueError, match="切号"):
        group_walking.read_group_walking(tmp_path, sid, uid, "MAS切换账号")
    assert list((tmp_path / "data").rglob("*.json")) == [
        _owner_path(tmp_path, sid, uid, route_name)
    ]


def test_team_selection_sets_enabled_and_disabled_group_stays_dormant_until_reenabled(
    tmp_path,
):
    sid, uid = _ids()
    _native_group(tmp_path, enabled=False)

    saved = group_walking.write_group_walking(
        tmp_path, sid, uid, "walk", {"teamMode": "fixed", "teamName": " 主队 "}
    )
    assert saved["values"]["enabled"] is True
    assert saved["values"]["teamMode"] == "fixed"
    assert saved["values"]["teamName"] == "主队"
    owner = _read_json(_owner_path(tmp_path, sid, uid, "walk"))
    assert owner["masTeamSelection"] == {"mode": "fixed"}
    assert owner["config"]["pathingConfig"]["partyName"] == "主队"
    assert owner["config"]["pathingConfig"]["autoFightConfig"] == {
        "timeout": 120,
        "unknownFight": "keep",
    }
    active = autofight.materialize_group_team(owner, "通用队")
    assert active["pathingConfig"]["enabled"] is True
    assert active["pathingConfig"]["partyName"] == "主队"

    off = group_walking.write_group_walking(
        tmp_path, sid, uid, "walk", {"enabled": False}
    )
    assert off["values"]["enabled"] is False
    assert off["values"]["teamMode"] == "fixed"
    owner = _read_json(_owner_path(tmp_path, sid, uid, "walk"))
    assert owner["masTeamSelection"] == {"mode": "fixed"}
    assert autofight.materialize_group_team(owner, "通用队") is owner["config"]
    # AutoFight/高级策略不能绕过休眠开关偷偷启用整份组配置。
    strategy = {"name": "测试", "settings": {"custom": {"timeout": 99}}}
    assert (
        autofight.apply_advanced_strategy_to_group(owner["config"], strategy)
        is owner["config"]
    )

    on = group_walking.write_group_walking(
        tmp_path, sid, uid, "walk", {"enabled": True}
    )
    assert on["values"]["enabled"] is True
    owner = _read_json(_owner_path(tmp_path, sid, uid, "walk"))
    assert (
        autofight.materialize_group_team(owner, "通用队")["pathingConfig"]["partyName"]
        == "主队"
    )

    inherit = group_walking.write_group_walking(
        tmp_path, sid, uid, "walk", {"enabled": False, "teamMode": "inherit"}
    )
    assert inherit["values"]["enabled"] is False
    assert inherit["values"]["teamMode"] == "inherit"
    owner = _read_json(_owner_path(tmp_path, sid, uid, "walk"))
    assert owner["masTeamSelection"] == {"mode": "inherit"}
    assert autofight.materialize_group_team(owner, "通用队") is owner["config"]
    enabled_inherit = group_walking.write_group_walking(
        tmp_path, sid, uid, "walk", {"enabled": True}
    )
    assert enabled_inherit["values"]["teamMode"] == "inherit"
    owner = _read_json(_owner_path(tmp_path, sid, uid, "walk"))
    assert (
        autofight.materialize_group_team(owner, " 通用队 ")["pathingConfig"][
            "partyName"
        ]
        == "通用队"
    )

    team_only = group_walking.write_group_walking(
        tmp_path, sid, uid, "walk", {"teamMode": "keep"}
    )
    assert team_only["values"]["enabled"] is True
    owner = _read_json(_owner_path(tmp_path, sid, uid, "walk"))
    assert (
        autofight.materialize_group_team(owner, "通用队")["pathingConfig"]["partyName"]
        == ""
    )
    native = group_walking.write_group_walking(
        tmp_path, sid, uid, "walk", {"teamMode": "native"}
    )
    assert native["values"]["teamMode"] == "native"
    assert "masTeamSelection" not in _read_json(_owner_path(tmp_path, sid, uid, "walk"))


def test_autofight_enable_links_to_walking_view_and_writer_persists_team_enable(
    tmp_path,
):
    sid, uid = _ids()
    _native_group(tmp_path, enabled=False, partyName="", autoFightEnabled=False)
    autofight.write_group_autofight(tmp_path, sid, uid, "walk", {"timeout": 180})
    view = group_walking.read_group_walking(tmp_path, sid, uid, "walk")
    assert view["values"]["enabled"] is False
    assert view["autoFightEnabled"] is False
    # 部分 AutoFight 保存不会打开总开关；显式开启才会联动。
    autofight.write_group_autofight(
        tmp_path, sid, uid, "walk", {"autoFightEnabled": True}
    )
    view = group_walking.read_group_walking(tmp_path, sid, uid, "walk")
    assert view["values"]["enabled"] is True
    assert view["autoFightEnabled"] is True
    assert view["values"]["distance"] == 45
    # 通过行走页关闭后，AutoFight 子配置值保留但整组休眠。
    off = group_walking.write_group_walking(
        tmp_path, sid, uid, "walk", {"enabled": False}
    )
    assert off["autoFightEnabled"] is True
    owner = _read_json(_owner_path(tmp_path, sid, uid, "walk"))
    assert owner["config"]["pathingConfig"]["autoFightConfig"]["timeout"] == 180
    assert autofight.materialize_group_team(owner, "通用队") is owner["config"]

    # 通过旧 AutoFight API 选 inherit，保存时就打开，而不是运行时反写。
    autofight.write_group_autofight(tmp_path, sid, uid, "walk", {"teamMode": "inherit"})
    owner = _read_json(_owner_path(tmp_path, sid, uid, "walk"))
    assert owner["config"]["pathingConfig"]["enabled"] is True
    assert owner["masTeamSelection"] == {"mode": "inherit"}
    assert (
        group_walking.read_group_walking(tmp_path, sid, uid, "walk")["values"][
            "enabled"
        ]
        is True
    )


def test_execution_segments_and_native_materialization_keep_walking_fields(tmp_path):
    sid, uid = _ids()
    route = tmp_path / "User" / "AutoPathing" / "myroute.json"
    _write_json(route, {"positions": []})
    queue = [{"kind": "pathing", "name": "myroute", "step": "myroute", "enabled": True}]
    kinds = frozenset({"js", "pathing", "scriptgroup", "keymouse"})
    # 首次解析为原生独立回退语义，写入 owner 后再次读取以 owner 为准。
    first = one_dragon.resolve_custom_group(tmp_path, sid, uid, "myroute", "myroute")
    assert first["config"]["pathingConfig"]["enabled"] is False
    assert first["config"]["pathingConfig"]["autoFightConfig"]["timeout"] == 120
    group_walking.write_group_walking(
        tmp_path,
        sid,
        uid,
        "myroute",
        {
            "enabled": True,
            "distance": 68,
            "approachStopDistance": 30,
            "hurryOnAvatar": "玛薇卡",
            "travelMode": "连续赶路",
            "recoverTiming": 1,
            "mainAvatarIndex": "3",
        },
    )
    segments = one_dragon_bridge.build_execution_segments(
        tmp_path, sid, uid, queue, [], kinds
    )
    pathing = segments[0]["config"]["pathingConfig"]
    assert pathing["enabled"] is True
    assert pathing["distance"] == 68
    assert pathing["approachStopDistance"] == 30
    assert pathing["hurryOnAvatar"] == "玛薇卡"
    assert pathing["travelMode"] == "连续赶路"
    assert pathing["recoverTiming"] == 1
    assert pathing["mainAvatarIndex"] == "3"
    assert pathing["autoFightConfig"]["timeout"] == 120
    assert segments[0]["projects"][0]["type"] == "Pathing"

    # 另一条非执行层承接路径：owner 复制到原生承接槽时完整字段不变。
    slot = {
        "TaskDefinitions": {"u": "myroute"},
        "TaskOrder": ["u"],
        "TaskEnabledList": {"u": True},
    }
    materialized = one_dragon.materialize_user_script_groups(tmp_path, sid, uid, slot)
    assert len(materialized) == 1
    native_copy = _read_json(materialized[0])
    assert native_copy["config"]["pathingConfig"]["distance"] == 68
    assert native_copy["config"]["pathingConfig"]["recoverTiming"] == 1
    assert native_copy["config"]["pathingConfig"]["autoFightConfig"]["timeout"] == 120
    assert native_copy["name"].startswith(
        f"MAS-{uid.replace('-', '')[:8]}-自定义配置组"
    )


def test_same_name_js_directory_wins_over_native_group_like_execution(tmp_path):
    """同名 JS 与原生配置组并存：编辑保存不能让实际执行的项目集合发生变化。"""

    sid, uid = _ids()
    native_group = _native_group(tmp_path, name="SameName", distance=99)
    native_path = tmp_path / "User" / "ScriptGroup" / "SameName.json"
    native_before = native_path.read_bytes()
    script_dir = tmp_path / "User" / "JsScript" / "SameName"
    script_dir.mkdir(parents=True)
    (script_dir / "main.js").write_text("// same-name js", encoding="utf-8")
    (script_dir / "manifest.json").write_text(
        '{"name":"SameName","main":"main.js"}', encoding="utf-8"
    )

    # 执行侧 resolveKind / resolve_custom_group 先认 JS；只读视图必须返回同一个合成组。
    view = group_walking.read_group_walking(tmp_path, sid, uid, "SameName")
    assert view["source"] == "synthetic"
    assert view["capabilities"]["hasJavascript"] is True
    assert view["capabilities"]["hasPathing"] is False
    assert view["values"]["distance"] == 45  # 不是同名原生组的 distance=99
    assert list((tmp_path / "data").rglob("*.json")) == []
    assert native_path.read_bytes() == native_before

    saved = group_walking.write_group_walking(
        tmp_path, sid, uid, "SameName", {"distance": 66}
    )
    assert saved["values"]["distance"] == 66
    assert native_path.read_bytes() == native_before
    owner = _read_json(_owner_path(tmp_path, sid, uid, "SameName"))
    assert owner["projects"] == [
        {
            "name": "SameName",
            "folderName": "SameName",
            "index": 1,
            "type": "Javascript",
            "status": "Enabled",
            "schedule": "Daily",
            "runNum": 1,
            "allowJsNotification": True,
            "allowJsHTTPHash": "",
        }
    ]
    assert owner["projects"] != native_group["projects"]
    # 保存行走值后，实际执行解析仍得到 JS 项目（而不是原生组的两条项目）。
    built = one_dragon_bridge.build_execution_segments(
        tmp_path,
        sid,
        uid,
        [{"kind": "js", "name": "SameName", "step": "SameName", "enabled": True}],
        [],
        frozenset({"js", "pathing", "scriptgroup", "keymouse"}),
    )
    assert len(built) == 1
    assert built[0]["projects"] == owner["projects"]
    assert built[0]["config"]["pathingConfig"]["distance"] == 66
    before_execution = native_path.read_bytes()
    one_dragon.resolve_custom_group(tmp_path, sid, uid, "SameName", "SameName")
    assert native_path.read_bytes() == before_execution


def test_api_service_wraps_owner_view_save_and_revision(tmp_path, monkeypatch):
    sid, uid = _ids()
    _native_group(tmp_path)
    monkeypatch.setattr(api_service, "_bettergi_script_config", lambda _sid: None)
    monkeypatch.setattr(api_service, "_bettergi_user_id", lambda *args: uid)
    monkeypatch.setattr(api_service, "_bettergi_root", lambda config: tmp_path)
    monkeypatch.setattr(api_service, "_config_owner", lambda *args: "Default")

    view = api_service.read_script_group_walking(sid, uid, name="walk")
    assert view["source"] == "native"
    assert view["owner"] == "Default"
    saved = api_service.save_script_group_walking(
        sid,
        uid,
        name="walk",
        settings={"enabled": True, "distance": 70},
        expected_revision=view["revision"],
    )
    assert saved["source"] == "owner"
    assert saved["owner"] == "Default"
    assert _owner_path(tmp_path, sid, "Default", "walk").is_file()
    assert saved["values"]["distance"] == 70
    owner_file = _owner_path(tmp_path, sid, "Default", "walk")
    before_rejected = owner_file.read_bytes()
    # 前端从独立账号（uid）读到草稿，请求晚到时来源已切到共享 Default：即使内容/修订号
    # 完全相同也必须拒绝，不能用请求到达时的来源重新解释目标。
    with pytest.raises(ValueError, match="配置来源已切换"):
        api_service.save_script_group_walking(
            sid,
            uid,
            name="walk",
            settings={"distance": 71},
            expected_revision=saved["revision"],
            expected_owner=uid,
        )
    assert owner_file.read_bytes() == before_rejected
    # 请求绑定读取时的 Default 时正常保存，返回仍绑定同一 owner。
    saved = api_service.save_script_group_walking(
        sid,
        uid,
        name="walk",
        settings={"distance": 72},
        expected_revision=saved["revision"],
        expected_owner="Default",
    )
    assert saved["owner"] == "Default"
    assert saved["values"]["distance"] == 72
    with pytest.raises(ValueError, match="重新加载"):
        api_service.save_script_group_walking(
            sid,
            uid,
            name="walk",
            settings={"distance": 71},
            expected_revision=view["revision"],
        )
    with pytest.raises(ValueError, match="切号"):
        api_service.read_script_group_walking(sid, uid, name="MAS切换账号")

    autofight_view = api_service.read_script_group_autofight(sid, uid, name="walk")
    assert autofight_view["owner"] == "Default"
    af_before = owner_file.read_bytes()
    with pytest.raises(ValueError, match="配置来源已切换"):
        api_service.save_script_group_autofight(
            sid,
            uid,
            name="walk",
            settings={"timeout": 240},
            expected_owner=uid,
        )
    assert owner_file.read_bytes() == af_before
    af_saved = api_service.save_script_group_autofight(
        sid,
        uid,
        name="walk",
        settings={"timeout": 240},
        expected_owner="Default",
    )
    assert af_saved["owner"] == "Default"
    assert af_saved["timeout"] == 240
