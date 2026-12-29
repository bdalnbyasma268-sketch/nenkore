#!/usr/bin/env bash
# Build native Debian/Ubuntu/Mint/Zorin .deb package for NenKore
# Double-click in Ubuntu Software / GDebi -> Install -> Desktop & App Menu Icon ready!
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="${1:-2.7.0}"
OUT_DIR="${2:-${REPO_ROOT}/dist_release}"
PKG_NAME="nenkore"
ARCH="all"
OUT_DEB="${OUT_DIR}/${PKG_NAME}_${VERSION}_amd64.deb"

mkdir -p "${OUT_DIR}"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

PKG_ROOT="${TMP_DIR}/${PKG_NAME}_${VERSION}"
mkdir -p \
  "${PKG_ROOT}/DEBIAN" \
  "${PKG_ROOT}/opt/nenkore/src" \
  "${PKG_ROOT}/usr/bin" \
  "${PKG_ROOT}/usr/share/applications" \
  "${PKG_ROOT}/usr/share/icons/hicolor/scalable/apps"

# Copy clean source tree
cp -r "${REPO_ROOT}/src/tonytak_cc" "${PKG_ROOT}/opt/nenkore/src/"
find "${PKG_ROOT}/opt/nenkore" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find "${PKG_ROOT}/opt/nenkore" -type f -name "*.pyc" -delete 2>/dev/null || true

# Copy icon
ICON_SRC="${REPO_ROOT}/src/tonytak_cc/resources/icon.svg"
if [ -f "${ICON_SRC}" ]; then
  cp "${ICON_SRC}" "${PKG_ROOT}/usr/share/icons/hicolor/scalable/apps/nenkore.svg"
fi

# Launcher script (prefers system python3 + apt deps, falls back seamlessly to user venv if needed)
cat > "${PKG_ROOT}/usr/bin/nenkore" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
export PYTHONPATH="/opt/nenkore/src${PYTHONPATH:+:${PYTHONPATH}}"
if python3 -c "import aiohttp, websockets" >/dev/null 2>&1; then
  exec python3 -m tonytak_cc "$@"
fi
VENV="${XDG_DATA_HOME:-$HOME/.local/share}/nenkore/venv"
if [ ! -x "${VENV}/bin/python" ]; then
  mkdir -p "$(dirname "${VENV}")"
  python3 -m venv "${VENV}"
  "${VENV}/bin/pip" install --quiet --disable-pip-version-check "aiohttp>=3.9" "websockets>=10" "qrcode>=7.4"
fi
exec "${VENV}/bin/python" -m tonytak_cc "$@"
EOF
chmod 0755 "${PKG_ROOT}/usr/bin/nenkore"

# Desktop entry (desktop-file-validate clean)
cat > "${PKG_ROOT}/usr/share/applications/nenkore.desktop" <<'EOF'
[Desktop Entry]
Version=1.0
Type=Application
Name=NenKore
GenericName=Multi-Agent AI Command Studio
Comment=Multi-Agent AI Command Studio by Yusef Altony
Exec=/usr/bin/nenkore
Icon=nenkore
Terminal=false
Categories=Development;
StartupWMClass=NenKore
EOF
chmod 0644 "${PKG_ROOT}/usr/share/applications/nenkore.desktop"

# DEBIAN/control
cat > "${PKG_ROOT}/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: devel
Priority: optional
Architecture: amd64
Maintainer: Yusef Altony <yusef@nenkore.local>
Depends: python3 (>= 3.10), python3-aiohttp, python3-websockets
Recommends: python3-qrcode, google-chrome-stable | chromium | chromium-browser, git, ffmpeg
Description: NenKore — Multi-Agent AI Command Studio
 Local-first multi-agent AI desktop workspace by Yusef Altony featuring
 Chrome account discovery, real multi-account quota tracking, team orchestration,
 Smart Dependency Doctor with consent-gated upgrades, and LAN mobile control.
EOF

# DEBIAN/postinst — puts trusted Desktop icon on user Desktops automatically
cat > "${PKG_ROOT}/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
  for home in /home/*; do
    [ -d "$home" ] || continue
    user="$(stat -c %U "$home" 2>/dev/null || true)"
    [ -n "$user" ] && id "$user" >/dev/null 2>&1 || continue
    desk="$home/Desktop"
    if [ -f "$home/.config/user-dirs.dirs" ]; then
      d="$(sed -n 's/^XDG_DESKTOP_DIR="\(.*\)"/\1/p' "$home/.config/user-dirs.dirs" | sed "s|\$HOME|$home|")"
      [ -n "$d" ] && desk="$d"
    fi
    [ -d "$desk" ] || continue
    cp /usr/share/applications/nenkore.desktop "$desk/NenKore.desktop"
    chown "$user": "$desk/NenKore.desktop" 2>/dev/null || true
    chmod 0755 "$desk/NenKore.desktop"
    uid="$(id -u "$user")"
    if [ -S "/run/user/$uid/bus" ] && command -v gio >/dev/null 2>&1 && command -v runuser >/dev/null 2>&1; then
      runuser -u "$user" -- env DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" \
        gio set "$desk/NenKore.desktop" metadata::trusted true 2>/dev/null || true
    fi
  done
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
  command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 0755 "${PKG_ROOT}/DEBIAN/postinst"

# DEBIAN/prerm
cat > "${PKG_ROOT}/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
  for home in /home/*; do
    rm -f "$home/Desktop/NenKore.desktop" 2>/dev/null || true
  done
fi
exit 0
EOF
chmod 0755 "${PKG_ROOT}/DEBIAN/prerm"

if command -v desktop-file-validate >/dev/null 2>&1; then
  desktop-file-validate "${PKG_ROOT}/usr/share/applications/nenkore.desktop"
fi

dpkg-deb --root-owner-group -Zxz --build "${PKG_ROOT}" "${OUT_DEB}"
echo "[linux-deb] Built ${OUT_DEB} ($(du -h "${OUT_DEB}" | cut -f1))"
