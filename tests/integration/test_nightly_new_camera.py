"""Nightly dailies (fork): a camera adopted while the service runs gets a daily timelapse."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app.workers.timelapse_service import TimelapseService

DAY = datetime(2026, 12, 3, tzinfo=UTC)
OLD = SimpleNamespace(id="old", safe_name="camera_one")
NEW = SimpleNamespace(id="new", safe_name="camera_two")


class _FakeProtect:
    """Caches like CameraManager: only force_refresh sees what changed in Protect."""

    def __init__(self, known: list[Any], in_protect: list[Any]) -> None:
        self.cameras = known
        self.in_protect = in_protect
        self.down = False

    async def get_cameras(self, force_refresh: bool = False) -> list[Any]:
        if force_refresh or not self.cameras:
            if self.down:
                raise httpx.ConnectError("All connection attempts failed")
            self.cameras = list(self.in_protect)
        return self.cameras


@pytest.fixture
def built(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    names: list[str] = []

    async def record(self: Any, camera: str, *args: Any, **kwargs: Any) -> bool:
        names.append(camera)
        return True

    monkeypatch.setattr(TimelapseService, "_create_timelapse_with_job", record)
    return names


async def _run(manager: _FakeProtect) -> None:
    service = TimelapseService()
    service.camera_manager = manager  # type: ignore[assignment]
    await service._create_timelapses_for_date(
        DAY,
        enabled_cameras=[OLD.safe_name, NEW.safe_name],
        enabled_intervals=[60],
    )


async def test_camera_adopted_since_start_gets_a_daily(db: Any, built: list[str]) -> None:
    await _run(_FakeProtect(known=[OLD], in_protect=[OLD, NEW]))
    assert sorted(built) == [OLD.safe_name, NEW.safe_name]


async def test_console_down_builds_from_the_last_known_list(db: Any, built: list[str]) -> None:
    manager = _FakeProtect(known=[OLD], in_protect=[OLD, NEW])
    manager.down = True
    await _run(manager)
    assert built == [OLD.safe_name]


async def test_console_down_with_no_known_list_still_fails(db: Any, built: list[str]) -> None:
    manager = _FakeProtect(known=[], in_protect=[OLD])
    manager.down = True
    with pytest.raises(httpx.ConnectError):
        await _run(manager)
    assert built == []
