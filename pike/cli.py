"""Command line entry point for pike."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .config import STYLES, TEXT_LIMIT, Config, default_config_path, load_config
from .themes import THEME_KEYS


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
        choices=THEME_KEYS,
        metavar="THEME",
        help="color theme (" + ", ".join(THEME_KEYS) + ")",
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
    return parser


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

    overridden = False
    if args.style and config.widget_style != args.style:
        config.widget_style = args.style
        overridden = True
    if args.theme and config.theme != args.theme:
        config.theme = args.theme
        overridden = True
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
