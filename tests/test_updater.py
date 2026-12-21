from __future__ import annotations

import hashlib
import io
import json
import os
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

PAYLOAD = b"\x7fELF" + b"x" * (1024 * 1024)
PAYLOAD_SHA = hashlib.sha256(PAYLOAD).hexdigest()


def snapshot():
    from pike.metrics import Snapshot

    gib = 1024**3
    return Snapshot(
        timestamp=1000.0,
        cpu_percent=25.0,
        cpu_per_core=(10.0, 20.0, 30.0, 40.0),
        cpu_freq_mhz=3900.0,
        cpu_temp_c=52.0,
        load_avg=(0.42, 0.38, 0.31),
        mem_percent=34.0,
        mem_used=10 * gib,
        mem_total=31 * gib,
        swap_percent=0.0,
        swap_used=0,
        swap_total=0,
        disk_percent=48.0,
        disk_used=98 * gib,
        disk_total=465 * gib,
        disk_mount="/",
        net_up_bps=84 * 1024,
        net_down_bps=1500.0,
        uptime_seconds=3 * 86400 + 4 * 3600 + 12 * 60,
        process_count=412,
        hostname="cachybox",
        user="ada",
        os_name="CachyOS Linux",
        kernel="7.3.9-1-cachyos",
        cpu_model="AMD Ryzen 7 7800X3D 8-Core Processor",
        desktop="KDE",
        session_type="wayland",
    )


class FakeCollector:
    info = {"user": "ada"}
    history = {"cpu": [], "mem": [], "net_down": [], "net_up": []}

    def sample(self):
        return snapshot()


class FakeResponse:
    def __init__(self, data: bytes, headers: dict[str, str] | None = None) -> None:
        self._stream = io.BytesIO(data)
        self.headers = headers or {}

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def release_json(
    tag: str = "v0.2.0",
    *,
    draft: bool = False,
    prerelease: bool = False,
    arch: str = "x86_64",
    digest: str | None = None,
    with_checksums: bool = False,
) -> bytes:
    assets: list[dict[str, object]] = [
        {"name": f"pike-0.2.0-{arch}.tar.gz", "browser_download_url": "https://example.invalid/tar"},
        {
            "name": f"pike-0.2.0-{arch}.AppImage",
            "browser_download_url": "https://example.invalid/pike.AppImage",
            "size": len(PAYLOAD),
        },
    ]
    if digest is not None:
        assets[1]["digest"] = f"sha256:{digest}"
    if with_checksums:
        assets.append(
            {"name": "SHA256SUMS", "browser_download_url": "https://example.invalid/SHA256SUMS"}
        )
    return json.dumps(
        {
            "tag_name": tag,
            "html_url": "https://github.com/er1-cc/pike/releases/tag/v0.2.0",
            "draft": draft,
            "prerelease": prerelease,
            "assets": assets,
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
        return FakeResponse(release_json(digest=PAYLOAD_SHA, with_checksums=True))

    info = check_for_update("0.1.0", opener=opener)
    assert info == UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://github.com/er1-cc/pike/releases/tag/v0.2.0",
        appimage_url="https://example.invalid/pike.AppImage",
        appimage_name="pike-0.2.0-x86_64.AppImage",
        appimage_size=len(PAYLOAD),
        appimage_digest=f"sha256:{PAYLOAD_SHA}",
        checksums_url="https://example.invalid/SHA256SUMS",
    )
    assert seen == [updater.LATEST_JSON]


def test_check_for_update_uses_pike_latest_json_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str] = []
    monkeypatch.setenv("PIKE_LATEST_JSON", "http://127.0.0.1:9/latest.json")

    def opener(url: str, timeout: float) -> FakeResponse:
        seen.append(url)
        return FakeResponse(release_json())

    check_for_update("0.1.0", opener=opener)
    assert seen == ["http://127.0.0.1:9/latest.json"]


def test_check_for_update_picks_asset_for_machine_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = json.dumps(
        {
            "tag_name": "v0.2.0",
            "assets": [
                {"name": "pike-0.2.0-aarch64.AppImage", "browser_download_url": "https://example.invalid/arm"},
                {"name": "pike-0.2.0-x86_64.AppImage", "browser_download_url": "https://example.invalid/x86"},
            ],
        }
    ).encode()

    monkeypatch.setattr("platform.machine", lambda: "aarch64")
    arm = check_for_update("0.1.0", opener=lambda url, timeout: FakeResponse(body))
    assert arm is not None and arm.appimage_url == "https://example.invalid/arm"

    monkeypatch.setattr("platform.machine", lambda: "x86_64")
    x86 = check_for_update("0.1.0", opener=lambda url, timeout: FakeResponse(body))
    assert x86 is not None and x86.appimage_url == "https://example.invalid/x86"

    # No AppImage for this machine type: do not offer a wrong one.
    only_arm = json.dumps(
        {
            "tag_name": "v0.2.0",
            "assets": [
                {"name": "pike-0.2.0-aarch64.AppImage", "browser_download_url": "https://example.invalid/arm"}
            ],
        }
    ).encode()
    none = check_for_update("0.1.0", opener=lambda url, timeout: FakeResponse(only_arm))
    assert none is not None and none.appimage_url is None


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


