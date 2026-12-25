"""SDK dependency guard: exactly match the release SDK."""

from __future__ import annotations

import tomllib
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]


def test_sdk_constraint_matches_release() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = [
        Requirement(raw)
        for raw in project["project"]["dependencies"]
        if Requirement(raw).name == "auto-mas-core"
    ]
    assert len(requirements) == 1
    assert str(requirements[0].specifier) == "==5.10.0b3"
