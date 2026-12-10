#!/bin/sh
# Sets up HASS Quickpanel from this folder: checks the system packages,
# creates the Python environment, builds the layer-shell bridge and adds
# the application menu entry. Run it from anywhere: ./install.sh
#
# Start with the system is a setting inside the app (Settings → Behaviour).

set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"

fail() {
    echo "error: $1" >&2
    exit 1
}

echo "Checking requirements..."

for command in python3 g++ pkg-config; do
    command -v "$command" >/dev/null 2>&1 || fail "$command is not installed"
done

python3 -c "import PySide6.QtWebEngineWidgets, shiboken6" 2>/dev/null \
    || fail "PySide6 with WebEngine is not installed. On Arch/CachyOS: sudo pacman -S pyside6 shiboken6 qt6-webengine"

pkg-config --exists Qt6Gui || fail "Qt 6 development files are missing (qt6-base)"

[ -f /usr/include/LayerShellQt/window.h ] \
    || fail "LayerShellQt headers are missing. On Arch/CachyOS: sudo pacman -S layer-shell-qt"

echo "Creating the Python environment (uses the system PySide6)..."
python3 -m venv --system-site-packages "$ROOT/.venv"

echo "Building the layer-shell bridge..."
g++ -std=c++17 -shared -fPIC "$ROOT/src/backends/linux/layershell_bridge.cpp" \
    $(pkg-config --cflags --libs Qt6Gui) -I/usr/include \
    -lLayerShellQtInterface -o "$ROOT/libhass_layershell.so"

chmod +x "$ROOT/hass-quickpanel"

echo "Adding the application menu entry..."
DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$DESKTOP_DIR"
# The entry the old name wrote is replaced by this one.
rm -f "$DESKTOP_DIR/hass_companion.desktop"

cat > "$DESKTOP_DIR/hass_quickpanel.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=HASS Quickpanel
Comment=Home Assistant companion panel and shortcuts
Exec=$ROOT/hass-quickpanel
Icon=$ROOT/assets/hass-quickpanel.svg
Terminal=false
StartupNotify=false
Categories=Network;Utility;
DESKTOP

if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
fi

echo
echo "Done. Start \"HASS Quickpanel\" from the application menu, or run:"
echo "  $ROOT/hass-quickpanel"
