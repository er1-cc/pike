"""ASCII building blocks for the terminal-style widget mode."""

from __future__ import annotations

# 5x5 banner font. Every glyph has five rows and every row is five characters wide.
BIG_DIGITS: dict[str, tuple[str, str, str, str, str]] = {
    "0": (" ### ", "#   #", "#   #", "#   #", " ### "),
    "1": ("  #  ", " ##  ", "  #  ", "  #  ", " ### "),
    "2": (" ### ", "#   #", "   # ", "  #  ", "#####"),
    "3": ("#### ", "    #", " ### ", "    #", "#### "),
    "4": ("#   #", "#   #", "#####", "    #", "    #"),
    "5": ("#####", "#    ", "#### ", "    #", "#### "),
    "6": (" ### ", "#    ", "#### ", "#   #", " ### "),
    "7": ("#####", "    #", "   # ", "  #  ", "  #  "),
    "8": (" ### ", "#   #", " ### ", "#   #", " ### "),
    "9": (" ### ", "#   #", " ####", "    #", " ### "),
    ":": ("   ", " # ", "   ", " # ", "   "),
    " ": ("   ", "   ", "   ", "   ", "   "),
}

_BLANK_GLYPH = BIG_DIGITS[" "]


def big_time(text: str) -> list[str]:
    """Render a string such as '20:26' as five rows of ASCII banner text."""
    rows: list[str] = []
    for row_index in range(5):
        rows.append(" ".join(BIG_DIGITS.get(char, _BLANK_GLYPH)[row_index] for char in text))
    return rows
