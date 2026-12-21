from __future__ import annotations

import json
from pathlib import Path

from pike.config import (
    REFRESH_CHOICES,
    TEXT_LIMIT,
    Config,
    default_config_path,
    load_config,
)
from pike.themes import DEFAULT_THEME, THEME_KEYS


def test_defaults() -> None:
    cfg = Config()
    assert cfg.theme == DEFAULT_THEME
    assert cfg.widget_style == "normal"
    assert cfg.time_format == "24h"
    assert cfg.show_seconds is True
    assert cfg.show_date is True
    assert cfg.show_clock and cfg.show_resources and cfg.show_system
    assert cfg.show_disk is True and cfg.show_network is True
    assert cfg.compact is False
    assert cfg.refresh_seconds == 1.0
    assert cfg.greeting == "" and cfg.display_name == ""


def test_from_dict_accepts_valid_values() -> None:
    cfg = Config.from_dict(
        {
            "theme": THEME_KEYS[-1],
            "widget_style": "ascii",
            "time_format": "12h",
            "show_seconds": False,
            "show_date": False,
            "show_clock": False,
            "show_resources": False,
            "show_disk": False,
            "show_network": False,
            "show_system": False,
            "compact": True,
            "refresh_seconds": 5,
            "greeting": "  Hello\nthere  ",
            "display_name": "x" * (TEXT_LIMIT + 10),
        }
    )
    assert cfg.theme == THEME_KEYS[-1]
    assert cfg.widget_style == "ascii"
    assert cfg.time_format == "12h"
    assert not (cfg.show_seconds or cfg.show_date or cfg.show_clock)
    assert not (cfg.show_resources or cfg.show_system)
    assert not (cfg.show_disk or cfg.show_network)
    assert cfg.compact is True
    assert cfg.refresh_seconds == 5.0
    assert cfg.greeting == "Hello there"
    assert cfg.display_name == "x" * TEXT_LIMIT


def test_from_dict_rejects_bad_values() -> None:
    base = Config()
    for bad in (
        None,
        42,
        "text",
        [1, 2, 3],
        {
            "theme": "no-such-theme",
            "widget_style": "fancy",
            "time_format": "13h",
            "show_seconds": "yes",
            "show_date": 0,
            "show_disk": "no",
            "show_network": 0,
            "compact": 1,
            "refresh_seconds": 3.0,
            "greeting": 7,
            "display_name": ["a"],
        },
        {"refresh_seconds": True},
        {"refresh_seconds": "1.0"},
    ):
        assert Config.from_dict(bad) == base
    assert set(REFRESH_CHOICES) == {0.5, 1.0, 2.0, 5.0}


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "config.json"
    cfg = Config(
        theme=THEME_KEYS[2],
        widget_style="ascii",
        time_format="12h",
        show_seconds=False,
        compact=True,
        refresh_seconds=2.0,
        greeting="Hi",
        display_name="Ada",
    )
    cfg.save(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["widget_style"] == "ascii"
    assert data["refresh_seconds"] == 2.0

    loaded, warning = load_config(path)
    assert warning is None
    assert loaded == cfg
    # no leftover temp files after the atomic replace
    assert [p.name for p in path.parent.iterdir()] == ["config.json"]


def test_load_missing_and_corrupt_files(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    cfg, warning = load_config(missing)
    assert cfg == Config() and warning is None

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not json", encoding="utf-8")
    cfg, warning = load_config(corrupt)
    assert cfg == Config()
    assert warning is not None and "Using defaults" in warning

    wrong_type = tmp_path / "list.json"
    wrong_type.write_text("[1, 2]", encoding="utf-8")
    cfg, warning = load_config(wrong_type)
    assert cfg == Config()
    assert warning is not None and "expected a JSON object" in warning

    mixed = tmp_path / "mixed.json"
    mixed.write_text(json.dumps({"theme": "nope", "compact": True}), encoding="utf-8")
    cfg, warning = load_config(mixed)
    assert warning is None
    assert cfg.theme == DEFAULT_THEME and cfg.compact is True


def test_default_config_path(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("PIKE_CONFIG", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert default_config_path() == tmp_path / "pike" / "config.json"

    override = tmp_path / "custom.json"
    monkeypatch.setenv("PIKE_CONFIG", str(override))
    assert default_config_path() == override
