"""旧版集合经宿主转换后，仍以同一托管和账号身份读写。"""

from uuid import uuid4

import pytest
from app.config import ConfigCollection, config_manager
from app.core.config.upgrade import convert_legacy
from app.utils import io

from bettergi_adapter.config import BetterGIConfig, BetterGIUserConfig


@pytest.mark.parametrize("legacy_children", [False, True])
async def test_legacy_accounts_survive_save_and_reload(tmp_path, legacy_children):
    sid, first, second = [str(uuid4()) for _ in range(3)]
    payload = {
        "order": [{"uid": sid, "type": "BetterGIConfig"}],
        "data": {
            sid: {
                "Info": {"Name": "原托管"},
                "Run": {"HardTimeLimit": 47, "failure_replay_enabled": True},
                "Shared": {"PartyName": "共享队伍"},
                "UserData": {
                    "order": [
                        {"uid": uid, "type": "BetterGIUserConfig"}
                        for uid in (first, second)
                    ],
                    "data": {
                        uid: {
                            "Data": {"LastProxyStatus": "维护中"},
                            "OneDragon": {"PartyName": "独立队伍"},
                            "Info": {
                                "Name": uid,
                                "Status": True,
                                "Base": "independent",
                            },
                        }
                        for uid in (first, second)
                    },
                },
            }
        },
    }
    if legacy_children:
        script = payload["data"][sid]
        users = script.pop("UserData")
        script["SubConfigsInfo"] = {
            "UserData": {"instances": users["order"], **users["data"]}
        }
    scripts = ConfigCollection.build([BetterGIConfig])
    if legacy_children:
        # Startup converts pre-YAML documents before activating plugin types.
        payload = convert_legacy(
            {"instances": payload["order"], **payload["data"]}, scripts
        )
    path = tmp_path / "scripts.yaml"
    io.write_file(path, payload)
    config_manager.register_root(scripts, path)
    await scripts.activate()
    await config_manager.flush()
    assert [str(uid) for uid in scripts[sid].users.keys()] == [first, second]
    assert scripts[sid].users[first].info.mode == "independent"
    assert scripts[sid].run.account_switch_method == "BGI"
    assert scripts[sid].users[first].info.if_quick_config
    assert scripts[sid].users[first].info.config_path == str(
        tmp_path / "data" / sid / first
    )
    assert scripts[sid].info.name == "原托管"
    config_manager.unregister_root(scripts)
    restored = ConfigCollection.build([BetterGIConfig])
    config_manager.register_root(restored, path)
    await restored.activate()
    assert [str(uid) for uid in restored[sid].users.keys()] == [first, second]
    assert restored[sid].users[second].info.name == second
    assert restored[sid].users[first].data.last_proxy_status == "维护中"
    assert restored[sid].run.hard_time_limit == 47
    assert restored[sid].run.failure_replay_enabled
    assert restored[sid].shared.party_name == "共享队伍"
    assert restored[sid].users[first].one_dragon.party_name == "独立队伍"
    saved = io.read_dict_file(path)["data"][sid]
    assert not {"Info", "Run", "Shared", "UserData"} & saved.keys()
    assert saved["shared"]["party_name"] == "共享队伍"


@pytest.mark.parametrize("empty_current", [{}, {"order": [], "data": {}}])
async def test_legacy_webhooks_survive_empty_current_collection_shadow(
    tmp_path, empty_current
):
    """公测宿主旧键非空、新集合同时落成空壳时，不能让空壳遮蔽实际通知。"""
    sid, uid, hook = [str(uuid4()) for _ in range(3)]
    legacy = {
        "order": [{"uid": hook, "type": "Webhook"}],
        "data": {hook: {"Info": {"Name": "旧通知"}}},
    }
    payload = {
        "order": [{"uid": sid, "type": "BetterGIConfig"}],
        "data": {
            sid: {
                "Info": {"Name": "原托管"},
                "users": {
                    "order": [{"uid": uid, "type": "BetterGIUserConfig"}],
                    "data": {
                        uid: {
                            "Info": {"Name": "原账号"},
                            "Notify_CustomWebhooks": legacy,
                            "custom_webhooks": empty_current,
                        }
                    },
                },
            }
        },
    }
    scripts = ConfigCollection.build([BetterGIConfig])
    path = tmp_path / "scripts.yaml"
    io.write_file(path, payload)
    config_manager.register_root(scripts, path)
    await scripts.activate()
    await config_manager.flush()
    user = scripts[sid].users[uid]
    assert [str(key) for key in user.custom_webhooks.keys()] == [hook]
    assert user.custom_webhooks[hook].Info.Name == "旧通知"
    config_manager.unregister_root(scripts)


