#!/usr/bin/env bash
# Install KeepDesktop into the current user's XDG directories.
#
#   ./install.sh                 # install launcher, menu entry, icons
#   ./install.sh --autostart     # ...and start automatically on login
#   ./install.sh --no-autostart  # ...and disable autostart
#   ./install.sh --uninstall     # remove launcher, menu entry, icons
#
set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "${PROJECT_DIR}"
APP_ID="keepdesktop"
BIN_DIR="${HOME}/.local/bin"
DATA_HOME="${XDG_DATA_HOME:-${HOME}/.local/share}"
CONFIG_HOME="${XDG_CONFIG_HOME:-${HOME}/.config}"
APPLICATIONS_DIR="${DATA_HOME}/applications"
ICON_ROOT="${DATA_HOME}/icons/hicolor"
PIXMAP_DIR="${DATA_HOME}/pixmaps"
AUTOSTART_FILE="${CONFIG_HOME}/autostart/${APP_ID}.desktop"
LAUNCHER="${BIN_DIR}/${APP_ID}"
DESKTOP_FILE="${APPLICATIONS_DIR}/${APP_ID}.desktop"

AUTOSTART="keep"
if [[ "${1:-}" == "--uninstall" ]]; then
    echo "Removing KeepDesktop launch integration..."
    rm -f "${LAUNCHER}" "${DESKTOP_FILE}"
    for s in 16 24 32 48 64 128 256 512; do
        rm -f "${ICON_ROOT}/${s}x${s}/apps/${APP_ID}.png"
    done
    rm -f "${PIXMAP_DIR}/${APP_ID}.png"
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "${APPLICATIONS_DIR}" || true
    command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -f -t "${ICON_ROOT}" || true
    echo "Done. User data in '${DATA_HOME}/${APP_ID}' and '${CONFIG_HOME}/${APP_ID}' was kept."
    exit 0
fi
for arg in "$@"; do
    case "$arg" in
        --autostart) AUTOSTART="on" ;;
        --no-autostart) AUTOSTART="off" ;;
        -h|--help)
            sed -n '2,10p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
    esac
done

echo "Installing KeepDesktop from: ${PROJECT_DIR}"

# 1. Make sure the virtualenv and dependencies exist.
if [[ ! -x "${PROJECT_DIR}/.venv/bin/python" ]]; then
    echo "Creating virtualenv and installing dependencies (this can take a while)..."
    python3 -m venv "${PROJECT_DIR}/.venv"
    "${PROJECT_DIR}/.venv/bin/python" -m pip install -U pip
    "${PROJECT_DIR}/.venv/bin/python" -m pip install -r "${PROJECT_DIR}/requirements.txt"
fi

# 2. Generate and install the application icon at several sizes.
mkdir -p "${ICON_ROOT}" "${PIXMAP_DIR}"
QT_QPA_PLATFORM=offscreen "${PROJECT_DIR}/.venv/bin/python" - "${ICON_ROOT}" "${PIXMAP_DIR}" <<'PY'
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

app = QApplication([])
from keepdesktop.app_icon import make_icon

icon_root, pixmap_dir = sys.argv[1], sys.argv[2]
for size in (16, 24, 32, 48, 64, 128, 256, 512):
    d = os.path.join(icon_root, f"{size}x{size}", "apps")
    os.makedirs(d, exist_ok=True)
    make_icon(size).pixmap(size, size).save(
        os.path.join(d, "keepdesktop.png"), "PNG"
    )
make_icon(256).pixmap(256, 256).save(
    os.path.join(pixmap_dir, "keepdesktop.png"), "PNG"
)
print("icons installed")
PY

# 3. Command-line launcher in ~/.local/bin.
mkdir -p "${BIN_DIR}"
cat > "${LAUNCHER}" <<EOF
#!/usr/bin/env bash
exec "${PROJECT_DIR}/run.sh" "\$@"
EOF
chmod +x "${LAUNCHER}"

# 4. Desktop entry (application menu).
mkdir -p "${APPLICATIONS_DIR}"
cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=KeepDesktop
GenericName=Google Keep Notes
Comment=Google Keep sticky notes on your Linux desktop
Exec="${LAUNCHER}"
Icon=keepdesktop
Terminal=false
Categories=Utility;
Keywords=notes;keep;google;sticky;desktop;
StartupNotify=true
StartupWMClass=keepdesktop
EOF

# 5. Refresh caches so the menu/icon appear without logging out.
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "${APPLICATIONS_DIR}" || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -f -t "${ICON_ROOT}" || true

# 6. Optional autostart.
case "${AUTOSTART}" in
    on)
        mkdir -p "$(dirname "${AUTOSTART_FILE}")"
        cat > "${AUTOSTART_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=KeepDesktop
Comment=Google Keep sticky notes on desktop
Exec="${LAUNCHER}"
Icon=keepdesktop
Terminal=false
X-GNOME-Autostart-enabled=true
Categories=Utility;
EOF
        echo "Autostart enabled: ${AUTOSTART_FILE}"
        ;;
    off) rm -f "${AUTOSTART_FILE}"; echo "Autostart disabled." ;;
esac

echo
echo "Installed:"
echo "  command : ${LAUNCHER}"
echo "  menu    : ${DESKTOP_FILE}"
echo "  icon    : ${ICON_ROOT}/256x256/apps/${APP_ID}.png"
echo
echo "Run it with:  ${APP_ID}"
