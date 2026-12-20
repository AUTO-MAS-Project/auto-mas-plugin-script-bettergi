"""SDK dependency guard: real-host releases and development snapshots stay loadable."""

from __future__ import annotations

import tomllib
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]


def test_sdk_constraint_accepts_real_host_and_supported_snapshots() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = [
        Requirement(raw)
        for raw in project["project"]["dependencies"]
        if Requirement(raw).name == "auto-mas-core"
    ]
    assert len(requirements) == 1
    specifier = requirements[0].specifier

    # 真机 5.10.0b2 不能被旧快照式精确钉死挡住；CI 解析官方 SDK 标签所需的
    # dev5 / dev6 也必须仍落在同一兼容区间内。
    for version in ("5.10.0b2", "5.10.0b2.dev5", "5.10.0b2.dev6"):
        assert specifier.contains(version, prereleases=True), version
    assert not specifier.contains("5.9.0", prereleases=True)
