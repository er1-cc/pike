"""User settings for pike, stored as JSON."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .themes import DEFAULT_THEME, THEME_KEYS

APP_NAME = "pike"
STYLES = ("normal", "ascii")
TIME_FORMATS = ("24h", "12h")
REFRESH_CHOICES = (0.5, 1.0, 2.0, 5.0)
TEXT_LIMIT = 32


@dataclass
class Config:
    """All customization options. Defaults give a clean first run."""

    theme: str = DEFAULT_THEME
    widget_style: str = "normal"
    time_format: str = "24h"
    show_seconds: bool = True
    show_date: bool = True
    greeting: str = ""
    display_name: str = ""
    show_clock: bool = True
    show_resources: bool = True
    show_disk: bool = True
    show_network: bool = True
    show_system: bool = True
    compact: bool = False
    transparent_background: bool = False
    check_updates: bool = True
    auto_update: bool = False
    skip_version: str = ""
    refresh_seconds: float = 1.0

    @classmethod
    def from_dict(cls, data: object) -> "Config":
        """Build a config from untrusted JSON data. Bad fields fall back to defaults."""
        cfg = cls()
        if not isinstance(data, dict):
            return cfg

        theme = data.get("theme")
        if isinstance(theme, str) and theme in THEME_KEYS:
            cfg.theme = theme

        style = data.get("widget_style")
        if isinstance(style, str) and style in STYLES:
            cfg.widget_style = style

        time_format = data.get("time_format")
        if isinstance(time_format, str) and time_format in TIME_FORMATS:
            cfg.time_format = time_format

        for key in (
            "show_seconds",
            "show_date",
            "show_clock",
            "show_resources",
            "show_disk",
            "show_network",
            "show_system",
            "compact",
            "transparent_background",
            "check_updates",
            "auto_update",
        ):
            value = data.get(key)
            if isinstance(value, bool):
                setattr(cfg, key, value)

        for key in ("greeting", "display_name"):
            value = data.get(key)
            if isinstance(value, str):
                setattr(cfg, key, value.replace("\n", " ").strip()[:TEXT_LIMIT])

        skip_version = data.get("skip_version")
        if isinstance(skip_version, str):
            cfg.skip_version = skip_version.strip().lstrip("vV")[:TEXT_LIMIT]

        refresh = data.get("refresh_seconds")
        if (
            isinstance(refresh, (int, float))
            and not isinstance(refresh, bool)
            and float(refresh) in REFRESH_CHOICES
        ):
            cfg.refresh_seconds = float(refresh)

        return cfg

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def save(self, path: Path) -> None:
        """Write the config atomically, so a crash never leaves a half-written file."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n"
        tmp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=path.parent,
                prefix=f".{path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                tmp_name = handle.name
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, path)
            tmp_name = None
        finally:
            if tmp_name is not None:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass


def default_config_path() -> Path:
    """Resolve the config path: PIKE_CONFIG, then XDG_CONFIG_HOME, then ~/.config."""
    override = os.environ.get("PIKE_CONFIG")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".config"
    return root / APP_NAME / "config.json"


def load_config(path: Path) -> tuple[Config, str | None]:
    """Load a config file. Returns (config, warning). Never raises for bad files."""
    path = Path(path)
    if not path.exists():
        return Config(), None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return Config(), f"Could not read {path}: {exc}. Using defaults."
    if not isinstance(raw, dict):
        return Config(), f"Ignored {path}: expected a JSON object. Using defaults."
    return Config.from_dict(raw), None
