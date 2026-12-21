#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [ -z "${PIKE_VERSION:-}" ]; then
    PIKE_VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/pike/__init__.py")"
fi
if [ -z "$PIKE_VERSION" ]; then
    echo "Could not read the pike version" >&2
    exit 1
fi

HOST_ARCH="${ARCH:-$(uname -m)}"
case "$HOST_ARCH" in
    x86_64|amd64)
        APPIMAGE_ARCH="x86_64"
        ;;
    aarch64|arm64)
        APPIMAGE_ARCH="aarch64"
        ;;
    *)
        echo "Unsupported architecture: $HOST_ARCH" >&2
        exit 1
        ;;
esac

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
APPDIR="$WORK/pike.AppDir"
mkdir -p "$APPDIR/usr" "$ROOT/dist"

echo "Building pike ${PIKE_VERSION} for ${APPIMAGE_ARCH}"

curl -fsSL "https://github.com/astral-sh/python-build-standalone/releases/download/20261211/cpython-3.14.11+20261211-${APPIMAGE_ARCH}-unknown-linux-gnu-install_only_stripped.tar.gz" -o "$WORK/python.tar.gz"
tar -xzf "$WORK/python.tar.gz" -C "$WORK"
mv "$WORK/python/"* "$APPDIR/usr/"

# Build from a copy with the release version, so the tag sets __version__.
mkdir -p "$WORK/src"
cp -a "$ROOT/pike" "$WORK/src/pike"
cp -a "$ROOT/pyproject.toml" "$ROOT/README.md" "$WORK/src/"
rm -rf "$WORK/src/pike/__pycache__"
cat > "$WORK/src/pike/__init__.py" <<EOF
"""pike - a modern CachyOS terminal dashboard."""

__version__ = "${PIKE_VERSION}"
EOF

"$APPDIR/usr/bin/python3" -m pip install --no-cache-dir --disable-pip-version-check "$WORK/src"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
export PYTHONHOME="$HERE/usr"
export PYTHONDONTWRITEBYTECODE=1
exec "$HERE/usr/bin/python3" -m pike "$@"
EOF
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/pike.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=pike
GenericName=Terminal Dashboard
Comment=A modern CachyOS terminal dashboard with normal and ASCII widgets
Exec=pike
Icon=pike
Terminal=true
Categories=System;Monitor;
Keywords=dashboard;system;monitor;terminal;cachyos;
StartupNotify=false
EOF

"$APPDIR/usr/bin/python3" - "$APPDIR/pike.png" <<'EOF'
import math
import struct
import sys
import zlib

SIZE = 256
SCALE = 4

BG = (15, 29, 46)
PANEL = (19, 38, 60)
TRACK = (30, 58, 87)
BORDER = (35, 168, 224)
PROMPT = (77, 227, 193)
CURSOR = (35, 168, 224)
BTN_RED = (248, 113, 113)
BTN_YELLOW = (251, 191, 36)
BTN_GREEN = (74, 222, 128)


def rounded_rect(x, y, left, top, right, bottom, radius):
    if x < left or x > right or y < top or y > bottom:
        return False
    cx = min(max(x, left + radius), right - radius)
    cy = min(max(y, top + radius), bottom - radius)
    dx = x - cx
    dy = y - cy
    return dx * dx + dy * dy <= radius * radius


def segment_dist(x, y, ax, ay, bx, by):
    vx, vy = bx - ax, by - ay
    wx, wy = x - ax, y - ay
    t = max(0.0, min(1.0, (wx * vx + wy * vy) / (vx * vx + vy * vy)))
    dx = x - (ax + t * vx)
    dy = y - (ay + t * vy)
    return math.hypot(dx, dy)


def sample(x, y):
    # Rounded terminal window with a blue border.
    if not rounded_rect(x, y, 14, 14, 242, 242, 46):
        return None
    if not rounded_rect(x, y, 22, 22, 234, 234, 38):
        return BORDER
    # Title bar with three window buttons.
    if y < 92:
        for cx, color in ((54, BTN_RED), (78, BTN_YELLOW), (102, BTN_GREEN)):
            if math.hypot(x - cx, y - 57) <= 8:
                return color
        return PANEL
    if y < 94:
        return TRACK
    # Prompt chevron: >
    if (
        segment_dist(x, y, 86, 124, 144, 168) <= 9.5
        or segment_dist(x, y, 144, 168, 86, 212) <= 9.5
    ):
        return PROMPT
    # Cursor block after the prompt.
    if rounded_rect(x, y, 166, 138, 208, 198, 10):
        return CURSOR
    return BG


rows = []
for oy in range(SIZE):
    row = bytearray([0])
    for ox in range(SIZE):
        r = g = b = alpha = 0
        for sy in range(SCALE):
            for sx in range(SCALE):
                x = ox + (sx + 0.5) / SCALE
                y = oy + (sy + 0.5) / SCALE
                color = sample(x, y)
                if color is not None:
                    a = 255
                    r += color[0] * a
                    g += color[1] * a
                    b += color[2] * a
                    alpha += a
        count = SCALE * SCALE
        a = alpha // count
        if a == 0:
            row += bytes((0, 0, 0, 0))
        else:
            row += bytes((r // alpha, g // alpha, b // alpha, a))
    rows.append(bytes(row))


def chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


png = (
    b"\x89PNG\r\n\x1a\n"
    + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0))
    + chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
    + chunk(b"IEND", b"")
)
with open(sys.argv[1], "wb") as handle:
    handle.write(png)
EOF

curl -fsSL "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${APPIMAGE_ARCH}.AppImage" -o "$WORK/appimagetool.AppImage"
chmod +x "$WORK/appimagetool.AppImage"
cd "$WORK"
ARCH="$APPIMAGE_ARCH" APPIMAGE_EXTRACT_AND_RUN=1 "$WORK/appimagetool.AppImage" "$APPDIR" "$ROOT/dist/pike-${PIKE_VERSION}-${APPIMAGE_ARCH}.AppImage"
