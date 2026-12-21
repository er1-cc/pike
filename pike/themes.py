"""Color themes for pike.

Every palette is used twice:
* as a Textual theme (for borders, buttons, inputs and other standard widgets)
* as a Rich color table (for the dashboard widgets pike draws itself)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from textual.theme import Theme

PALETTE_COLORS: tuple[str, ...] = (
    "primary",
    "secondary",
    "accent",
    "success",
    "warning",
    "error",
    "foreground",
    "muted",
    "background",
    "surface",
    "panel",
    "track",
)
_THEME_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


@dataclass(frozen=True)
class Palette:
    key: str
    name: str
    primary: str
    secondary: str
    accent: str
    success: str
    warning: str
    error: str
    foreground: str
    muted: str
    background: str
    surface: str
    panel: str
    track: str

    def to_textual(self) -> Theme:
        return Theme(
            name=f"pike-{self.key}",
            primary=self.primary,
            secondary=self.secondary,
            accent=self.accent,
            success=self.success,
            warning=self.warning,
            error=self.error,
            foreground=self.foreground,
            background=self.background,
            surface=self.surface,
            panel=self.panel,
            dark=True,
        )


THEMES: dict[str, Palette] = {
    "cachyos": Palette(
        key="cachyos",
        name="CachyOS",
        primary="#23A8E0",
        secondary="#8B7CFF",
        accent="#4DE3C1",
        success="#4ADE80",
        warning="#FBBF24",
        error="#F87171",
        foreground="#E6F1FF",
        muted="#8AA3BF",
        background="#0A1420",
        surface="#0F1D2E",
        panel="#13263C",
        track="#1E3A57",
    ),
    "catppuccin": Palette(
        key="catppuccin",
        name="Catppuccin Mocha",
        primary="#89B4FA",
        secondary="#CBA6F7",
        accent="#94E2D5",
        success="#A6E3A1",
        warning="#F9E2AF",
        error="#F38BA8",
        foreground="#CDD6F4",
        muted="#7F849C",
        background="#11111B",
        surface="#1E1E2E",
        panel="#181825",
        track="#313244",
    ),
    "tokyo-night": Palette(
        key="tokyo-night",
        name="Tokyo Night",
        primary="#7AA2F7",
        secondary="#BB9AF7",
        accent="#7DCFFF",
        success="#9ECE6A",
        warning="#E0AF68",
        error="#F7768E",
        foreground="#C0CAF5",
        muted="#6B739D",
        background="#16161E",
        surface="#1A1B26",
        panel="#1F2335",
        track="#292E42",
    ),
    "nord": Palette(
        key="nord",
        name="Nord",
        primary="#88C0D0",
        secondary="#B48EAD",
        accent="#8FBCBB",
        success="#A3BE8C",
        warning="#EBCB8B",
        error="#BF616A",
        foreground="#ECEFF4",
        muted="#8090AA",
        background="#242933",
        surface="#2E3440",
        panel="#3B4252",
        track="#434C5E",
    ),
    "gruvbox": Palette(
        key="gruvbox",
        name="Gruvbox Dark",
        primary="#FABD2F",
        secondary="#D3869B",
        accent="#8EC07C",
        success="#B8BB26",
        warning="#FE8019",
        error="#FB4934",
        foreground="#EBDBB2",
        muted="#A89984",
        background="#1D2021",
        surface="#282828",
        panel="#32302F",
        track="#504945",
    ),
    "dracula": Palette(
        key="dracula",
        name="Dracula",
        primary="#BD93F9",
        secondary="#FF79C6",
        accent="#8BE9FD",
        success="#50FA7B",
        warning="#F1FA8C",
        error="#FF5555",
        foreground="#F8F8F2",
        muted="#7C87B8",
        background="#191A21",
        surface="#282A36",
        panel="#21222C",
        track="#44475A",
    ),
    "rose-pine": Palette(
        key="rose-pine",
        name="Rose Pine",
        primary="#EBBCBA",
        secondary="#C4A7E7",
        accent="#9CCFD8",
        success="#9CCFD8",
        warning="#F6C177",
        error="#EB6F92",
        foreground="#E0DEF4",
        muted="#908CAA",
        background="#191724",
        surface="#1F1D2E",
        panel="#26233A",
        track="#403D52",
    ),
    "amber-crt": Palette(
        key="amber-crt",
        name="Amber CRT",
        primary="#FFB000",
        secondary="#FF8F3F",
        accent="#FFE08A",
        success="#9BE564",
        warning="#FFD166",
        error="#FF5D5D",
        foreground="#F2E6D0",
        muted="#A6987A",
        background="#0B0C0A",
        surface="#11130F",
        panel="#171A14",
        track="#2A2D23",
    ),
}

THEME_KEYS: tuple[str, ...] = tuple(THEMES)
DEFAULT_THEME = "cachyos"


def parse_palette(key: object, data: object) -> Palette | None:
    """Build a custom palette from untrusted data. Return None when it is invalid.

    A custom theme needs a valid key and at least one valid color. Missing
    colors are copied from the default theme.
    """
    if not isinstance(key, str) or not _THEME_KEY_RE.match(key):
        return None
    if key in THEMES or not isinstance(data, dict):
        return None
    base = THEMES[DEFAULT_THEME]
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        name = key.replace("-", " ").title()
    else:
        name = name.replace("\n", " ").strip()[:40] or key.replace("-", " ").title()

    colors: dict[str, str] = {}
    found = False
    for color in PALETTE_COLORS:
        if color not in data:
            colors[color] = getattr(base, color)
            continue
        value = data[color]
        if isinstance(value, str):
            value = value.strip()
        if not isinstance(value, str) or not _HEX_COLOR_RE.match(value):
            return None
        found = True
        colors[color] = value
    if not found:
        return None
    return Palette(key=key, name=name, **colors)


def parse_custom_themes(data: object) -> tuple[dict[str, Palette], list[str]]:
    """Parse a {key: {color...}} mapping. Return (valid palettes, skipped keys)."""
    palettes: dict[str, Palette] = {}
    skipped: list[str] = []
    if not isinstance(data, dict):
        return palettes, skipped
    for key, value in data.items():
        palette = parse_palette(key, value)
        if palette is None:
            skipped.append(str(key))
        else:
            palettes[palette.key] = palette
    return palettes, skipped


def palette_to_dict(palette: Palette) -> dict[str, str]:
    """Plain data for one palette, in the format used by custom themes."""
    result = {"name": palette.name}
    for color in PALETTE_COLORS:
        result[color] = getattr(palette, color)
    return result


def get_palette(key: str, custom: dict[str, Palette] | None = None) -> Palette:
    """Return a palette by key. Unknown keys fall back to the default."""
    if custom and key in custom:
        return custom[key]
    return THEMES.get(key, THEMES[DEFAULT_THEME])
