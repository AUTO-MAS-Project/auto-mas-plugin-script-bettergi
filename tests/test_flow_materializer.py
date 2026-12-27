"""独立日常物化器的离线验证：不启动 BGI，不读写真实账号目录。"""

from __future__ import annotations

import hashlib
import json

from bettergi_adapter.tools import one_dragon
from bettergi_adapter.tools.flow_materializer import materialize_daily_slot


def test_materialize_uses_readonly_seed_and_never_writes_owner(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "bgi"
    root.mkdir()
    owner = "11111111-1111-1111-1111-111111111111"
    script = "00000000-0000-0000-0000-000000000001"
    path = one_dragon.per_owner_one_dragon_path(
        script, owner, one_dragon.launch_slot_name()
    )
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps({"TaskOrder": [], "TaskEnabledList": {}, "TaskDefinitions": {}}),
        encoding="utf-8",
    )
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    result = materialize_daily_slot(
        root,
        script_id=script,
        user_id=owner,
        owner=owner,
        native_groups=[
            "合成树脂",
            "领取邮件",
            "领取尘歌壶奖励",
            "领取每日奖励",
            "自动秘境",
        ],
        queue=[
            {"kind": "builtin", "name": "自动秘境"},
            {"kind": "builtin", "name": "合成树脂"},
            {"kind": "builtin", "name": "领取邮件"},
            {"kind": "builtin", "name": "领取尘歌壶奖励"},
            {"kind": "builtin", "name": "领取每日奖励"},
        ],
        orders={
            "before_resin": True,
            "stamina_groups": ["MAS-x-执行层段1"],
            "normal_resin": True,
            "rewards": ["领取邮件", "领取尘歌壶奖励", "领取每日奖励"],
        },
        stamina_segments=[
            {
                "projects": [
                    {"name": "体力验证", "type": "JS", "folderName": "MASOneDragon"}
                ]
            }
        ],
    )
    group = "MAS-11111111-执行层段1"
    assert result["tasks"] == [
        "合成树脂",
        group,
        "合成树脂",
        "领取邮件",
        "领取尘歌壶奖励",
        "领取每日奖励",
    ]
    assert len(result["createdGroups"]) == 1
    assert result["createdGroups"][0].endswith(group + ".json")
    assert (root / "User" / "ScriptGroup" / f"{group}.json").is_file()
    assert (root / "User" / "JsScript" / "MASOneDragon" / "main.js").is_file()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    slot = json.loads(
        (root / "User" / "OneDragon" / "MAS独立配置.json").read_text(
            encoding="utf-8-sig"
        )
    )
    assert [slot["TaskDefinitions"][uid] for uid in slot["TaskOrder"]] == result[
        "tasks"
    ]
    assert "自动秘境" not in [slot["TaskDefinitions"][uid] for uid in slot["TaskOrder"]]