def test_download_update_replaces_file_and_keeps_backup(tmp_path: Path) -> None:
    target = tmp_path / "pike.AppImage"
    target.write_bytes(b"old")
    info = UpdateInfo(
        "0.2.0",
        "v0.2.0",
        "page",
        "https://example.invalid/pike.AppImage",
        "pike-0.2.0-x86_64.AppImage",
        len(PAYLOAD),
        f"sha256:{PAYLOAD_SHA}",
    )

    result = download_update(
        info, target, opener=lambda url, timeout: FakeResponse(PAYLOAD)
    )
    assert result == target
    assert target.read_bytes() == PAYLOAD
    assert target.stat().st_mode & 0o111
    backup = tmp_path / "pike.AppImage.bak"
    assert backup.read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pike.AppImage", "pike.AppImage.bak"]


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


def test_download_update_checks_size_and_checksum(tmp_path: Path) -> None:
    target = tmp_path / "pike.AppImage"
    target.write_bytes(b"old")

    wrong_size = UpdateInfo(
        "0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage",
        "pike-0.2.0-x86_64.AppImage", len(PAYLOAD) + 5,
    )
    with pytest.raises(UpdateError, match="wrong size"):
        download_update(wrong_size, target, opener=lambda url, timeout: FakeResponse(PAYLOAD))
    assert target.read_bytes() == b"old"

    bad_digest = UpdateInfo(
        "0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage",
        "pike-0.2.0-x86_64.AppImage", len(PAYLOAD), "sha256:" + "0" * 64,
    )
    with pytest.raises(UpdateError, match="checksum does not match"):
        download_update(bad_digest, target, opener=lambda url, timeout: FakeResponse(PAYLOAD))
    assert target.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [target]

    # No digest on the asset: use the SHA256SUMS release asset instead.
    name = "pike-0.2.0-x86_64.AppImage"
    checksums = f"{PAYLOAD_SHA}  {name}\n".encode()
    info = UpdateInfo(
        "0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage",
        name, None, None, "https://example.invalid/SHA256SUMS",
    )

    def opener(url: str, timeout: float) -> FakeResponse:
        if url.endswith("SHA256SUMS"):
            return FakeResponse(checksums)
        return FakeResponse(PAYLOAD)

    assert download_update(info, target, opener=opener) == target
    assert target.read_bytes() == PAYLOAD


def test_download_update_reports_progress(tmp_path: Path) -> None:
    target = tmp_path / "pike.AppImage"
    target.write_bytes(b"old")
    updates: list[tuple[int, int | None]] = []
    info = UpdateInfo(
        "0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage",
        "pike-0.2.0-x86_64.AppImage", len(PAYLOAD),
    )
    download_update(
        info,
        target,
        opener=lambda url, timeout: FakeResponse(PAYLOAD),
        progress=lambda done, total: updates.append((done, total)),
    )
    assert updates[-1] == (len(PAYLOAD), len(PAYLOAD))
    assert all(done <= len(PAYLOAD) for done, _ in updates)


def test_download_update_falls_back_when_folder_is_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    locked = tmp_path / "readonly"
    locked.mkdir()
    target = locked / "pike.AppImage"
    target.write_bytes(b"old")
    bin_dir = tmp_path / "bin"
    monkeypatch.setenv("XDG_BIN_HOME", str(bin_dir))
    info = UpdateInfo(
        "0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage",
        "pike-0.2.0-x86_64.AppImage", len(PAYLOAD), f"sha256:{PAYLOAD_SHA}",
    )
    os.chmod(locked, 0o500)
    try:
        result = download_update(info, target, opener=lambda url, timeout: FakeResponse(PAYLOAD))
    finally:
        os.chmod(locked, 0o700)
    assert result == bin_dir / "pike.AppImage"
    assert result.read_bytes() == PAYLOAD
    assert target.read_bytes() == b"old"
    assert [p.name for p in locked.iterdir()] == ["pike.AppImage"]
    assert [p.name for p in bin_dir.iterdir()] == ["pike.AppImage"]


