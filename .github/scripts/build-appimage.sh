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
import struct
import sys
import zlib

w = h = 256
bg = (19, 38, 60)
teal = (77, 227, 193)
blue = (35, 168, 224)
bars = [
    (48, 134, 32, 70, blue),
    (94, 100, 32, 104, teal),
    (140, 118, 32, 86, blue),
    (186, 74, 32, 130, teal),
]
rows = []
for y in range(h):
    row = bytearray([0])
    for x in range(w):
        color = bg
        for bx, by, bw, bh, bar_color in bars:
            if bx <= x < bx + bw and by <= y < by + bh:
                color = bar_color
        row += bytes(color)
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
    + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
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
