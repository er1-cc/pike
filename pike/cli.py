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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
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
