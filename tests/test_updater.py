"""Tests for pike.updater: version compare, release check and AppImage install."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import stat
import sys
import zipfile
from pathlib import Path

import pytest

from pike import __version__
from pike.config import Config, load_config
from pike.updater import (
    CHECKSUMS_NAME,
    UpdateError,
    UpdateInfo,
    check_for_update,
    download_update,
    format_mb,
    install_update,
    is_newer,
    parse_version,
)

GOOD_SHA = hashlib.sha256(b"x" * (1024 * 1024)).hexdigest()
BIG = b"\x7fELF" + b"x" * (1024 * 1024 - 4)


def snapshot() -> dict[str, object]:
    return {
        "tag_name": "v0.2.0",
        "html_url": "https://github.com/er1-cc/pike/releases/tag/v0.2.0",
        "draft": False,
        "prerelease": False,
        "assets": [
            {
                "name": "pike-0.2.0-x86_64.AppImage",
                "browser_download_url": "https://example.test/pike.AppImage",
                "size": len(BIG),
                "digest": "sha256:" + GOOD_SHA,
            },
            {
                "name": CHECKSUMS_NAME,
                "browser_download_url": "https://example.test/SHA256SUMS",
            },
        ],
    }


class FakeResponse(io.BytesIO):
    def __init__(self, data: bytes = b"") -> None:
        super().__init__(data)

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class FakeCollector:
    """Fake opener that serves URLs and records requests."""

    def __init__(self, payloads: dict[str, bytes]) -> None:
        self.payloads = payloads
        self.urls: list[str] = []

    def __call__(self, url: str, timeout: float) -> FakeResponse:
        self.urls.append(url)
        if url not in self.payloads:
            raise OSError("not found")
        return FakeResponse(self.payloads[url])


def json_bytes(data: object) -> bytes:
    return json.dumps(data).encode("utf-8")


def test_version_ordering() -> None:
    assert parse_version("v1.2.3") == (1, 2, 3)
    assert parse_version("0.1") == (0, 1)
    assert parse_version("v0.1.0-beta") is None
    assert is_newer("v0.2.0", "0.1.0")
    assert is_newer("0.1.10", "0.1.9")
    assert not is_newer("v0.1.0", "0.1.0")
    assert not is_newer("0.1.0", "0.2.0")


def test_format_mb() -> None:
    assert format_mb(0) == "0.0 MB"
    assert format_mb(1024 * 1024) == "1.0 MB"
    assert format_mb(1536 * 1024) == "1.5 MB"


def test_check_newer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PIKE_LATEST_JSON", raising=False)
    fake = FakeCollector({"https://api.github.com/repos/er1-cc/pike/releases/latest": json_bytes(snapshot())})
    info = check_for_update("0.1.0", opener=fake)
    assert info is not None
    assert info.version == "0.2.0"
    assert info.tag == "v0.2.0"
    assert info.appimage_url == "https://example.test/pike.AppImage"
    assert info.appimage_name == "pike-0.2.0-x86_64.AppImage"
    assert info.appimage_size == len(BIG)
    assert info.appimage_digest == "sha256:" + GOOD_SHA
    assert info.checksums_url == "https://example.test/SHA256SUMS"
    assert fake.urls == ["https://api.github.com/repos/er1-cc/pike/releases/latest"]


def test_check_uses_latest_json_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIKE_LATEST_JSON", "https://local.test/latest.json")
    fake = FakeCollector({"https://local.test/latest.json": json_bytes(snapshot())})
    info = check_for_update("0.1.0", opener=fake)
    assert info is not None and info.version == "0.2.0"
    assert fake.urls == ["https://local.test/latest.json"]


def test_check_up_to_date() -> None:
    data = snapshot()
    data["tag_name"] = "v0.1.0"
    fake = FakeCollector({"https://api.github.com/repos/er1-cc/pike/releases/latest": json_bytes(data)})
    assert check_for_update("0.1.0", opener=fake) is None


def test_check_skips_draft_and_prerelease() -> None:
    for field in ("draft", "prerelease"):
        data = snapshot()
        data[field] = True
        fake = FakeCollector({"https://api.github.com/repos/er1-cc/pike/releases/latest": json_bytes(data)})
        assert check_for_update("0.1.0", opener=fake) is None


def test_check_network_error() -> None:
    def opener(url: str, timeout: float) -> FakeResponse:
        raise OSError("offline")

    with pytest.raises(UpdateError):
        check_for_update("0.1.0", opener=opener)


def test_check_bad_payload() -> None:
    fake = FakeCollector({"https://api.github.com/repos/er1-cc/pike/releases/latest": json_bytes([])})
    with pytest.raises(UpdateError):
        check_for_update("0.1.0", opener=fake)


def test_check_no_appimage_asset() -> None:
    data = snapshot()
    data["assets"] = [{"name": "source.tar.gz", "browser_download_url": "https://example.test/src"}]
    fake = FakeCollector({"https://api.github.com/repos/er1-cc/pike/releases/latest": json_bytes(data)})
    info = check_for_update("0.1.0", opener=fake)
    assert info is not None
    assert info.appimage_url is None
    assert info.appimage_name is None
    assert info.checksums_url is None


def test_pick_appimage_uses_machine_arch(monkeypatch: pytest.MonkeyPatch) -> None:
    data = snapshot()
    data["assets"] = [
        {"name": "pike-0.2.0-aarch64.AppImage", "browser_download_url": "https://example.test/arm"},
        {"name": "pike-0.2.0-x86_64.AppImage", "browser_download_url": "https://example.test/x86"},
    ]
    fake = FakeCollector({"https://api.github.com/repos/er1-cc/pike/releases/latest": json_bytes(data)})
    monkeypatch.setattr("pike.updater.platform.machine", lambda: "aarch64")
    info = check_for_update("0.1.0", opener=fake)
    assert info is not None
    assert info.appimage_url == "https://example.test/arm"
    assert info.appimage_name == "pike-0.2.0-aarch64.AppImage"

    monkeypatch.setattr("pike.updater.platform.machine", lambda: "x86_64")
    info = check_for_update("0.1.0", opener=fake)
    assert info is not None
    assert info.appimage_url == "https://example.test/x86"

    monkeypatch.setattr("pike.updater.platform.machine", lambda: "arm64")
    info = check_for_update("0.1.0", opener=fake)
    assert info is not None
    assert info.appimage_url == "https://example.test/arm"


def test_pick_appimage_known_arch_without_match(monkeypatch: pytest.MonkeyPatch) -> None:
    data = snapshot()
    data["assets"] = [
        {"name": "pike-0.2.0-aarch64.AppImage", "browser_download_url": "https://example.test/arm"},
    ]
    fake = FakeCollector({"https://api.github.com/repos/er1-cc/pike/releases/latest": json_bytes(data)})
    monkeypatch.setattr("pike.updater.platform.machine", lambda: "x86_64")
    info = check_for_update("0.1.0", opener=fake)
    assert info is not None
    assert info.appimage_url is None


def test_install_replaces_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    target = tmp_path / "pike.AppImage"
    target.write_bytes(b"old")
    fake = FakeCollector({"https://example.test/pike.AppImage": BIG})
    progress_calls: list[tuple[int, int | None]] = []
    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
        appimage_size=len(BIG),
        appimage_digest="sha256:" + GOOD_SHA,
    )
    result = install_update(info, target, opener=fake, progress=lambda d, t: progress_calls.append((d, t)))
    assert result == target
    assert target.read_bytes() == BIG
    assert target.stat().st_mode & stat.S_IXUSR
    backup = target.with_name("pike.AppImage.bak")
    assert backup.read_bytes() == b"old"
    assert not list(tmp_path.glob("*.part"))
    assert progress_calls
    assert progress_calls[-1] == (len(BIG), len(BIG))


def test_install_without_size_or_digest(tmp_path: Path) -> None:
    target = tmp_path / "pike.AppImage"
    fake = FakeCollector({"https://example.test/pike.AppImage": BIG})
    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
    )
    result = install_update(info, target, opener=fake)
    assert result == target
    assert target.read_bytes() == BIG
    assert not target.with_name("pike.AppImage.bak").exists()


def test_install_checks_checksum_file(tmp_path: Path) -> None:
    target = tmp_path / "pike.AppImage"
    fake = FakeCollector(
        {
            "https://example.test/pike.AppImage": BIG,
            "https://example.test/SHA256SUMS": f"{GOOD_SHA}  pike-0.2.0-x86_64.AppImage\n".encode(),
        }
    )
    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
        appimage_name="pike-0.2.0-x86_64.AppImage",
        appimage_size=len(BIG),
        checksums_url="https://example.test/SHA256SUMS",
    )
    result = install_update(info, target, opener=fake)
    assert result == target
    assert target.read_bytes() == BIG


def test_install_rejects_bad_checksum(tmp_path: Path) -> None:
    target = tmp_path / "pike.AppImage"
    target.write_bytes(b"old")
    fake = FakeCollector({"https://example.test/pike.AppImage": BIG})
    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
        appimage_size=len(BIG),
        appimage_digest="sha256:" + "0" * 64,
    )
    with pytest.raises(UpdateError, match="checksum"):
        install_update(info, target, opener=fake)
    assert target.read_bytes() == b"old"
    assert not target.with_name("pike.AppImage.bak").exists()
    assert not list(tmp_path.glob("*.part"))


def test_install_rejects_wrong_size(tmp_path: Path) -> None:
    target = tmp_path / "pike.AppImage"
    fake = FakeCollector({"https://example.test/pike.AppImage": BIG})
    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
        appimage_size=len(BIG) + 1,
    )
    with pytest.raises(UpdateError, match="wrong size"):
        install_update(info, target, opener=fake)
    assert not target.exists()


def test_install_rejects_bad_file(tmp_path: Path) -> None:
    target = tmp_path / "pike.AppImage"
    fake = FakeCollector({"https://example.test/pike.AppImage": b"<html>not an appimage</html>" + b"x" * 1024 * 1024})
    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
    )
    with pytest.raises(UpdateError, match="not an AppImage"):
        install_update(info, target, opener=fake)
    assert not target.exists()


def test_install_rejects_small_file(tmp_path: Path) -> None:
    target = tmp_path / "pike.AppImage"
    fake = FakeCollector({"https://example.test/pike.AppImage": b"\x7fELF" + b"x" * 100})
    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
    )
    with pytest.raises(UpdateError, match="too small"):
        install_update(info, target, opener=fake)
    assert not target.exists()


def test_install_readonly_falls_back_to_local_bin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.geteuid() == 0:
        pytest.skip("root can write to read-only folders")
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o555)
    target = locked / "pike.AppImage"
    target.write_bytes(b"old")
    bin_home = tmp_path / "bin"
    monkeypatch.setenv("XDG_BIN_HOME", str(bin_home))
    fake = FakeCollector({"https://example.test/pike.AppImage": BIG})
    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
        appimage_size=len(BIG),
        appimage_digest="sha256:" + GOOD_SHA,
    )
    try:
        result = install_update(info, target, opener=fake)
        assert result == bin_home / "pike.AppImage"
        assert result.read_bytes() == BIG
        assert target.read_bytes() == b"old"
        assert not target.with_name("pike.AppImage.bak").exists()
    finally:
        locked.chmod(0o755)


def test_install_without_appimage_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APPIMAGE", raising=False)
    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
    )
    with pytest.raises(UpdateError):
        install_update(info, None)


def test_config_skip_version_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    cfg = Config(skip_version="0.2.0")
    cfg.save(path)
    loaded, warning = load_config(path)
    assert warning is None
    assert loaded.skip_version == "0.2.0"
    assert Config.from_dict({"skip_version": " v0.2.0 "}).skip_version == "0.2.0"
    assert Config.from_dict({"skip_version": 12}).skip_version == ""


def test_cli_update_prints_progress_and_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from pike import cli

    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
        appimage_size=len(BIG),
    )
    appimage = tmp_path / "pike.AppImage"
    appimage.write_bytes(b"old")
    fallback = tmp_path / "bin" / "pike.AppImage"

    monkeypatch.setenv("APPIMAGE", str(appimage))
    monkeypatch.setattr("pike.updater.check_for_update", lambda: info)
    monkeypatch.setattr("pike.updater.install_update", lambda i, p, progress=None: (progress(5, 10), fallback)[1] if progress else fallback)
    rc = cli._run_update_cli(install=True)
    out = capsys.readouterr().out
    assert rc == 0
    assert "50%" in out
    assert "Saved pike 0.2.0 to" in out
    assert str(fallback) in out

    def fake_install(i: object, p: Path, progress: object = None) -> Path:
        if progress:
            progress(10, 10)
        return path

    path = appimage
    monkeypatch.setattr("pike.updater.install_update", lambda i, p, progress=None: (progress(10, 10) if progress else None) or path)
    rc = cli._run_update_cli(install=True)
    out = capsys.readouterr().out
    assert rc == 0
    assert "100%" in out
    assert "Updated" in out


def test_app_skip_version_and_manual_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from pike.app import PikeApp

    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
    )
    cfg_path = tmp_path / "config.json"
    cfg = Config(check_updates=True)
    app = PikeApp(cfg, cfg_path, save=True)

    checked: list[object] = []

    def fake_check() -> UpdateInfo:
        checked.append(info)
        return info

    async def run() -> None:
        async with app.run_test() as pilot:
            monkeypatch.setattr("pike.app.check_for_update", fake_check)
            monkeypatch.setattr(app, "_on_update_checked", app._on_update_checked)
            await app._on_update_checked_coro(info) if hasattr(app, "_on_update_checked_coro") else None
            app.call_from_thread = lambda fn, *a, **k: fn(*a, **k)  # type: ignore[method-assign]
            app._on_update_checked(info)
            await pilot.pause()
            assert app._pending_update is info
            await pilot.press("k")
            await pilot.pause()
            assert app.config.skip_version == "0.2.0"
            assert app._pending_update is None
            saved, _ = load_config(cfg_path)
            assert saved.skip_version == "0.2.0"
            app.config.skip_version = ""
            app._on_update_checked(info)
            await pilot.pause()
            await pilot.press("u")
            await pilot.pause()
            assert app._pending_update is not None
            assert app.config.skip_version == ""

    asyncio.run(run())


def test_app_update_progress_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from pike.app import PikeApp

    info = UpdateInfo(
        version="0.2.0",
        tag="v0.2.0",
        page_url="https://example.test/release",
        appimage_url="https://example.test/pike.AppImage",
        appimage_size=1024,
    )
    app = PikeApp(Config(), tmp_path / "config.json", save=False)
    monkeypatch.setattr("pike.app.install_update", lambda i, p, progress=None: (progress(512, 1024) if progress else None) or Path("/tmp/pike.AppImage"))

    async def run() -> None:
        async with app.run_test() as pilot:
            app._start_update(info)
            await pilot.pause()
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert app._pending_update is None

    asyncio.run(run())
