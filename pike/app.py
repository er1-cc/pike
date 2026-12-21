"""The pike Textual application: dashboard, widgets and customization sidebar."""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Callable

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.timer import Timer
from textual.widgets import Button, Digits, Input, Label, Select, Static, Switch

from . import __version__
from .config import (
    REFRESH_CHOICES,
    STYLES,
    TEXT_LIMIT,
    TIME_FORMATS,
    Config,
)
from .formatting import ascii_only, clock_parts
from .metrics import MetricsCollector, Snapshot
from .render import (
    render_brand,
    render_cheat_sheet,
    render_clock_ascii,
    render_context,
    render_date,
    render_disk,
    render_empty,
    render_footer,
    render_gpu,
    render_greeting,
    render_network,
    render_resources,
    render_status,
    render_swatch,
    render_system,
    render_temps,
)
from .themes import DEFAULT_THEME, THEMES, Palette, parse_custom_themes
from .updater import (
    PIP_COMMAND,
    UpdateInfo,
    check_for_update,
    install_update,
    running_appimage,
)

# Below this width the two top cards stack vertically and the customizer is full-screen.
NARROW_BREAKPOINT = 112
SPLIT_BREAKPOINT = 112
# A command typed in the command bar stops after this many seconds.
COMMAND_TIMEOUT = 60

SWITCH_FIELDS = {
    "sw-seconds": "show_seconds",
    "sw-date": "show_date",
    "sw-clock": "show_clock",
    "sw-resources": "show_resources",
    "sw-disk": "show_disk",
    "sw-network": "show_network",
    "sw-temps": "show_temps",
    "sw-gpu": "show_gpu",
    "sw-system": "show_system",
    "sw-compact": "compact",
    "sw-transparent": "transparent_background",
    "sw-check-updates": "check_updates",
    "sw-auto-update": "auto_update",
}


class HelpScreen(ModalScreen[None]):
    """Shortcut cheat sheet overlay. Any key or click closes it."""

    def __init__(self, pal: Palette, ascii_mode: bool = False) -> None:
        super().__init__()
        self._pal = pal
        self._ascii = ascii_mode

    def compose(self) -> ComposeResult:
        yield Static(render_cheat_sheet(self._pal, self._ascii), id="help-card")

    def on_mount(self) -> None:
        self.set_class(self._ascii, "style-ascii")

    def on_key(self, event: events.Key) -> None:
        if event.key == "ctrl+c":
            return
        event.stop()
        self.dismiss(None)

    def on_click(self, event: events.Click) -> None:
        event.stop()
        self.dismiss(None)


class CommandScreen(ModalScreen[None]):
    """Scrollable output of a shell command."""

    def __init__(
        self,
        command: str,
        output: str,
        returncode: int | None,
        pal: Palette,
        ascii_mode: bool = False,
    ) -> None:
        super().__init__()
        self._command = command
        self._output = output
        self._returncode = returncode
        self._pal = pal
        self._ascii = ascii_mode

    def compose(self) -> ComposeResult:
        with Vertical(id="command-card"):
            yield Static(
                Text(f"$ {self._command}", style=f"bold {self._pal.primary}"),
                id="command-title",
            )
            exit_text = "" if self._returncode in (0, None) else f"exit code {self._returncode}"
            yield Static(Text(exit_text, style=self._pal.error), id="command-exit")
            with VerticalScroll(id="command-output-scroll"):
                if self._output.strip():
                    body = Text.from_ansi(self._output.rstrip("\n"))
                else:
                    body = Text("(no output)", style=self._pal.muted)
                yield Static(body, id="command-output", markup=False)
            yield Static(
                Text("Esc or q closes; arrow keys scroll", style=self._pal.muted),
                id="command-help",
            )

    def on_mount(self) -> None:
        self.set_class(self._ascii, "style-ascii")
        self.query_one("#command-output-scroll", VerticalScroll).focus()

    def on_key(self, event: events.Key) -> None:
        if event.key == "ctrl+c":
            return
        if event.key in ("escape", "q", "enter"):
            event.stop()
            self.dismiss(None)


