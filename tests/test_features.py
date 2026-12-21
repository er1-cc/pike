from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path

import pytest
from textual.widgets import Input, Static, Switch

from pike import cli
from pike.app import CommandScreen, PikeApp
from pike.config import Config
from pike.metrics import Snapshot
from pike.themes import THEME_KEYS

GIB = 1024**3


def make_snapshot() -> Snapshot:
    return Snapshot(
        timestamp=1000.0,
        cpu_percent=37.0,
        cpu_per_core=(10.0, 20.0, 30.0, 40.0) * 2,
        cpu_freq_mhz=3900.0,
        cpu_temp_c=52.0,
        load_avg=(0.42, 0.38, 0.31),
        mem_percent=34.0,
        mem_used=10 * GIB,
        mem_total=31 * GIB,
        swap_percent=12.0,
        swap_used=2 * GIB,
        swap_total=16 * GIB,
        disk_percent=48.0,
        disk_used=98 * GIB,
        disk_total=465 * GIB,
        disk_mount="/",
        net_up_bps=84 * 1024,
        net_down_bps=1500.0,
        uptime_seconds=3 * 86400 + 4 * 3600 + 12 * 60,
        process_count=412,
        hostname="cachybox",
        user="eric",
        os_name="CachyOS Linux",
        kernel="7.3.9-1-cachyos",
        cpu_model="AMD Ryzen 7 7800X3D 8-Core Processor",
        desktop="KDE",
        session_type="wayland",
        gpu_name="NVIDIA GeForce RTX 4070",
        gpu_percent=37.0,
        gpu_temp_c=52.0,
        gpu_mem_used=2 * GIB,
        gpu_mem_total=12 * GIB,
        temps=(("CPU", 52.0), ("GPU", 83.0)),
    )


