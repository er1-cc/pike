from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from pike import updater
from pike.updater import (
    UpdateError,
    UpdateInfo,
    check_for_update,
    download_update,
    install_update,
    is_newer,
    parse_version,
    running_appimage,
)


class FakeResponse:
    def __init__(self, data: bytes) -> None:
        self._stream = io.BytesIO(data)

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def release_json(tag: str = "v0.2.0", *, draft: bool = False, prerelease: bool = False) -> bytes:
    return json.dumps(
        {
            "tag_name": tag,
            "html_url": "https://github.com/er1-cc/pike/releases/tag/v0.2.0",
            "draft": draft,
            "prerelease": prerelease,
            "assets": [
                {"name": "pike-0.2.0-x86_64.tar.gz", "browser_download_url": "https://example.invalid/tar"},
                {
                    "name": "pike-0.2.0-x86_64.AppImage",
                    "browser_download_url": "https://example.invalid/pike.AppImage",
                },
            ],
        }
    ).encode()


def test_parse_and_compare_versions() -> None:
    assert parse_version("v1.2.3") == (1, 2, 3)
    assert parse_version("0.1.0-rc1") is None
    assert parse_version("nightly") is None
    assert is_newer("v0.2.0", "0.1.0")
    assert not is_newer("v0.1.0", "0.1.0")
    assert not is_newer("0.1", "0.1.0")
    assert is_newer("0.10.0", "0.9.9")
    assert not is_newer("bad", "0.1.0")


def test_check_for_update_returns_newer_release() -> None:
    seen: list[str] = []

    def opener(url: str, timeout: float) -> FakeResponse:
        seen.append(url)
        return FakeResponse(release_json())

    info = check_for_update("0.1.0", opener=opener)
    assert info == UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://github.com/er1-cc/pike/releases/tag/v0.2.0",
        appimage_url="https://example.invalid/pike.AppImage",
    )
    assert seen == [updater.LATEST_JSON]


def test_check_for_update_ignores_same_draft_and_prerelease() -> None:
    for body in (
        release_json("v0.1.0"),
        release_json("v0.2.0", draft=True),
        release_json("v0.2.0", prerelease=True),
        release_json("v0.2.0-rc1"),
        release_json("nightly"),
    ):
        assert check_for_update("0.1.0", opener=lambda url, timeout, b=body: FakeResponse(b)) is None


def test_check_for_update_reports_network_errors() -> None:
    def opener(url: str, timeout: float) -> FakeResponse:
        raise OSError("offline")

    with pytest.raises(UpdateError, match="Could not check for updates"):
        check_for_update("0.1.0", opener=opener)

    with pytest.raises(UpdateError, match="unexpected response"):
        check_for_update("0.1.0", opener=lambda url, timeout: FakeResponse(b"[]"))


def test_download_update_replaces_file(tmp_path: Path) -> None:
    target = tmp_path / "pike.AppImage"
    target.write_bytes(b"old")
    payload = b"\x7fELF" + b"x" * (1024 * 1024)
    info = UpdateInfo("0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage")

    result = download_update(
        info, target, opener=lambda url, timeout: FakeResponse(payload)
    )
    assert result == target
    assert target.read_bytes() == payload
    assert target.stat().st_mode & 0o111
    assert list(tmp_path.iterdir()) == [target]


def test_download_update_rejects_bad_content_and_cleans_up(tmp_path: Path) -> None:
    target = tmp_path / "pike.AppImage"
    target.write_bytes(b"old")
    info = UpdateInfo("0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage")

    with pytest.raises(UpdateError, match="not an AppImage"):
        download_update(info, target, opener=lambda url, timeout: FakeResponse(b"<html>error</html>"))
    assert target.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [target]

    with pytest.raises(UpdateError, match="too small"):
        download_update(info, target, opener=lambda url, timeout: FakeResponse(b"\x7fELF" + b"x" * 100))
    assert target.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [target]

    no_asset = UpdateInfo("0.2.0", "v0.2.0", "page", None)
    with pytest.raises(UpdateError, match="no AppImage asset"):
        download_update(no_asset, target, opener=lambda url, timeout: FakeResponse(b""))


