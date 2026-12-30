"""部分失败也要进入失败回放：触发判定、历史归档与附件归属。"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from auto_mas_core.host.models_schema import HistoryAttachmentInput, HistoryWrite

from bettergi_adapter.AutoProxy import AutoProxyTask
from bettergi_adapter.history import FailureReplay


def _record(status: str, message: str = "") -> HistoryWrite:
    return HistoryWrite(
        time=datetime.now(timezone.utc),
        username="测试账号",
        script_name="托管",
        status=status,
        message=message or status,
        logs="",
    )


def _attachment() -> HistoryAttachmentInput:
    return HistoryAttachmentInput(
        path=Path("replay.mkv"),
        kind="video",
        role="failure_replay",
        display_name="失败回放",
        archive_mode="copy",
    )


def _native_log(*, failed: bool, warning: bool = False) -> str:
    lines = [
        "[12:00:00.000] [INF] [inst] BetterGenshinImpact.GameTask.OneDragonTask",
        "一条龙任务执行: 1/1",
    ]
    if failed:
        lines.extend(
            [
                "[12:00:01.000] [ERR] [inst] BetterGenshinImpact.GameTask.TaskRunner",
                "自动秘境执行异常：测试失败",
            ]
        )
    if warning:
        lines.extend(
            [
                "[12:00:01.000] [WRN] [inst] BetterGenshinImpact.GameTask.Common.TaskControl",
                "汇总通知：大地图原粹树脂识别失败",
            ]
        )
    lines.extend(
        [
            "[12:00:02.000] [INF] [inst] BetterGenshinImpact.GameTask.OneDragonTask",
            '→ "任务结束"',
        ]
    )
    return "\n".join(lines)


def test_failure_replay_attach_only_to_source_record_not_later_error():
    attachment = _attachment()
    source = SimpleNamespace(phase="daily")
    later = SimpleNamespace(phase="free")
    replay = FailureReplay(attachment=attachment, source=source)
    source_record = _record("success", "流程完成（有警告：1 个步骤失败）")
    later_record = _record("error", "后续流程失败")

    # 后续流程即便也失败，也不能把实际由日常触发并抓取的附件截走。
    replay.attach(later, later_record)
    assert later_record.attachments == []
    assert replay.attachment is attachment

    # 部分失败的历史可以仍是成功状态，归属只看源日志对象是否为同一实例。
    replay.attach(source, source_record)
    assert source_record.attachments == [attachment]
    assert later_record.attachments == []
    assert replay.attachment is None


def test_failure_replay_attach_ignores_non_source_error_and_keeps_unused_video():
    attachment = _attachment()
    source = SimpleNamespace(phase="daily")
    other = SimpleNamespace(phase="free")
    replay = FailureReplay(attachment=attachment, source=source)
    record = _record("error", "后续流程失败")

    replay.attach(other, record)

    assert record.attachments == []
    assert replay.attachment is attachment


async def test_failure_replay_before_stop_binds_source_and_requests_once(monkeypatch):
    from bettergi_adapter import history as history_module

    attachment = _attachment()
    calls: list[object] = []

    async def fake_failure_replay():
        calls.append(True)
        return attachment

    monkeypatch.setattr(history_module, "_failure_replay", fake_failure_replay)
    monkeypatch.setattr(history_module, "is_worker", lambda: False)
    source = SimpleNamespace(phase="daily")
    later = SimpleNamespace(phase="free")
    replay = FailureReplay(started=True)

    async with replay.before_stop(failed=False, source=source):
        pass
    assert calls == []
    assert replay.requested is False

    async with replay.before_stop(failed=True, source=None):
        pass
    assert calls == []
    assert replay.requested is False

    async with replay.before_stop(failed=True, source=source):
        assert replay.requested is True
        assert replay.source is source

    assert calls == [True]
    assert replay.attachment is attachment
    # 同一账号运行最多抓一份；后续停机点不能改写首次请求的源日志。
    async with replay.before_stop(failed=True, source=later):
        pass
    assert calls == [True]
    assert replay.source is source


def _worker(**overrides):
    worker = object.__new__(AutoProxyTask)
    worker._replay = SimpleNamespace(started=True)
    worker.cancelled = False
    worker.script_config = SimpleNamespace(
        run=SimpleNamespace(failure_replay_enabled=True)
    )
    worker.run_complete = True
    worker.execution_failure_summary = ""
    worker.partial_failed_steps = 0
    worker._flow_v2 = True
    for key, value in overrides.items():
        setattr(worker, key, value)
    return worker


def test_replay_gate_includes_partial_failures_but_never_cancelled_or_disabled():
    assert _worker(partial_failed_steps=2)._replay_should_capture() is True
    assert (
        _worker(execution_failure_summary="日常流程：部分完成")._replay_should_capture()
        is True
    )
    assert _worker(warning_steps=1)._replay_should_capture() is True
    assert (
        _worker(_v2_run_report={"warnings_count": 1})._replay_should_capture() is True
    )
    assert _worker(run_complete=False)._replay_should_capture() is True
    assert _worker()._replay_should_capture() is False
    # 执行层停进程前的显式判定优先于收尾汇总，正常完成不能因账号尚未收尾而误录。
    assert _worker(run_complete=True)._replay_should_capture(abnormal=True) is True
    assert (
        _worker(partial_failed_steps=2)._replay_should_capture(abnormal=False) is False
    )
    assert (
        _worker(partial_failed_steps=2, cancelled=True)._replay_should_capture()
        is False
    )
    assert _worker(partial_failed_steps=2)._replay_should_capture(final=False) is False
    assert (
        _worker(
            partial_failed_steps=2,
            script_config=SimpleNamespace(
                run=SimpleNamespace(failure_replay_enabled=False)
            ),
        )._replay_should_capture()
        is False
    )
    assert (
        _worker(
            partial_failed_steps=2, _replay=SimpleNamespace(started=False)
        )._replay_should_capture()
        is False
    )


def test_replay_gate_previews_v1_abnormal_steps_before_final_parse():
    worker = _worker(_flow_v2=False, run_complete=True)
    worker.cur_user_item = SimpleNamespace(
        iter_history_logs=lambda: [
            (
                datetime.now(timezone.utc),
                SimpleNamespace(
                    phase="一条龙",
                    status="Success!",
                    content=[_native_log(failed=True)],
                ),
            )
        ]
    )
    worker._native_one_dragon_task_names = lambda: ["自动秘境"]

    assert worker._v1_abnormal_steps_preview() is True
    assert worker._replay_should_capture() is True

    worker.cur_user_item = SimpleNamespace(
        iter_history_logs=lambda: [
            (
                datetime.now(timezone.utc),
                SimpleNamespace(
                    phase="一条龙",
                    status="Success!",
                    content=[_native_log(failed=False)],
                ),
            )
        ]
    )
    assert worker._v1_abnormal_steps_preview() is False
    assert worker._replay_should_capture() is False

    # BGI 仍打印 Success! 但步骤只有「需关注」警告（通知显示 ⚠ 异常）也要回放。
    worker.cur_user_item = SimpleNamespace(
        iter_history_logs=lambda: [
            (
                datetime.now(timezone.utc),
                SimpleNamespace(
                    phase="一条龙",
                    status="Success!",
                    content=[_native_log(failed=False, warning=True)],
                ),
            )
        ]
    )
    assert worker._v1_abnormal_steps_preview() is True
    assert worker._replay_should_capture() is True


def test_replay_gate_previews_v1_execution_layer_warning_before_final_parse():
    worker = _worker(_flow_v2=False, run_complete=True)
    warning_step = (
        "MAS_STEP_BEGIN: uid-warn 自动秘境-测试\n"
        "[12:00:01.000] [WRN] [inst] BetterGenshinImpact.GameTask.Common.TaskControl\n"
        "奖励结果页未检测到退出按钮，已跳过本轮奖励识别\n"
        "MAS_STEP_DONE: uid-warn 自动秘境-测试\n"
        "MAS_PLAN_DONE\n"
    )
    worker.cur_user_item = SimpleNamespace(
        iter_history_logs=lambda: [
            (
                datetime.now(timezone.utc),
                SimpleNamespace(
                    phase="执行层",
                    status="Success!",
                    content=[warning_step],
                ),
            )
        ]
    )
    worker._native_one_dragon_task_names = lambda: []

    assert worker._v1_abnormal_steps_preview() is True
    assert worker._replay_should_capture() is True


async def test_replay_before_stop_passes_partial_failure_to_controller():
    class FakeReplay:
        started = True

        def __init__(self):
            self.failed = None
            self.source = None

        @asynccontextmanager
        async def before_stop(self, *, failed, source):
            self.failed = failed
            self.source = source
            yield

    worker = _worker(partial_failed_steps=1)
    fake = FakeReplay()
    worker._replay = fake
    source = SimpleNamespace(phase="daily")
    async with worker._replay_before_stop(source=source):
        pass
    assert fake.failed is True
    assert fake.source is source

    clean = _worker()
    clean_fake = FakeReplay()
    clean._replay = clean_fake
    async with clean._replay_before_stop(source=source):
        pass
    assert clean_fake.failed is False
    assert clean_fake.source is source