class PikeApp(App[None]):
    """Terminal dashboard with normal and ASCII widget styles."""

    CSS_PATH = "app.tcss"
    TITLE = "pike"
    ENABLE_COMMAND_PALETTE = False

    BINDINGS = [
        Binding("q", "quit", "Quit", show=False),
        Binding("c", "toggle_customizer", "Customize", show=False),
        Binding("s", "toggle_style", "Style", show=False),
        Binding("t", "cycle_theme", "Theme", show=False),
        Binding("r", "refresh", "Refresh", show=False),
        Binding("p", "toggle_pause", "Pause", show=False),
        Binding("m", "toggle_compact", "Compact", show=False),
        Binding("b", "toggle_transparent", "Transparent", show=False),
        Binding("colon", "focus_command", "Command", show=False),
        Binding("u", "update", "Update", show=False),
        Binding("k", "skip_version", "Skip update", show=False),
        Binding("question_mark", "show_help", "Help", show=False),
        Binding("h", "show_help", "Help", show=False),
        Binding("f1", "show_help", "Help", show=False),
        Binding("escape", "close_customizer", "Close", show=False),
    ]

    def __init__(
        self,
        config: Config,
        config_path: Path,
        *,
        save: bool = True,
        collector: MetricsCollector | None = None,
        now: Callable[[], datetime] | None = None,
        warning: str | None = None,
        update_checker: Callable[[], UpdateInfo | None] | None = None,
    ) -> None:
        super().__init__()
        self.config = config
        self.config_path = Path(config_path)
        self._save_enabled = save
        self._collector = collector or MetricsCollector()
        self._now = now or datetime.now
        self._warning = warning
        self._snapshot: Snapshot | None = None
        self._sampling = False
        self._clock_timer: Timer | None = None
        self._metrics_timer: Timer | None = None
        self._refresh_interval = config.refresh_seconds
        self._customizer_open = False
        self._paused = False
        self._layout_key: tuple[object, ...] | None = None
        self._width = 0
        self._update_checker = update_checker or check_for_update
        self._update: UpdateInfo | None = None
        self._manual_check = False
        self._updating = False
        self._command_running = False
        self.restart_path: Path | None = None

    # ------------------------------------------------------------------ setup

    def compose(self) -> ComposeResult:
        cfg = self.config
        pal = self.palette
        with Horizontal(id="root"):
            with Vertical(id="dashboard"):
                with Horizontal(id="topbar"):
                    yield Static(render_brand(pal, self._ascii), id="brand")
                    yield Static("", id="top-context")
                    yield Static("", id="top-status")
                    yield Static("", id="update-progress")
                with VerticalScroll(id="main"):
                    with Horizontal(id="top-row"):
                        with Vertical(id="clock-card", classes="card"):
                            with Horizontal(id="clock-digital"):
                                yield Digits("00:00", id="clock-digits")
                                yield Static("", id="clock-meridiem")
                            yield Static("", id="clock-ascii")
                            yield Static("", id="clock-date")
                            yield Static("", id="clock-greeting")
                        yield Static("", id="resources-card", classes="card")
                    with Horizontal(id="bottom-row"):
                        yield Static("", id="disk-card", classes="card")
                        yield Static("", id="network-card", classes="card")
                    with Horizontal(id="hardware-row"):
                        yield Static("", id="temps-card", classes="card")
                        yield Static("", id="gpu-card", classes="card")
                    yield Static("", id="system-card", classes="card")
                    yield Static("", id="empty-state")
                with Horizontal(id="command-bar"):
                    yield Static("$", id="command-prompt")
                    yield Input(
                        placeholder="Type a command, e.g. fastfetch",
                        id="command-input",
                    )
                yield Static("", id="footer")
            with Vertical(id="customizer"):
                with Horizontal(id="customizer-header"):
                    yield Static("", id="customizer-title")
                    yield Static("", id="customizer-hint")
                yield Static("", id="customizer-swatch")
                with VerticalScroll(id="customizer-scroll"):
                    yield Static("Appearance", classes="section-title")
                    yield Label("Theme", classes="field-label")
                    yield Select(
                        [(item.name, key) for key, item in self._all_palettes().items()],
                        value=cfg.theme,
                        allow_blank=False,
                        id="theme-select",
                        classes="picker",
                    )
                    yield Label("Widget style", classes="field-label")
                    with Horizontal(classes="segmented"):
                        yield Button("Normal widgets", id="style-normal", classes="seg")
                        yield Button("ASCII terminal", id="style-ascii", classes="seg")
                    yield Label("Time format", classes="field-label")
                    yield Select(
                        [("24-hour", "24h"), ("12-hour", "12h")],
                        value=cfg.time_format,
                        allow_blank=False,
                        id="time-format-select",
                        classes="picker",
                    )
                    yield Label("Refresh interval", classes="field-label")
                    yield Select(
                        [(f"{value:g} s", value) for value in REFRESH_CHOICES],
                        value=cfg.refresh_seconds,
                        allow_blank=False,
                        id="refresh-select",
                        classes="picker",
                    )

                    yield Static("Features", classes="section-title")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.show_seconds, id="sw-seconds", animate=False)
                        yield Label("Show seconds")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.show_date, id="sw-date", animate=False)
                        yield Label("Show date")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.compact, id="sw-compact", animate=False)
                        yield Label("Compact layout")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.transparent_background, id="sw-transparent", animate=False)
                        yield Label("Transparent background")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.show_clock, id="sw-clock", animate=False)
                        yield Label("Clock widget")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.show_resources, id="sw-resources", animate=False)
                        yield Label("Resources widget")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.show_disk, id="sw-disk", animate=False)
                        yield Label("Disk usage widget")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.show_network, id="sw-network", animate=False)
                        yield Label("Network activity widget")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.show_temps, id="sw-temps", animate=False)
                        yield Label("Temperature widget")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.show_gpu, id="sw-gpu", animate=False)
                        yield Label("GPU widget")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.show_system, id="sw-system", animate=False)
                        yield Label("System widget")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.check_updates, id="sw-check-updates", animate=False)
                        yield Label("Check for updates at start")
                    with Horizontal(classes="switch-row"):
                        yield Switch(value=cfg.auto_update, id="sw-auto-update", animate=False)
                        yield Label("Install updates automatically (AppImage)")

                    yield Static("Personal", classes="section-title")
                    yield Label("Greeting (empty = automatic)", classes="field-label")
                    yield Input(
                        value=cfg.greeting,
                        placeholder="Good evening",
                        max_length=TEXT_LIMIT,
                        id="input-greeting",
                    )
                    yield Label("Display name (empty = username)", classes="field-label")
                    yield Input(
                        value=cfg.display_name,
                        placeholder=self._collector.info.get("user", "user"),
                        max_length=TEXT_LIMIT,
                        id="input-name",
                    )
                with Horizontal(id="customizer-actions"):
                    yield Button("Reset defaults", id="reset-btn", variant="default")
                    yield Button("Done", id="done-btn", variant="primary")

    def on_mount(self) -> None:
        for theme in self._all_palettes().values():
            self.register_theme(theme.to_textual())
        self._width = self.size.width or self._width
        self._sync_controls()
        self.theme = f"pike-{self.palette.key}"
        self._sync_border_titles()
        self._sync_style_buttons()
        self._sync_layout(force=True)
        self._apply_chrome()
        self._snapshot = self._collector.sample()
        self._render_views()
        self.call_after_refresh(self._rerender)
        self._clock_timer = self.set_interval(1.0, self._clock_tick)
        self._restart_metrics_timer()
        if self._warning:
            self.notify(self._warning, title="pike config", severity="warning", timeout=6)
        if self.config.check_updates:
            self._start_update_check()

    # ------------------------------------------------------------- properties

    def _all_palettes(self) -> dict[str, Palette]:
        """Built-in themes first, then custom themes from the config."""
        custom, _ = parse_custom_themes(self.config.custom_themes)
        palettes = dict(THEMES)
        palettes.update(custom)
        return palettes

    @property
    def palette(self) -> Palette:
        palettes = self._all_palettes()
        return palettes.get(self.config.theme, palettes[DEFAULT_THEME])

    @property
    def _ascii(self) -> bool:
        return self.config.widget_style == "ascii"

    # ---------------------------------------------------------------- actions

    def action_toggle_customizer(self) -> None:
        self._customizer_open = not self._customizer_open
        self._sync_layout()
        self._apply_chrome()
        if self._customizer_open:
            self.query_one("#done-btn", Button).focus()
        else:
            self.set_focus(None)

    def action_focus_command(self) -> None:
        if self._customizer_open:
            self.action_close_customizer()
        self.query_one("#command-input", Input).focus()

    def action_close_customizer(self) -> None:
        focused = self.focused
        if isinstance(focused, Input) and focused.id == "command-input":
            self.set_focus(None)
            return
        if self._customizer_open:
            self._customizer_open = False
            self._sync_layout()
            self._apply_chrome()
            self.set_focus(None)

    def action_toggle_style(self) -> None:
        new_style = "normal" if self._ascii else "ascii"
        if self._set_style(new_style):
            label = "ASCII terminal widgets" if new_style == "ascii" else "normal widgets"
            self.notify(f"Widget style: {label}", title="pike", timeout=2)

    def action_cycle_theme(self) -> None:
        keys = list(self._all_palettes())
        index = keys.index(self.config.theme) + 1 if self.config.theme in keys else 0
        theme_key = keys[index % len(keys)]
        self._set_theme(theme_key)
        self.query_one("#theme-select", Select).value = theme_key
        self.notify(f"Theme: {self.palette.name}", title="pike", timeout=2)

    def action_refresh(self) -> None:
        self._snapshot = self._collector.sample()
        self._render_views()
        self.notify("Metrics refreshed", title="pike", timeout=2)

    def action_toggle_pause(self) -> None:
        self._paused = not self._paused
        self._clock_tick()
        self.notify(
            "Metrics paused" if self._paused else "Metrics resumed",
            title="pike",
            timeout=2,
        )

    def action_toggle_compact(self) -> None:
        self.config.compact = not self.config.compact
        self._sync_controls()
        self._apply_config()
        self.notify(
            "Compact layout on" if self.config.compact else "Compact layout off",
            title="pike",
            timeout=2,
        )

    def action_toggle_transparent(self) -> None:
        self.config.transparent_background = not self.config.transparent_background
        self._sync_controls()
        self._apply_config()
        self.notify(
            "Transparent background on"
            if self.config.transparent_background
            else "Transparent background off",
            title="pike",
            timeout=2,
        )

    # ------------------------------------------------------------------ update

    def action_update(self) -> None:
        if self._updating:
            self.notify("Update already in progress", title="pike", timeout=2)
            return
        if self._update is not None:
            info = self._update
            if running_appimage() is None:
                self.notify(
                    f"Update {info.tag} available. Update with: {PIP_COMMAND}",
                    title="Update",
                    timeout=10,
                )
                return
            self._start_update_install()
            return
        self._manual_check = True
        self.notify("Checking for updates...", title="pike", timeout=2)
        self._start_update_check()

    def action_skip_version(self) -> None:
        if self._updating:
            self.notify("Update already in progress", title="Update", timeout=2)
            return
        info = self._update
        if info is None:
            self.notify("No update to skip", title="Update", timeout=2)
            return
        self.config.skip_version = info.version
        if self._save_enabled:
            try:
                self.config.save(self.config_path)
            except OSError as exc:
                self.notify(
                    f"Could not save settings: {exc}",
                    title="pike",
                    severity="warning",
                    timeout=4,
                )
        self._update = None
        self.notify(
            f"Skipping pike {info.version}. Press u to install it anyway.",
            title="Update",
            timeout=4,
        )

    def _start_update_check(self) -> None:
        self.run_worker(
            self._check_update_worker,
            thread=True,
            group="update-check",
            exclusive=True,
            exit_on_error=False,
        )

    def _check_update_worker(self) -> None:
        try:
            info = self._update_checker()
        except Exception:
            info = None
        try:
            self.call_from_thread(self._on_update_checked, info)
        except Exception:
            pass

    def _on_update_checked(self, info: UpdateInfo | None) -> None:
        manual = self._manual_check
        self._manual_check = False
        if info is None:
            if manual:
                self.notify(f"pike {__version__} is up to date", title="pike", timeout=3)
            return
        if not manual and info.version == self.config.skip_version:
            return
        self._update = info
        if self.config.auto_update and running_appimage() is not None:
            self.notify(
                f"Update {info.tag} found. Installing in the background...",
                title="Update",
                timeout=4,
            )
            self._start_update_install()
        elif running_appimage() is None:
            self.notify(
                f"Update {info.tag} available. Update with: {PIP_COMMAND}",
                title="Update",
                timeout=10,
            )
        else:
            self.notify(
                f"Update available: {info.tag}. Press u to install.",
                title="Update",
                timeout=10,
            )

    def _start_update_install(self) -> None:
        if self._update is None or self._updating:
            return
        self._updating = True
        info = self._update
        self._set_update_progress("update 0%")
        self.notify(f"Downloading pike {info.version}...", title="Update", timeout=4)
        self.run_worker(
            self._install_update_worker,
            thread=True,
            group="update-install",
            exclusive=True,
            exit_on_error=False,
        )

    def _update_progress(self, done: int, total: int | None) -> None:
        from .updater import format_mb

        if total:
            percent = min(100, int(done * 100 / total))
            text = f"update {percent}%"
        else:
            text = f"update {format_mb(done)}"
        try:
            self.call_from_thread(self._set_update_progress, text)
        except Exception:
            pass

    def _set_update_progress(self, text: str) -> None:
        try:
            self.query_one("#update-progress", Static).update(text)
        except Exception:
            pass

    def _install_update_worker(self) -> None:
        info = self._update
        error: str | None = None
        path: Path | None = None
        try:
            if info is not None:
                path = install_update(info, progress=self._update_progress)
        except Exception as exc:
            error = str(exc)
        try:
            self.call_from_thread(
                self._on_update_installed, error, str(path) if path is not None else None
            )
        except Exception:
            pass

    def _on_update_installed(self, error: str | None, path: str | None = None) -> None:
        self._updating = False
        self._set_update_progress("")
        info = self._update
        if error:
            self.notify(f"Update failed: {error}", title="Update", severity="error", timeout=8)
            return
        version = info.version if info is not None else ""
        self._update = None
        current = running_appimage()
        if path is not None:
            destination = Path(path)
            if current is not None and destination != current:
                self.notify(
                    f"Updated to pike {version}. Saved to {destination}. Restarting...",
                    title="Update",
                    timeout=4,
                )
            else:
                self.notify(
                    f"Updated to pike {version}. Restarting...",
                    title="Update",
                    timeout=4,
                )
            self.restart_path = destination
            self.exit()
            return
        self.notify(
            f"Updated to pike {version}. Restart pike to use it.",
            title="Update",
            timeout=10,
        )

    def action_show_help(self) -> None:
        self.push_screen(HelpScreen(self.palette, self._ascii))

    def action_reset_defaults(self) -> None:
        defaults = Config(custom_themes=dict(self.config.custom_themes))
        if self.config == defaults:
            return
        self.config = defaults
        self._sync_controls()
        self._apply_config()
        self.notify("Settings reset to defaults", title="pike", timeout=2)

    def action_quit(self) -> None:
        self.exit()

    # ------------------------------------------------------------ config sync

    def _set_style(self, style: str) -> bool:
        if style not in STYLES or style == self.config.widget_style:
            return False
        self.config.widget_style = style
        self._apply_config()
        return True

    def _set_theme(self, theme_key: str) -> bool:
        if theme_key == self.config.theme or theme_key not in self._all_palettes():
            return False
        self.config.theme = theme_key
        self._apply_config()
        return True

    def _sync_controls(self) -> None:
        """Push config values into the customizer controls (no feedback loops)."""
        cfg = self.config
        self.query_one("#theme-select", Select).value = cfg.theme
        self.query_one("#time-format-select", Select).value = cfg.time_format
        self.query_one("#refresh-select", Select).value = cfg.refresh_seconds
        for widget_id, attr in SWITCH_FIELDS.items():
            self.query_one(f"#{widget_id}", Switch).value = bool(getattr(cfg, attr))
        self.query_one("#input-greeting", Input).value = cfg.greeting
        self.query_one("#input-name", Input).value = cfg.display_name

    def _apply_config(self, *, save: bool = True) -> None:
        """Apply the current config to every widget, theme and file."""
        self.theme = f"pike-{self.palette.key}"
        self._sync_border_titles()
        self._sync_style_buttons()
        self._sync_layout()
        self._apply_chrome()
        if self._snapshot is not None:
            self._render_views()
        if save and self._save_enabled:
            try:
                self.config.save(self.config_path)
            except OSError as exc:
                self.notify(
                    f"Could not save settings: {exc}",
                    title="pike",
                    severity="warning",
                    timeout=4,
                )
        if self._metrics_timer is not None and self._refresh_interval != self.config.refresh_seconds:
            self._restart_metrics_timer()

    def _sync_border_titles(self) -> None:
        ascii_mode = self._ascii
        for card_id, title in (
            ("clock-card", "Clock"),
            ("resources-card", "Resources"),
            ("disk-card", "Disk"),
            ("network-card", "Network"),
            ("temps-card", "Temps"),
            ("gpu-card", "GPU"),
            ("system-card", "System"),
        ):
            card = self.query_one(f"#{card_id}")
            card.border_title = title.lower() if ascii_mode else title

    def _sync_style_buttons(self) -> None:
        normal_btn = self.query_one("#style-normal", Button)
        ascii_btn = self.query_one("#style-ascii", Button)
        normal_btn.variant = "primary" if self.config.widget_style == "normal" else "default"
        ascii_btn.variant = "primary" if self.config.widget_style == "ascii" else "default"

    def _viewport_width(self) -> int:
        """Current terminal width. During on_resize, self.size still holds the old width."""
        return self._width or self.size.width or 120

    def _sync_layout(self, *, force: bool = False) -> None:
        """Update screen classes for style, visibility and responsive layout."""
        cfg = self.config
        width = self._viewport_width()
        narrow = width < NARROW_BREAKPOINT
        full = self._customizer_open and width < SPLIT_BREAKPOINT
        screen = self.screen

        screen.set_class(self._ascii, "style-ascii")
        screen.set_class(cfg.compact, "compact")
        screen.set_class(narrow, "narrow")
        screen.set_class(self._customizer_open, "customizer-open")
        screen.set_class(full, "customizer-full")
        screen.set_class(not cfg.show_clock, "hide-clock")
        screen.set_class(not cfg.show_resources, "hide-resources")
        screen.set_class(not cfg.show_disk, "hide-disk")
        screen.set_class(not cfg.show_network, "hide-network")
        screen.set_class(not cfg.show_temps, "hide-temps")
        screen.set_class(not cfg.show_gpu, "hide-gpu")
        screen.set_class(not cfg.show_system, "hide-system")
        no_top = not (cfg.show_clock or cfg.show_resources)
        no_bottom = not (cfg.show_disk or cfg.show_network)
        no_hardware = not (cfg.show_temps or cfg.show_gpu)
        screen.set_class(no_top, "no-top")
        screen.set_class(no_bottom, "no-bottom")
        screen.set_class(no_hardware, "no-hardware")
        screen.set_class(
            no_top and no_bottom and no_hardware and not cfg.show_system, "all-hidden"
        )
        screen.set_class(cfg.transparent_background, "transparent-bg")
        # Keep the terminal's default background (SGR 49) instead of mapping it
        # to an RGB color, so the terminal emulator's transparency shows through.
        self.ansi_color = True if cfg.transparent_background else None

        key = (
            width,
            cfg.widget_style,
            cfg.compact,
            cfg.transparent_background,
            cfg.show_clock,
            cfg.show_resources,
            cfg.show_disk,
            cfg.show_network,
            cfg.show_temps,
            cfg.show_gpu,
            cfg.show_system,
            self._customizer_open,
            full,
            cfg.greeting,
            cfg.display_name,
            cfg.show_seconds,
            cfg.show_date,
            cfg.time_format,
            cfg.refresh_seconds,
        )
        if force or key != self._layout_key:
            self._layout_key = key
            self.call_after_refresh(self._rerender)

    def _apply_chrome(self) -> None:
        """Update texts that do not depend on the metrics snapshot."""
        pal = self.palette
        now = self._now()
        self.query_one("#brand", Static).update(render_brand(pal, self._ascii))
        self.query_one("#top-context", Static).update(render_context(pal, now, self.config))
        self.query_one("#top-status", Static).update(render_status(pal, now, self._paused))
        self.query_one("#footer", Static).update(
            render_footer(pal, self._ascii, max(10, self._viewport_width() - 2))
        )
        self.query_one("#empty-state", Static).update(render_empty(pal, self._ascii))
        hint = "live preview" if self._customizer_open and not self._customizer_full() else ""
        self.query_one("#customizer-title", Static).update(
            Text("Customize", style=f"bold {pal.primary}")
        )
        self.query_one("#customizer-hint", Static).update(Text(hint, style=pal.muted))
        self.query_one("#customizer-swatch", Static).update(render_swatch(pal))

    def _customizer_full(self) -> bool:
        return self._customizer_open and self._viewport_width() < SPLIT_BREAKPOINT

    # ----------------------------------------------------------- event handlers

    def on_resize(self, event: events.Resize) -> None:
        self._width = event.size.width
        self._sync_layout()
        self._apply_chrome()

    def on_select_changed(self, event: Select.Changed) -> None:
        event.stop()
        select_id = event.select.id
        value = event.value
        if select_id == "theme-select":
            if isinstance(value, str):
                self._set_theme(value)
        elif select_id == "time-format-select":
            if isinstance(value, str) and value in TIME_FORMATS and value != self.config.time_format:
                self.config.time_format = value
                self._apply_config()
        elif select_id == "refresh-select":
            try:
                seconds = float(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                return
            if seconds in REFRESH_CHOICES and seconds != self.config.refresh_seconds:
                self.config.refresh_seconds = seconds
                self._apply_config()

    def on_switch_changed(self, event: Switch.Changed) -> None:
        event.stop()
        attr = SWITCH_FIELDS.get(event.switch.id or "")
        if attr is None:
            return
        value = bool(event.value)
        if getattr(self.config, attr) == value:
            return
        setattr(self.config, attr, value)
        self._apply_config()

    def on_input_changed(self, event: Input.Changed) -> None:
        attr = {"input-greeting": "greeting", "input-name": "display_name"}.get(event.input.id or "")
        if attr is None:
            return
        value = event.value.replace("\n", " ").strip()[:TEXT_LIMIT]
        if getattr(self.config, attr) == value:
            return
        setattr(self.config, attr, value)
        self._apply_config()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "command-input":
            return
        event.stop()
        command = event.value.strip()
        event.input.value = ""
        self.set_focus(None)
        if not command:
            return
        if self._command_running:
            self.notify("A command is already running", title="Command", timeout=2)
            return
        self._command_running = True
        self.notify(f"Running: {command}", title="Command", timeout=2)
        self.run_worker(
            self._command_worker(command),
            group="command",
            exclusive=True,
            exit_on_error=False,
        )

    async def _command_worker(self, command: str) -> None:
        output = ""
        returncode: int | None = None
        try:
            process = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                cwd=str(Path.home()),
            )
            try:
                stdout, _ = await asyncio.wait_for(
                    process.communicate(), timeout=COMMAND_TIMEOUT
                )
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                output = f"Command timed out after {COMMAND_TIMEOUT} seconds."
                returncode = -1
            else:
                output = stdout.decode("utf-8", errors="replace")
                returncode = process.returncode
        except Exception as exc:
            output = f"Could not run command: {exc}"
            returncode = -1
        finally:
            self._command_running = False
        self.push_screen(
            CommandScreen(command, output, returncode, self.palette, self._ascii)
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if button_id == "style-normal":
            self._set_style("normal")
        elif button_id == "style-ascii":
            self._set_style("ascii")
        elif button_id == "reset-btn":
            self.action_reset_defaults()
        elif button_id == "done-btn":
            self.action_close_customizer()

    # ----------------------------------------------------------------- render

    def _rerender(self) -> None:
        if self._snapshot is not None:
            self._render_views()

    def _clock_tick(self) -> None:
        self._render_clock()
        pal = self.palette
        now = self._now()
        self.query_one("#top-context", Static).update(render_context(pal, now, self.config))
        self.query_one("#top-status", Static).update(render_status(pal, now, self._paused))

    def _render_clock(self) -> None:
        cfg = self.config
        pal = self.palette
        now = self._now()
        digits, meridiem = clock_parts(now, cfg)
        self.query_one("#clock-digits", Digits).update(digits)
        clock_ascii = self.query_one("#clock-ascii", Static)
        clock_ascii.update(render_clock_ascii(cfg, pal, now, self._content_width(clock_ascii, 40)))
        self.query_one("#clock-meridiem", Static).update(
            ascii_only(meridiem) if self._ascii else meridiem
        )
        self.query_one("#clock-date", Static).update(render_date(cfg, pal, now))
        user = self._snapshot.user if self._snapshot is not None else self._collector.info.get("user", "")
        self.query_one("#clock-greeting", Static).update(render_greeting(cfg, pal, now, user))

    def _content_width(self, widget: Static, fallback: int = 60) -> int:
        width = widget.content_size.width
        if width <= 0:
            width = widget.size.width - 4
        if width <= 0:
            width = fallback
        # Keep one column free: Textual measures auto height one cell narrower
        # than the rendered content box, which would otherwise wrap a full-width line.
        return max(24, int(width) - 1)

    def _render_views(self) -> None:
        snap = self._snapshot
        if snap is None:
            return
        cfg = self.config
        pal = self.palette
        self._render_clock()
        resources_card = self.query_one("#resources-card", Static)
        resources_card.update(
            render_resources(
                cfg,
                pal,
                snap,
                self._collector.history,
                self._content_width(resources_card, 60),
            )
        )
        disk_card = self.query_one("#disk-card", Static)
        disk_card.update(render_disk(cfg, pal, snap, self._content_width(disk_card, 50)))
        network_card = self.query_one("#network-card", Static)
        network_card.update(
            render_network(
                cfg,
                pal,
                snap,
                self._collector.history,
                self._content_width(network_card, 50),
            )
        )
        temps_card = self.query_one("#temps-card", Static)
        temps_card.update(render_temps(cfg, pal, snap, self._content_width(temps_card, 50)))
        gpu_card = self.query_one("#gpu-card", Static)
        gpu_card.update(render_gpu(cfg, pal, snap, self._content_width(gpu_card, 50)))
        system_card = self.query_one("#system-card", Static)
        system_card.update(render_system(cfg, pal, snap, self._content_width(system_card, 80)))

    # ---------------------------------------------------------------- metrics

    def _restart_metrics_timer(self) -> None:
        if self._metrics_timer is not None:
            self._metrics_timer.stop()
        self._refresh_interval = self.config.refresh_seconds
        self._metrics_timer = self.set_interval(self._refresh_interval, self._on_metrics_interval)

    def _on_metrics_interval(self) -> None:
        if self._sampling or self._paused:
            return
        self._sampling = True
        self.run_worker(self._collect_metrics(), group="metrics", exclusive=True, exit_on_error=False)

    async def _collect_metrics(self) -> None:
        try:
            snapshot = await asyncio.to_thread(self._collector.sample)
            self._snapshot = snapshot
            self._render_views()
        except Exception:
            # Never crash the dashboard because one reading failed.
            pass
        finally:
            self._sampling = False