def write_config(tmp_path: Path, data: dict[str, object]) -> Path:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_cli_json_snapshot(monkeypatch, tmp_path: Path, capsys) -> None:
    import pike.metrics as metrics

    class FakeCollector:
        def __init__(self) -> None:
            self.sampled = False

        def sample(self) -> Snapshot:
            self.sampled = True
            return make_snapshot()

    monkeypatch.setattr(metrics, "MetricsCollector", FakeCollector)
    monkeypatch.setattr(cli.time, "sleep", lambda _seconds: None)
    path = write_config(tmp_path, {"theme": "cachyos", "alert_warning": 50})

    assert cli.main(["--json", "--config", str(path)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["version"] == "0.1.4"
    assert data["cpu_percent"] == 37.0
    assert data["gpu_name"] == "NVIDIA GeForce RTX 4070"
    assert data["gpu_mem_used"] == 2 * GIB
    assert data["temps"] == [
        {"label": "CPU", "temp_c": 52.0},
        {"label": "GPU", "temp_c": 83.0},
    ]
    assert data["timestamp_iso"].startswith("1970-01-01T00:16:40")
    # a snapshot must not rewrite the user's config
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "theme": "cachyos",
        "alert_warning": 50,
    }


def test_cli_once_text_snapshot_and_custom_theme(monkeypatch, tmp_path: Path, capsys) -> None:
    import pike.metrics as metrics

    class FakeCollector:
        def __init__(self) -> None:
            pass

        def sample(self) -> Snapshot:
            return make_snapshot()

    monkeypatch.setattr(metrics, "MetricsCollector", FakeCollector)
    monkeypatch.setattr(cli.time, "sleep", lambda _seconds: None)
    path = write_config(
        tmp_path,
        {
            "theme": "ocean",
            "custom_themes": {"ocean": {"primary": "#112233"}},
            "show_temps": True,
        },
    )

    assert cli.main(["--once", "--config", str(path)]) == 0
    out = capsys.readouterr().out
    assert "CPU" in out and "52°C" in out and "83°C" in out
    assert "NVIDIA GeForce RTX 4070" in out and "2.0 / 12.0 GB" in out
    assert "CachyOS Linux" in out and "37%" in out

    # --theme accepts custom themes from config
    assert cli.main(["--once", "--theme", "ocean", "--config", str(path)]) == 0
    assert "CPU" in capsys.readouterr().out

    # unknown themes fail clearly instead of opening the app
    assert cli.main(["--once", "--theme", "nope", "--config", str(path)]) == 2
    captured = capsys.readouterr()
    assert "unknown theme: nope" in captured.err
    assert "ocean" in captured.err

    # mutually exclusive output modes
    with pytest.raises(SystemExit) as exc:
        cli.main(["--once", "--json", "--config", str(path)])
    assert exc.value.code == 2


def test_cli_restarts_after_update(monkeypatch, tmp_path: Path) -> None:
    import pike.app as app_module

    restarted: list[tuple[str, list[str]]] = []

    class FakeApp:
        def __init__(self, config, config_path, *, save, warning) -> None:
            self.restart_path = tmp_path / "pike-new.AppImage"

        def run(self) -> None:
            pass

    def fake_execv(target: str, argv: list[str]) -> None:
        restarted.append((target, argv))
        raise SystemExit(0)

    path = write_config(tmp_path, {})
    monkeypatch.setattr(app_module, "PikeApp", FakeApp)
    monkeypatch.setattr(cli.os, "execv", fake_execv)
    monkeypatch.setattr(cli.sys, "argv", ["pike", "--config", str(path)])
    try:
        cli.main(["--config", str(path)])
    except SystemExit as exc:
        assert exc.code == 0
    assert restarted == [
        (
            str(tmp_path / "pike-new.AppImage"),
            [str(tmp_path / "pike-new.AppImage"), "--config", str(path)],
        )
    ]

    def fail_execv(target: str, argv: list[str]) -> None:
        raise OSError("permission denied")

    monkeypatch.setattr(cli.os, "execv", fail_execv)
    assert cli.main(["--config", str(path)]) == 1


def test_app_custom_theme_and_hardware_widgets(tmp_path: Path) -> None:
    class RichCollector:
        def __init__(self) -> None:
            self.history: dict[str, list[float]] = {
                "cpu": [0.0] * 20 + [10, 20, 30, 40, 50],
                "mem": [0.0] * 20 + [30, 31, 32, 33, 34],
                "net_down": [0.0] * 20 + [1000, 4000, 9000, 3000, 6000],
                "net_up": [0.0] * 20 + [500, 800, 300, 900, 400],
            }
            self.info = {"user": "ada"}

        def sample(self) -> Snapshot:
            return make_snapshot()

    frozen = datetime(2026, 12, 20, 21, 7, 5)
    cfg = Config(
        refresh_seconds=5.0,
        theme="ocean",
        custom_themes={"ocean": {"name": "Ocean", "primary": "#112233"}},
    )
    app = PikeApp(
        cfg,
        tmp_path / "pike" / "config.json",
        save=True,
        collector=RichCollector(),  # type: ignore[arg-type]
        now=lambda: frozen,
        update_checker=lambda: None,
    )

    async def scenario() -> None:
        async with app.run_test(headless=True, size=(120, 40), notifications=False) as pilot:
            await pilot.pause()
            await pilot.pause()
            assert app.palette.key == "ocean"
            assert app.palette.name == "Ocean"
            assert app.palette.primary == "#112233"
            assert app.theme == "pike-ocean"
            assert "pike-ocean" in app.available_themes
            assert app.query_one("#theme-select").value == "ocean"

            temps = app.query_one("#temps-card", Static)
            gpu = app.query_one("#gpu-card", Static)
            assert temps.region.width > 0 and gpu.region.width > 0
            assert temps.region.y == gpu.region.y
            assert temps.region.x < gpu.region.x
            temps_text = temps.content.plain
            gpu_text = gpu.content.plain
            assert "CPU" in temps_text and "52°C" in temps_text and "83°C" in temps_text
            assert "NVIDIA GeForce RTX 4070" in gpu_text
            assert "37%" in gpu_text and "52°C" in gpu_text
            assert app.query_one("#temps-card").border_title == "Temps"
            assert app.query_one("#gpu-card").border_title == "GPU"

            # a theme cycle includes the custom theme after the built-ins
            seen = [app.config.theme]
            for _ in range(len(THEME_KEYS) + 1):
                await pilot.press("t")
                await pilot.pause()
                seen.append(app.config.theme)
            assert "ocean" in seen
            assert seen[-1] == "ocean"
            assert app.palette.key == "ocean"

            # widgets can be hidden with the switches
            app.query_one("#sw-temps", Switch).value = False
            await pilot.pause()
            await pilot.pause()
            assert "hide-temps" in app.screen.classes
            assert temps.region.width == 0
            app.query_one("#sw-gpu", Switch).value = False
            await pilot.pause()
            await pilot.pause()
            assert "no-hardware" in app.screen.classes
            assert gpu.region.width == 0

    asyncio.run(scenario())


def test_command_bar_runs_shell_command(tmp_path: Path) -> None:
    class QuietCollector:
        def __init__(self) -> None:
            self.history: dict[str, list[float]] = {
                "cpu": [0.0] * 25,
                "mem": [0.0] * 25,
                "net_down": [0.0] * 25,
                "net_up": [0.0] * 25,
            }
            self.info = {"user": "ada"}

        def sample(self) -> Snapshot:
            return make_snapshot()

    frozen = datetime(2026, 12, 20, 21, 7, 5)
    app = PikeApp(
        Config(refresh_seconds=5.0),
        tmp_path / "pike" / "config.json",
        save=False,
        collector=QuietCollector(),  # type: ignore[arg-type]
        now=lambda: frozen,
        update_checker=lambda: None,
    )

    async def scenario() -> None:
        async with app.run_test(headless=True, size=(120, 36), notifications=False) as pilot:
            await pilot.pause()
            await pilot.press("colon")
            await pilot.pause()
            command_input = app.query_one("#command-input", Input)
            assert command_input.has_focus
            assert app.query_one("#command-bar").region.height == 1

            command_input.value = "printf 'hello pike'"
            await pilot.pause()
            await pilot.press("enter")
            for _ in range(100):
                await pilot.pause()
                if isinstance(app.screen, CommandScreen):
                    break
                await asyncio.sleep(0.02)

            assert isinstance(app.screen, CommandScreen)
            output = app.screen.query_one("#command-output", Static).content.plain
            assert "hello pike" in output
            assert command_input.value == ""
            assert not command_input.has_focus

            # Escape closes the output window and returns to the dashboard.
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, CommandScreen)
            assert app.query_one("#resources-card", Static).region.width > 0

    asyncio.run(scenario())