async def test_nonempty_current_webhooks_keep_priority_over_legacy(tmp_path):
    """只有「旧非空 + 新空壳」才清空壳；新集合已有内容时仍按新值优先。"""
    sid, uid, old_hook, current_hook = [str(uuid4()) for _ in range(4)]
    legacy = {
        "order": [{"uid": old_hook, "type": "Webhook"}],
        "data": {old_hook: {"Info": {"Name": "旧通知"}}},
    }
    current = {
        "order": [{"uid": current_hook, "type": "Webhook"}],
        "data": {current_hook: {"Info": {"Name": "已编辑的新通知"}}},
    }
    payload = {
        "order": [{"uid": sid, "type": "BetterGIConfig"}],
        "data": {
            sid: {
                "Info": {"Name": "原托管"},
                "users": {
                    "order": [{"uid": uid, "type": "BetterGIUserConfig"}],
                    "data": {
                        uid: {
                            "Info": {"Name": "原账号"},
                            "Notify_CustomWebhooks": legacy,
                            "custom_webhooks": current,
                        }
                    },
                },
            }
        },
    }
    scripts = ConfigCollection.build([BetterGIConfig])
    path = tmp_path / "scripts.yaml"
    io.write_file(path, payload)
    config_manager.register_root(scripts, path)
    await scripts.activate()
    user = scripts[sid].users[uid]
    assert [str(key) for key in user.custom_webhooks.keys()] == [current_hook]
    assert user.custom_webhooks[current_hook].Info.Name == "已编辑的新通知"
    config_manager.unregister_root(scripts)


async def test_account_status_and_report_mode_roundtrip(tmp_path):
    """剩余天数与节点详情模式必须通过当前宿主的账号模型真实落盘并重读。"""
    sid, uid = [str(uuid4()) for _ in range(2)]
    payload = {
        "order": [{"uid": sid, "type": "BetterGIConfig"}],
        "data": {
            sid: {
                "Info": {"Name": "原托管"},
                "users": {
                    "order": [{"uid": uid, "type": "BetterGIUserConfig"}],
                    "data": {uid: {"Info": {"Name": "原账号"}}},
                },
            }
        },
    }
    scripts = ConfigCollection.build([BetterGIConfig])
    path = tmp_path / "scripts.yaml"
    io.write_file(path, payload)
    config_manager.register_root(scripts, path)
    await scripts.activate()
    user = scripts[sid].users[uid]
    # 程序化整包更新不是前端分步编辑：SDK dev5 在同一次 update 里按更新前的
    # notify.enabled=False 计算子字段显隐；不关闭可见性过滤会把同一包内的
    # push_log_mode 等账号通知字段当作禁用项跳过。显式 check_visibility=False
    # 才是宿主文档为插件内部批量写配置提供的入口，也覆盖两版 SDK 的差异。
    await user.update(
        BetterGIUserConfig.model_validate(
            {
                "info": {"remained_day": 2},
                "notify": {"enabled": True, "push_log_mode": "逐条"},
            }
        ),
        check_visibility=False,
    )
    await config_manager.flush()
    config_manager.unregister_root(scripts)

    restored = ConfigCollection.build([BetterGIConfig])
    config_manager.register_root(restored, path)
    await restored.activate()
    reloaded = restored[sid].users[uid]
    assert reloaded.info.remained_day == 2
    assert reloaded.notify.enabled is True
    assert reloaded.notify.push_log_mode == "逐条"
    config_manager.unregister_root(restored)


@pytest.mark.parametrize("legacy_key", [False, True])
@pytest.mark.parametrize("value", ["电脑端-云原神", "电脑端-桌面分身"])
async def test_discontinued_controller_falls_back_to_foreground(
    tmp_path, legacy_key, value
):
    """两个已下线控制器取值在激活前回落，存量配置仍能正常加载。"""
    sid = str(uuid4())
    script = {"Info": {"Name": "旧控制器托管"}}
    if legacy_key:
        script["Game"] = {"Controller": value}
    else:
        script["game_options"] = {"controller": value}
    payload = {
        "order": [{"uid": sid, "type": "BetterGIConfig"}],
        "data": {sid: script},
    }
    scripts = ConfigCollection.build([BetterGIConfig])
    path = tmp_path / "scripts.yaml"
    io.write_file(path, payload)
    config_manager.register_root(scripts, path)
    await scripts.activate()
    await config_manager.flush()
    assert scripts[sid].game_options.controller == "电脑端-前台"
    config_manager.unregister_root(scripts)

    restored = ConfigCollection.build([BetterGIConfig])
    config_manager.register_root(restored, path)
    await restored.activate()
    assert restored[sid].game_options.controller == "电脑端-前台"
    config_manager.unregister_root(restored)