def test_install_update_requires_appimage_or_uses_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "pike.AppImage"
    target.write_bytes(b"old")
    payload = b"\x7fELF" + b"x" * (1024 * 1024)
    info = UpdateInfo("0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage")

    monkeypatch.delenv("APPIMAGE", raising=False)
    assert running_appimage() is None
    with pytest.raises(UpdateError, match="not running from an AppImage"):
        install_update(info, opener=lambda url, timeout: FakeResponse(payload))

    monkeypatch.setenv("APPIMAGE", str(target))
    assert running_appimage() == target
    assert install_update(info, opener=lambda url, timeout: FakeResponse(payload)) == target
    assert target.read_bytes() == payload


def test_config_update_flags_round_trip(tmp_path: Path) -> None:
    from pike.config import Config

    cfg = Config(check_updates=False, auto_update=True)
    assert Config.from_dict(cfg.to_dict()) == cfg
    assert Config().check_updates is True
    assert Config().auto_update is False
    path = tmp_path / "config.json"
    cfg.save(path)
    assert Config.from_dict(json.loads(path.read_text())) == cfg


def test_cli_check_update(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from pike import cli

    info = UpdateInfo("0.2.0", "v0.2.0", "https://github.com/er1-cc/pike/releases/tag/v0.2.0", None)
    monkeypatch.setattr(updater, "check_for_update", lambda: info)
    assert cli.main(["--check-update"]) == 0
    out = capsys.readouterr().out
    assert "Update available: pike 0.2.0" in out
    assert "https://github.com/er1-cc/pike/releases/tag/v0.2.0" in out

    monkeypatch.setattr(updater, "check_for_update", lambda: None)
    assert cli.main(["--check-update"]) == 0
    assert "is up to date" in capsys.readouterr().out


def test_cli_update_from_source_prints_pip_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from pike import cli

    info = UpdateInfo("0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage")
    monkeypatch.setattr(updater, "check_for_update", lambda: info)
    monkeypatch.setattr(updater, "running_appimage", lambda: None)
    assert cli.main(["--update"]) == 1
    assert "pip install -U" in capsys.readouterr().out


def test_app_checks_installs_and_cheat_sheet_lists_update(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from pike import app as app_module
    from pike.app import PikeApp
    from pike.config import Config
    from pike.render import render_cheat_sheet
    from pike.themes import get_palette

    assert "Check for updates" in render_cheat_sheet(get_palette("cachyos")).plain

    info = UpdateInfo("0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage")
    installed: list[UpdateInfo] = []

    class FakeCollector:
        info = {"user": "ada"}
        history = {"cpu": [], "mem": [], "net_down": [], "net_up": []}

        def sample(self):
            from tests.test_app import snapshot

            return snapshot()

    fake_target = tmp_path / "pike.AppImage"
    monkeypatch.setattr(app_module, "running_appimage", lambda: fake_target)
    monkeypatch.setattr(app_module, "install_update", lambda update: installed.append(update) or fake_target)

    async def scenario() -> None:
        app = PikeApp(
            Config(refresh_seconds=5.0),
            tmp_path / "config.json",
            collector=FakeCollector(),  # type: ignore[arg-type]
            update_checker=lambda: info,
            warning=None,
        )
        async with app.run_test(headless=True, size=(120, 36), notifications=False) as pilot:
            for _ in range(100):
                await pilot.pause()
                if app._update is not None:
                    break
            assert app._update == info
            await pilot.press("u")
            for _ in range(100):
                await asyncio.sleep(0.01)
                await pilot.pause()
                if installed and not app._updating:
                    break
            assert installed == [info]
            assert app._update is None

    asyncio.run(scenario())
