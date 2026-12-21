"""Command line entry point for pike."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from . import __version__
from .config import STYLES, TEXT_LIMIT, Config, default_config_path, load_config
from .themes import THEME_KEYS, get_palette, parse_custom_themes


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pike",
        description="pike - a modern CachyOS terminal dashboard with normal and ASCII widgets.",
    )
    parser.add_argument("--version", action="version", version=f"pike {__version__}")
    parser.add_argument(
        "--style",
        choices=STYLES,
        help="widget style: 'normal' cards or 'ascii' terminal art",
    )
    parser.add_argument(
        "--theme",
        metavar="THEME",
        help="color theme (" + ", ".join(THEME_KEYS) + ", or a custom theme from config)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        metavar="PATH",
        help="config file (default: $XDG_CONFIG_HOME/pike/config.json or ~/.config/pike/config.json)",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="do not write settings changes back to the config file",
    )
    parser.add_argument(
        "--check-update",
        action="store_true",
        help="check GitHub for a newer release and exit",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="install the latest release (AppImage only) and exit",
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        "--once",
        action="store_true",
        help="print one text snapshot and exit",
    )
    output.add_argument(
        "--json",
        action="store_true",
        help="print one JSON snapshot and exit",
    )
    return parser


def snapshot_to_dict(snapshot: object) -> dict[str, object]:
    """Convert a Snapshot to JSON-safe data."""
    data = asdict(snapshot)  # type: ignore[call-overload]
    timestamp = data.get("timestamp")
    if isinstance(timestamp, (int, float)):
        data["timestamp_iso"] = datetime.fromtimestamp(
            float(timestamp), timezone.utc
        ).isoformat()
    temps = data.get("temps")
    if isinstance(temps, (list, tuple)):
        data["temps"] = [
            {"label": label, "temp_c": temp} for label, temp in temps
        ]
    data["version"] = __version__
    return data


def format_once_text(config: Config, snapshot: object) -> str:
    """Render one plain-text snapshot for --once."""
    from .metrics import Snapshot
    from .render import (
        render_disk,
        render_gpu,
        render_network,
        render_resources,
        render_system,
        render_temps,
    )

    snap = snapshot
    if not isinstance(snap, Snapshot):  # pragma: no cover - defensive
        return ""
    custom, _ = parse_custom_themes(config.custom_themes)
    pal = get_palette(config.theme, custom)
    width = 78
    sections = [
        render_resources(config, pal, snap, {}, width),
        render_disk(config, pal, snap, width),
        render_network(config, pal, snap, {}, width),
        render_temps(config, pal, snap, width),
        render_gpu(config, pal, snap, width),
        render_system(config, pal, snap, width),
    ]
    blocks: list[str] = []
    for section in sections:
        lines = [
            line.rstrip()
            for line in section.plain.splitlines()
            if line.strip() not in ("↓", "↑")
        ]
        while lines and not lines[-1]:
            lines.pop()
        if lines:
            blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _print_progress(done: int, total: int | None) -> None:
    from .updater import format_mb

    if total:
        percent = min(100, int(done * 100 / total))
        print(f"\r  {percent:3d}%  {format_mb(done)} / {format_mb(total)}", end="", flush=True)
    else:
        print(f"\r  {format_mb(done)}", end="", flush=True)


def _run_update_cli(install: bool) -> int:
    from .updater import UpdateError, check_for_update, install_update, running_appimage

    try:
        info = check_for_update()
    except UpdateError as exc:
        print(f"pike: {exc}", file=sys.stderr)
        return 1
    if info is None:
        print(f"pike {__version__} is up to date")
        return 0
    if not install:
        print(f"Update available: pike {info.version}")
        print(info.page_url)
        return 0
    appimage = running_appimage()
    if appimage is None:
        print(f"Update available: pike {info.version}")
        print("pike is not running from an AppImage. Update with:")
        print("  pip install -U git+https://github.com/er1-cc/pike.git")
        return 1
    print(f"Downloading pike {info.version}...")
    try:
        path = install_update(info, appimage, progress=_print_progress)
    except UpdateError as exc:
        print()
        print(f"pike: {exc}", file=sys.stderr)
        return 1
    print()
    if path != appimage:
        print(f"Saved pike {info.version} to {path}.")
        print(f"The folder of {appimage} is not writable, so the old file is unchanged.")
        print("Run the new file instead.")
    else:
        print(f"Updated {path} to pike {info.version}. Restart pike to use it.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.check_update or args.update:
        return _run_update_cli(install=args.update)
    config_path = args.config.expanduser() if args.config else default_config_path()
    config, warning = load_config(config_path)

    available = list(THEME_KEYS) + [
        key for key in config.custom_themes if key not in THEME_KEYS
    ]
    if args.theme and args.theme not in available:
        print(f"pike: unknown theme: {args.theme}", file=sys.stderr)
        print("Available themes: " + ", ".join(available), file=sys.stderr)
        return 2

    overridden = False
    if args.style and config.widget_style != args.style:
        config.widget_style = args.style
        overridden = True
    if args.theme and config.theme != args.theme:
        config.theme = args.theme
        overridden = True

    if args.once or args.json:
        from .metrics import MetricsCollector

        collector = MetricsCollector()
        time.sleep(0.15)
        snapshot = collector.sample()
        if args.json:
            print(json.dumps(snapshot_to_dict(snapshot), indent=2, sort_keys=True))
        else:
            print(format_once_text(config, snapshot))
        return 0

    if overridden and not args.no_save:
        try:
            config.save(config_path)
        except OSError as exc:
            print(
                f"pike: warning: could not save {config_path}: {exc}",
                file=sys.stderr,
            )

    # Import here so --help and --version start without loading Textual.
    from .app import PikeApp

    app = PikeApp(config, config_path, save=not args.no_save, warning=warning)
    app.run()
    if app.restart_path is not None:
        target = str(app.restart_path)
        try:
            os.execv(target, [target, *sys.argv[1:]])
        except OSError as exc:
            print(f"pike: could not restart from {target}: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
