"""Check GitHub for new pike releases and replace the running AppImage."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import stat
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import __version__

RELEASES_PAGE = "https://github.com/er1-cc/pike/releases/latest"
LATEST_JSON = "https://api.github.com/repos/er1-cc/pike/releases/latest"
CHECKSUMS_NAME = "SHA256SUMS"
PIP_COMMAND = "pip install -U git+https://github.com/er1-cc/pike.git"
ProgressCallback = Callable[[int, int | None], None]

# Asset names use these words for each machine type.
_ARCH_ALIASES: dict[str, tuple[str, ...]] = {
    "x86_64": ("x86_64", "amd64"),
    "amd64": ("x86_64", "amd64"),
    "aarch64": ("aarch64", "arm64"),
    "arm64": ("aarch64", "arm64"),
}


class UpdateError(RuntimeError):
    """An update check or install failed. The message is safe to show to the user."""


@dataclass(frozen=True)
class UpdateInfo:
    """A newer release published on GitHub."""

    version: str
    tag: str
    page_url: str
    appimage_url: str | None
    appimage_name: str | None = None
    appimage_size: int | None = None
    appimage_digest: str | None = None
    checksums_url: str | None = None


def parse_version(text: str) -> tuple[int, ...] | None:
    """Turn 'v1.2.3' into (1, 2, 3). Return None for pre-releases and bad input."""
    match = re.match(r"^v?(\d+(?:\.\d+)*)$", text.strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer(latest: str, current: str) -> bool:
    """True when version 'latest' is strictly newer than 'current'."""
    new = parse_version(latest)
    old = parse_version(current)
    if new is None or old is None:
        return False
    length = max(len(new), len(old))
    new = new + (0,) * (length - len(new))
    old = old + (0,) * (length - len(old))
    return new > old


def format_mb(size: int) -> str:
    """Format a byte count as megabytes with one decimal place."""
    return f"{size / (1024 * 1024):.1f} MB"


def _open(url: str, timeout: float) -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"pike/{__version__}",
            "Accept": "application/vnd.github+json, application/octet-stream",
        },
    )
    return urllib.request.urlopen(request, timeout=timeout)


def _latest_json_url() -> str:
    """Release check URL. PIKE_LATEST_JSON overrides it for local tests."""
    override = os.environ.get("PIKE_LATEST_JSON", "").strip()
    return override or LATEST_JSON


def _arch_aliases() -> tuple[str, ...]:
    return _ARCH_ALIASES.get(platform.machine().lower(), ())


def _asset_matches_arch(name: str, arch: str) -> bool:
    pattern = rf"(^|[-_.]){re.escape(arch)}($|[-_.])"
    return re.search(pattern, name.lower()) is not None


def _pick_appimage(assets: object) -> dict[str, Any] | None:
    """Pick the AppImage asset for this machine type."""
    if not isinstance(assets, list):
        return None
    candidates = [
        asset
        for asset in assets
        if isinstance(asset, dict)
        and isinstance(asset.get("name"), str)
        and isinstance(asset.get("browser_download_url"), str)
        and asset["name"].endswith(".AppImage")
    ]
    if not candidates:
        return None
    for arch in _arch_aliases():
        for asset in candidates:
            if _asset_matches_arch(asset["name"], arch):
                return asset
    # Unknown machine type: keep the old behavior and use the first AppImage.
    if platform.machine().lower() in _ARCH_ALIASES:
        return None
    return candidates[0]


def _pick_checksums_url(assets: object) -> str | None:
    if not isinstance(assets, list):
        return None
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        if asset.get("name") == CHECKSUMS_NAME and isinstance(
            asset.get("browser_download_url"), str
        ):
            return asset["browser_download_url"]
    return None


def _positive_int(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def check_for_update(
    current: str = __version__,
    *,
    timeout: float = 5.0,
    opener: Callable[[str, float], Any] | None = None,
) -> UpdateInfo | None:
    """Return the latest release when it is newer than 'current', else None.

    Raise UpdateError when GitHub cannot be reached or returns bad data.
    """
    open_url = opener or _open
    try:
        with open_url(_latest_json_url(), timeout) as response:
            data = json.load(response)
    except (OSError, ValueError, urllib.error.URLError) as exc:
        raise UpdateError(f"Could not check for updates: {exc}") from exc

    if not isinstance(data, dict):
        raise UpdateError("Could not check for updates: unexpected response")
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = data.get("tag_name")
    if not isinstance(tag, str) or not is_newer(tag, current):
        return None
    page = data.get("html_url")
    asset = _pick_appimage(data.get("assets"))
    appimage_url = asset["browser_download_url"] if asset is not None else None
    return UpdateInfo(
        version=tag.lstrip("vV"),
        tag=tag,
        page_url=page if isinstance(page, str) and page else RELEASES_PAGE,
        appimage_url=appimage_url,
        appimage_name=asset["name"] if asset is not None else None,
        appimage_size=_positive_int(asset.get("size")) if asset is not None else None,
        appimage_digest=(
            asset.get("digest")
            if asset is not None and isinstance(asset.get("digest"), str)
            else None
        ),
        checksums_url=_pick_checksums_url(data.get("assets")),
    )


def running_appimage() -> Path | None:
    """Return the AppImage file that pike runs from, or None for other installs."""
    path = os.environ.get("APPIMAGE", "").strip()
    if not path:
        return None
    candidate = Path(path)
    if candidate.is_file():
        return candidate
    return None


def _expected_sha256(
    info: UpdateInfo,
    open_url: Callable[[str, float], Any],
    timeout: float,
) -> str | None:
    """Return the expected SHA-256 hex digest, or None when the release has none."""
    digest = (info.appimage_digest or "").strip().lower()
    if digest.startswith("sha256:"):
        digest = digest[len("sha256:") :]
    if re.fullmatch(r"[0-9a-f]{64}", digest):
        return digest

    if not info.checksums_url or not info.appimage_name:
        return None
    try:
        with open_url(info.checksums_url, timeout) as response:
            text = response.read().decode("utf-8", "replace")
    except (OSError, urllib.error.URLError) as exc:
        raise UpdateError(f"Could not download checksums: {exc}") from exc
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].lstrip("*") == info.appimage_name:
            candidate = parts[0].lower()
            if re.fullmatch(r"[0-9a-f]{64}", candidate):
                return candidate
    raise UpdateError("Checksum file has no entry for the AppImage")


def _fallback_destination(target: Path) -> Path:
    """Where to put the new AppImage when the install folder is not writable."""
    base = os.environ.get("XDG_BIN_HOME", "").strip()
    root = Path(base).expanduser() if base else Path.home() / ".local" / "bin"
    return root / target.name


def download_update(
    info: UpdateInfo,
    target: Path,
    *,
    timeout: float = 30.0,
    opener: Callable[[str, float], Any] | None = None,
    progress: ProgressCallback | None = None,
) -> Path:
    """Download the release AppImage and replace 'target'.

    Verify the size and checksum when the release gives them. Keep the old file
    as '<name>.bak'. If the target folder is not writable, save to
    '~/.local/bin' (or $XDG_BIN_HOME) and leave the old file unchanged.
    Return the path of the new AppImage.
    """
    if not info.appimage_url:
        raise UpdateError(f"Release {info.tag} has no AppImage asset")
    target = Path(target)
    open_url = opener or _open
    expected_sha = _expected_sha256(info, open_url, timeout)
    expected_size = info.appimage_size
    destination = target
    tmp_name: str | None = None
    digest = hashlib.sha256()
    try:
        try:
            tmp_fd, tmp_name = tempfile.mkstemp(
                dir=target.parent, prefix=f".{target.name}.", suffix=".part"
            )
        except OSError:
            destination = _fallback_destination(target)
            try:
                destination.parent.mkdir(parents=True, exist_ok=True)
                tmp_fd, tmp_name = tempfile.mkstemp(
                    dir=destination.parent,
                    prefix=f".{destination.name}.",
                    suffix=".part",
                )
            except OSError as exc:
                raise UpdateError(
                    f"Could not write to {target.parent} or {destination.parent}: {exc}"
                ) from exc

        written = 0
        with os.fdopen(tmp_fd, "wb") as handle:
            try:
                with open_url(info.appimage_url, timeout) as response:
                    total = expected_size
                    if total is None:
                        headers = getattr(response, "headers", None)
                        length = None
                        if headers is not None:
                            length = headers.get("Content-Length")
                        if isinstance(length, str) and length.isdigit() and int(length) > 0:
                            total = int(length)
                    first = True
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        if first:
                            if not chunk.startswith(b"\x7fELF"):
                                raise UpdateError("Downloaded file is not an AppImage")
                            first = False
                        handle.write(chunk)
                        digest.update(chunk)
                        written += len(chunk)
                        if progress is not None:
                            progress(written, total)
            except UpdateError:
                raise
            except (OSError, urllib.error.URLError) as exc:
                raise UpdateError(f"Download failed: {exc}") from exc
            handle.flush()
            os.fsync(handle.fileno())
        if tmp_name is None or written < 1024 * 1024:
            raise UpdateError("Downloaded AppImage is too small")
        if expected_size is not None and written != expected_size:
            raise UpdateError(
                f"Downloaded AppImage has the wrong size "
                f"({written} bytes, expected {expected_size})"
            )
        if expected_sha is not None and digest.hexdigest() != expected_sha:
            raise UpdateError("Downloaded AppImage checksum does not match")
        os.chmod(
            tmp_name,
            stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH,
        )
        if destination.exists():
            backup = destination.with_name(destination.name + ".bak")
            try:
                shutil.copy2(destination, backup)
            except OSError as exc:
                raise UpdateError(f"Could not back up {destination}: {exc}") from exc
        os.replace(tmp_name, destination)
        tmp_name = None
    except OSError as exc:
        raise UpdateError(f"Could not replace {destination}: {exc}") from exc
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
    return destination


def install_update(
    info: UpdateInfo,
    target: Path | None = None,
    *,
    timeout: float = 30.0,
    opener: Callable[[str, float], Any] | None = None,
    progress: ProgressCallback | None = None,
) -> Path:
    """Replace the running AppImage with the new release. Return the file path."""
    destination = target or running_appimage()
    if destination is None:
        raise UpdateError(
            "pike is not running from an AppImage. Update with: " + PIP_COMMAND
        )
    return download_update(
        info,
        Path(destination),
        timeout=timeout,
        opener=opener,
        progress=progress,
    )
