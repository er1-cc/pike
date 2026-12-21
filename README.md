# pike

A modern terminal dashboard for CachyOS, built with [Textual](https://textual.textualize.io/).

pike shows live system widgets — a clock, system resources, disk usage, network activity
and system info — and lets you restyle everything while it runs. Every widget comes in two
styles: **normal** cards with bars and sparklines, or **terminal-style ASCII** art.

Source: <https://github.com/er1-cc/pike>

## Install

### AppImage (x86_64 Linux)

Download `pike-0.1.0-x86_64.AppImage` from the
[latest release](https://github.com/er1-cc/pike/releases/latest), then:

```bash
chmod +x pike-0.1.0-x86_64.AppImage
./pike-0.1.0-x86_64.AppImage
```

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
| `--theme THEME` | Start with this theme |
| `--config PATH` | Use another config file |
| `--no-save` | Do not write changes back to the config file |
| `--check-update` | Check GitHub for a newer release and exit |
| `--update` | Install the latest release (AppImage only) and exit |
| `--version` | Print the version |

`--style` and `--theme` are saved to the config file unless you also pass `--no-save`.

## Keys

| Key | Action |
| --- | --- |
| `c` | Open or close the customizer |
| `s` | Switch between normal and ASCII widgets |
| `t` | Cycle to the next theme |
| `r` | Refresh the metrics now |
| `p` | Pause or resume live metrics |
| `m` | Toggle compact layout |
| `b` | Toggle transparent background |
| `u` | Check for updates and install the new AppImage |
| `?` or `h` | Show the shortcut list (any key closes it) |
| `Esc` | Close the customizer or the shortcut list |
| `q` | Quit |

The customizer has clickable controls too: style buttons, theme, time format, refresh
interval, switches for each widget (including the optional disk usage and network activity
widgets), compact mode, transparent background, and text inputs for a greeting and a
display name. Changes preview live and are saved at once.

## Transparent background

Press `b` (or use the customizer switch, or set `"transparent_background": true` in the
config file) to let the terminal background show through pike. pike then paints no
background of its own and uses the terminal's default background. The actual transparency
is drawn by your terminal emulator: set the terminal background opacity below 100% in its
settings. Text and borders keep their theme colors.

## Updates

pike checks the latest GitHub release when it starts. If a newer version exists, it shows a
notice: press `u` to download it and replace the running AppImage. Restart pike to use the
new version. If you run pike from source or a virtual environment, `u` shows the pip
command instead.

You can also check or update from the command line:

```bash
./pike-0.1.0-x86_64.AppImage --check-update
./pike-0.1.0-x86_64.AppImage --update
```

In the customizer, `Check for updates at start` (config key `check_updates`, default
`true`) turns the startup check on or off. `Install updates automatically (AppImage)`
(config key `auto_update`, default `false`) installs a new release in the background as
soon as it is found; you then only need to restart pike. The updater downloads only from
the release assets of `https://github.com/er1-cc/pike`.

## QoL keys

- `?` opens a shortcut cheat sheet overlay.
- `p` pauses the live metrics and shows `paused` in the status line; `r` still refreshes on
  demand and `p` resumes.
- `m` toggles compact layout without opening the customizer.
- `b` toggles the transparent background without opening the customizer.
- `u` checks for updates, then installs the new AppImage when one is found.

## Widgets

- **Clock** — big digital clock (normal) or a 5-row `#` banner clock (ASCII), plus date and greeting.
- **Resources** — CPU load and frequency, memory, swap, disk, network rates and sparklines.
- **Disk usage** — usage bar for `/`, with used and free space and a percent value.
- **Network activity** — download and upload rates with sparklines for both.
- **System** — OS, kernel, CPU model, host, uptime, load average, session and process count.

Uncheck widgets in the customizer to hide them. Disk usage and network activity sit side by
side on a wide terminal and stack on a narrow one. With a narrow terminal, cards stack and
the customizer takes the full screen; on a wide terminal it docks to the right.

## Themes

`cachyos` (default), `catppuccin`, `tokyo-night`, `nord`, `gruvbox`, `dracula`,
`rose-pine`, `amber-crt`.

## Configuration

Settings are stored in `$XDG_CONFIG_HOME/pike/config.json`, or
`~/.config/pike/config.json` when `XDG_CONFIG_HOME` is not set. Set `PIKE_CONFIG` or pass
`--config` to use another file. Invalid values fall back to defaults; a corrupt file
shows a warning and starts with defaults.

The widget switches are stored as `show_clock`, `show_resources`, `show_disk`,
`show_network` and `show_system`. All are `true` by default. `transparent_background`
(default `false`) is the transparent background option. `check_updates` (default `true`)
enables the update check at start; `auto_update` (default `false`) installs updates
automatically.
