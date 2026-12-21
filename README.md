# pike

A modern terminal dashboard for CachyOS, built with [Textual](https://textual.textualize.io/).

pike shows live system widgets — a clock, system resources, disk usage, network activity,
temperatures, GPU usage and system info — and lets you restyle everything while it runs. Every widget comes in two
styles: **normal** cards with bars and sparklines, or **terminal-style ASCII** art.

Source: <https://github.com/er1-cc/pike>

## Install

### AppImage (x86_64 and aarch64 Linux)

Download `pike-0.1.4-x86_64.AppImage` (or `pike-0.1.4-aarch64.AppImage` for ARM64) from
the [latest release](https://github.com/er1-cc/pike/releases/latest), then:

```bash
chmod +x pike-0.1.4-x86_64.AppImage
./pike-0.1.4-x86_64.AppImage
```

Each release also has a `SHA256SUMS` file to check the downloads.

The AppImage bundles Python and all dependencies. It needs `fusermount` (or run it with
`--appimage-extract-and-run`).

### From source

Requires Python 3.10 or newer.

```bash
cd pike
python -m venv .venv
.venv/bin/pip install -e .
```

For the test suite:

```bash
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest -q
```

## Run

```bash
.venv/bin/pike
```

or, without installing the script:

```bash
.venv/bin/python -m pike
```

### Command line options

| Option | Effect |
| --- | --- |
| `--style {normal,ascii}` | Start in this widget style |
| `--theme THEME` | Start with this theme (built-in or custom) |
| `--config PATH` | Use another config file |
| `--no-save` | Do not write changes back to the config file |
| `--once` | Print one text snapshot and exit (no UI) |
| `--json` | Print one JSON snapshot and exit (no UI) |
| `--check-update` | Check GitHub for a newer release and exit |
| `--update` | Install the latest release (AppImage only) and exit |
| `--version` | Print the version |

`--style` and `--theme` are saved to the config file unless you also pass `--no-save`.
`--once` and `--json` never change the config file. `--json` prints the same snapshot
fields in snake_case (`cpu_percent`, `disk_percent`, `temps`, `gpu_name`, `gpu_percent`,
`gpu_temp_c`, ...) plus `timestamp_iso` and `version`.

## Keys

| Key | Action |
| --- | --- |
| `c` | Open or close the customizer |
| `s` | Switch between normal and ASCII widgets |
| `t` | Cycle to the next theme |
| `r` | Refresh the metrics now |
| `:` | Focus the command bar and type a shell command |
| `p` | Pause or resume live metrics |
| `m` | Toggle compact layout |
| `b` | Toggle transparent background |
| `u` | Check for updates and install the new AppImage |
| `k` | Skip this update version (press `u` to install it anyway) |
| `?` or `h` | Show the shortcut list (any key closes it) |
| `Esc` | Close the customizer or the shortcut list |
| `q` | Quit |

The customizer has clickable controls too: style buttons, theme, time format, refresh
interval, switches for each widget (including disk usage, network activity, temperatures
and GPU), compact mode, transparent background, and text inputs for a greeting and a
display name. Changes preview live and are saved at once.

## Command bar

The command bar sits at the bottom of the dashboard. Press `:`, type a shell command
(for example `fastfetch` or `ls -la`), and press Enter. pike runs the command in your
home folder with `/bin/sh`, shows the output in a scrollable window, and returns to the
dashboard when you press `Esc` or `q`. For the output window, use the arrow keys or
Page Up and Page Down to scroll. A command stops after 60 seconds. Press `Esc` in the
command bar to leave it without running anything.

## Transparent background

Press `b` (or use the customizer switch, or set `"transparent_background": true` in the
config file) to let the terminal background show through pike. pike then paints no
background of its own and uses the terminal's default background. The actual transparency
is drawn by your terminal emulator: set the terminal background opacity below 100% in its
settings. Text and borders keep their theme colors.

## Updates

pike checks the latest GitHub release when it starts. If a newer version exists, it shows a
notice: press `u` to download it and replace the running AppImage. pike then restarts
itself into the new AppImage. Press `k` to skip that version; pike does not show it again
at start, but `u` still installs it. If you run pike from source or a virtual environment,
`u` shows the pip command instead.

You can also check or update from the command line:

```bash
./pike-0.1.4-x86_64.AppImage --check-update
./pike-0.1.4-x86_64.AppImage --update
```

The download shows its progress. The updater picks the AppImage for your machine type,
checks the file size and the SHA-256 checksum, and keeps the old file as
`<name>.AppImage.bak`. If the folder of the running AppImage is not writable, pike saves
the new file to `$XDG_BIN_HOME` or `~/.local/bin` and tells you the path; the old file is
not changed.

In the customizer, `Check for updates at start` (config key `check_updates`, default
`true`) turns the startup check on or off. `Install updates automatically (AppImage)`
(config key `auto_update`, default `false`) installs a new release in the background as
soon as it is found, then pike restarts into it. The updater downloads only from
the release assets of `https://github.com/er1-cc/pike`.

## QoL keys

- `?` opens a shortcut cheat sheet overlay.
- `p` pauses the live metrics and shows `paused` in the status line; `r` still refreshes on
  demand and `p` resumes.
- `m` toggles compact layout without opening the customizer.
- `b` toggles the transparent background without opening the customizer.
- `u` checks for updates, then installs the new AppImage when one is found.
- `k` skips the current update version; `u` still installs it.

## Widgets

- **Clock** — big digital clock (normal) or a 5-row `#` banner clock (ASCII), plus date and greeting.
- **Resources** — CPU load and frequency, memory, swap, disk, network rates and sparklines.
- **Disk usage** — usage bar for `/`, with used and free space and a percent value.
- **Network activity** — download and upload rates with sparklines for both.
- **Temperatures** — up to six sensors (CPU, ACPI, NVMe, GPU, WiFi and others) from
  `psutil`; shows `No temperature sensors found` when none are available.
- **GPU** — usage, memory and temperature. pike uses `nvidia-smi` for NVIDIA cards and
  `/sys/class/drm` for AMD/Intel GPUs; shows `No GPU found` when none are available.
- **System** — OS, kernel, CPU model, host, uptime, load average, session and process count.

Uncheck widgets in the customizer to hide them. Disk usage and network activity sit side by
side on a wide terminal, temperatures and GPU sit side by side in their own row, and both
rows stack on a narrow one. With a narrow terminal, cards stack and the customizer takes
the full screen; on a wide terminal it docks to the right.

Temperature colors are fixed: yellow at 80 °C or more, red at 90 °C or more. Usage bars
(CPU, memory, swap, disk, GPU) turn yellow at `alert_warning` (default 70) and red at
`alert_critical` (default 90).

## Themes

`cachyos` (default), `catppuccin`, `tokyo-night`, `nord`, `gruvbox`, `dracula`,
`rose-pine`, `amber-crt`.

### Custom themes

Add your own themes in `config.json` under `custom_themes`, or in a `themes.json` file
next to the config file. Inline config entries win when a key exists in both files. A
theme key must match `[a-z0-9-]`, 1 to 32 characters, and must not be a built-in theme
name. Give at least one valid `#RRGGBB` color; colors you leave out come from the default
theme. `name` is optional. Invalid themes are skipped.

```json
{
  "theme": "ocean",
  "custom_themes": {
    "ocean": {
      "name": "Ocean",
      "primary": "#1E90FF",
      "accent": "#00CED1",
      "background": "#071A2B"
    }
  }
}
```

Theme colors: `primary`, `secondary`, `accent`, `success`, `warning`, `error`,
`foreground`, `muted`, `background`, `surface`, `panel`, `track`. Custom themes appear
in the customizer theme list and in `t` cycling, and `--theme` accepts them.

## Configuration

Settings are stored in `$XDG_CONFIG_HOME/pike/config.json`, or
`~/.config/pike/config.json` when `XDG_CONFIG_HOME` is not set. Set `PIKE_CONFIG` or pass
`--config` to use another file. Invalid values fall back to defaults; a corrupt file
shows a warning and starts with defaults.

The widget switches are stored as `show_clock`, `show_resources`, `show_disk`,
`show_network`, `show_temps`, `show_gpu` and `show_system`. All are `true` by default.
`transparent_background` (default `false`) is the transparent background option.
`check_updates` (default `true`) enables the update check at start; `auto_update` (default
`false`) installs updates automatically; `skip_version` (default `""`) is the version
skipped with `k`. `alert_warning` (default `70`) and `alert_critical` (default `90`) set
the usage bar alert limits as percent values from 1 to 99; warning must be below critical.
`custom_themes` holds custom theme entries (see above).

## Releases

The version lives only in `pike/__init__.py`. Push a tag like `v0.1.4` to build and
publish a new release: GitHub Actions runs the tests, builds the x86_64 and aarch64
AppImages, makes `SHA256SUMS`, and attaches them to the release with generated notes.
Every push and pull request runs the tests.
