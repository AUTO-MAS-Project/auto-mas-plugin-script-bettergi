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


def test_failure_replay_attach_uses_last_failed_record_even_with_later_success():
    attachment = _attachment()
    replay = FailureReplay(attachment=attachment)
    records = [
        _record("error", "执行层失败"),
        _record("error", "流程完成（有警告：1 个步骤失败）"),
        _record("success", "流程完成"),
    ]

    replay.attach(records, failure_indexes=[0, 1])

    assert records[0].attachments == []
    assert records[1].attachments == [attachment]
    assert records[2].attachments == []
    assert replay.attachment is None


def test_failure_replay_attach_keeps_unused_video_when_no_failed_record():
    attachment = _attachment()
    replay = FailureReplay(attachment=attachment)
    records = [_record("success", "流程完成")]

    replay.attach(records, failure_indexes=[])

    assert records[0].attachments == []
    assert replay.attachment is attachment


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


def test_replay_gate_only_real_failures_not_attention_hints_cancel_or_disabled():
    assert _worker(partial_failed_steps=2)._replay_should_capture() is True
    assert (
        _worker(execution_failure_summary="日常流程：部分完成")._replay_should_capture()
        is True
    )
    # 需关注步骤、普通 WRN 提示和已完成的报告都不再触发失败回放。
    assert _worker(warning_steps=1)._replay_should_capture() is False
    assert (
        _worker(
            _v2_run_report={"warnings_count": 1, "status": "completed", "flows": []}
        )._replay_should_capture()
        is False
    )
    assert (
        _worker(
            _v2_run_report={"status": "partial", "flows": []}
        )._replay_should_capture()
        is True
    )
    assert (
        _worker(
            _v2_run_report={
                "status": "completed",
                "warnings_count": 0,
                "flows": [{"status": "partial"}],
            }
        )._replay_should_capture()
        is True
    )
    assert _worker(run_complete=False)._replay_should_capture() is True
    assert _worker()._replay_should_capture() is False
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

    # BGI 仍打印 Success! 但只有普通 WRN/需关注、没有失败步骤时，不触发失败回放。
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
    assert worker._v1_abnormal_steps_preview() is False
    assert worker._replay_should_capture() is False


def test_replay_gate_does_not_preview_v1_execution_layer_attention_as_failure():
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

    assert worker._v1_abnormal_steps_preview() is False
    assert worker._replay_should_capture() is False


async def test_replay_before_stop_passes_partial_failure_to_controller():
    class FakeReplay:
        started = True

        def __init__(self):
            self.failed = None

        @asynccontextmanager
        async def before_stop(self, *, failed):
            self.failed = failed
            yield

    worker = _worker(partial_failed_steps=1)
    fake = FakeReplay()
    worker._replay = fake
    async with worker._replay_before_stop():
        pass
    assert fake.failed is True

    clean = _worker()
    clean_fake = FakeReplay()
    clean._replay = clean_fake
    async with clean._replay_before_stop():
        pass
    assert clean_fake.failed is False
