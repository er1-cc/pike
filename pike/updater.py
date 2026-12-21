"""Check GitHub for new pike releases and replace the running AppImage."""

from __future__ import annotations

import json
import os
import re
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
PIP_COMMAND = "pip install -U git+https://github.com/er1-cc/pike.git"


class UpdateError(RuntimeError):
    """An update check or install failed. The message is safe to show to the user."""


@dataclass(frozen=True)
class UpdateInfo:
    """A newer release published on GitHub."""

    version: str
    tag: str
    page_url: str
    appimage_url: str | None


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


def _open(url: str, timeout: float) -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"pike/{__version__}",
            "Accept": "application/vnd.github+json, application/octet-stream",
        },
    )
    return urllib.request.urlopen(request, timeout=timeout)


def _pick_appimage_url(assets: object) -> str | None:
    if not isinstance(assets, list):
        return None
    candidates: list[tuple[str, str]] = []
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = asset.get("name")
        url = asset.get("browser_download_url")
        if isinstance(name, str) and isinstance(url, str) and name.endswith(".AppImage"):
            candidates.append((name, url))
    for name, url in candidates:
        if "x86_64" in name:
            return url
    return candidates[0][1] if candidates else None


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
        with open_url(LATEST_JSON, timeout) as response:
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
    return UpdateInfo(
        version=tag.lstrip("vV"),
        tag=tag,
        page_url=page if isinstance(page, str) and page else RELEASES_PAGE,
        appimage_url=_pick_appimage_url(data.get("assets")),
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


def download_update(
    info: UpdateInfo,
    target: Path,
    *,
    timeout: float = 30.0,
    opener: Callable[[str, float], Any] | None = None,
) -> Path:
    """Download the release AppImage next to 'target' and replace it atomically."""
    if not info.appimage_url:
        raise UpdateError(f"Release {info.tag} has no AppImage asset")
    target = Path(target)
    open_url = opener or _open
    tmp_name: str | None = None
    try:
        tmp_fd, tmp_name = tempfile.mkstemp(
            dir=target.parent, prefix=f".{target.name}.", suffix=".part"
        )
        with os.fdopen(tmp_fd, "wb") as handle:
            try:
                with open_url(info.appimage_url, timeout) as response:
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
            except UpdateError:
                raise
            except (OSError, urllib.error.URLError) as exc:
                raise UpdateError(f"Download failed: {exc}") from exc
            handle.flush()
            os.fsync(handle.fileno())
        if tmp_name is None or os.path.getsize(tmp_name) < 1024 * 1024:
            raise UpdateError("Downloaded AppImage is too small")
        os.chmod(tmp_name, stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)
        os.replace(tmp_name, target)
        tmp_name = None
    except OSError as exc:
        raise UpdateError(f"Could not replace {target}: {exc}") from exc
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
    return target


def install_update(
    info: UpdateInfo,
    target: Path | None = None,
    *,
    timeout: float = 30.0,
    opener: Callable[[str, float], Any] | None = None,
) -> Path:
    """Replace the running AppImage with the new release. Return the file path."""
    destination = target or running_appimage()
    if destination is None:
        raise UpdateError(
            "pike is not running from an AppImage. Update with: " + PIP_COMMAND
        )
    return download_update(info, Path(destination), timeout=timeout, opener=opener)