def test_install_update_requires_appimage_or_uses_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "pike.AppImage"
    target.write_bytes(b"old")
    info = UpdateInfo("0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage")

    monkeypatch.delenv("APPIMAGE", raising=False)
    assert running_appimage() is None
    with pytest.raises(UpdateError, match="not running from an AppImage"):
        install_update(info, opener=lambda url, timeout: FakeResponse(PAYLOAD))

    monkeypatch.setenv("APPIMAGE", str(target))
    assert running_appimage() == target
    assert install_update(info, opener=lambda url, timeout: FakeResponse(PAYLOAD)) == target
    assert target.read_bytes() == PAYLOAD


def test_config_update_flags_round_trip(tmp_path: Path) -> None:
    from pike.config import Config

    cfg = Config(check_updates=False, auto_update=True, skip_version="0.2.0")
    assert Config.from_dict(cfg.to_dict()) == cfg
    assert Config().check_updates is True
    assert Config().auto_update is False
    assert Config().skip_version == ""
    assert Config.from_dict({"skip_version": " v0.3.0 "}).skip_version == "0.3.0"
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


def test_cli_update_shows_progress_and_fallback_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from pike import cli

    old = tmp_path / "old" / "pike.AppImage"
    new = tmp_path / "bin" / "pike.AppImage"
    info = UpdateInfo("0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage")

    def fake_install(update, target=None, *, progress=None):
        assert target == old
        assert progress is not None
        progress(1024 * 1024, 2 * 1024 * 1024)
        return new

    monkeypatch.setattr(updater, "check_for_update", lambda: info)
    monkeypatch.setattr(updater, "running_appimage", lambda: old)
    monkeypatch.setattr(updater, "install_update", fake_install)
    assert cli.main(["--update"]) == 0
    out = capsys.readouterr().out
    assert "50%" in out
    assert f"Saved pike 0.2.0 to {new}" in out
    assert "not writable" in out


def test_app_checks_installs_and_cheat_sheet_lists_update(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from pike import app as app_module
    from pike.app import PikeApp
    from pike.config import Config
    from pike.render import render_cheat_sheet
    from pike.themes import get_palette

    sheet = render_cheat_sheet(get_palette("cachyos")).plain
    assert "Check for updates" in sheet
    assert "Skip this update version" in sheet

    info = UpdateInfo("0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage")
    installed: list[UpdateInfo] = []

    fake_target = tmp_path / "pike.AppImage"
    monkeypatch.setattr(app_module, "running_appimage", lambda: fake_target)

    def fake_install(update, progress=None):
        assert progress is not None
        progress(512, 1024)
        installed.append(update)
        return fake_target

    monkeypatch.setattr(app_module, "install_update", fake_install)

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


def test_app_skip_version_and_manual_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio
    import json

    from pike import app as app_module
    from pike.app import PikeApp
    from pike.config import Config

    info = UpdateInfo("0.2.0", "v0.2.0", "page", "https://example.invalid/pike.AppImage")

    async def scenario() -> None:
        path = tmp_path / "config.json"
        app = PikeApp(
            Config(refresh_seconds=5.0),
            path,
            collector=FakeCollector(),  # type: ignore[arg-type]
            update_checker=lambda: info,
            warning=None,
        )
        async with app.run_test(headless=True, size=(120, 36), notifications=False) as pilot:
            for _ in range(100):
                await pilot.pause()
                if app._update is not None:
                    break
            await pilot.press("k")
            await pilot.pause()
            assert app.config.skip_version == "0.2.0"
            assert app._update is None
            assert json.loads(path.read_text())["skip_version"] == "0.2.0"

        # A skipped version is not shown at startup.
        skipped = PikeApp(
            Config(refresh_seconds=5.0, skip_version="0.2.0"),
            path,
            collector=FakeCollector(),  # type: ignore[arg-type]
            update_checker=lambda: info,
            warning=None,
        )
        async with skipped.run_test(headless=True, size=(120, 36), notifications=False) as pilot:
            for _ in range(20):
                await pilot.pause()
            assert skipped._update is None

        # Pressing u checks again and shows the skipped version anyway.
        manual = PikeApp(
            Config(refresh_seconds=5.0, skip_version="0.2.0", check_updates=False),
            path,
            collector=FakeCollector(),  # type: ignore[arg-type]
            update_checker=lambda: info,
            warning=None,
        )
        async with manual.run_test(headless=True, size=(120, 36), notifications=False) as pilot:
            await pilot.pause()
            await pilot.press("u")
            for _ in range(100):
                await pilot.pause()
                if manual._update is not None:
                    break
            assert manual._update == info

    asyncio.run(scenario())
