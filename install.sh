#!/usr/bin/env bash
# NenKore Open-Core Linux Installer (Ubuntu / Debian / Mint / Fedora / Arch)
# Downloads latest verified Linux archive from GitHub Releases, installs into ~/.local/share/nenkore,
# sets up Python virtualenv, links ~/.local/bin/nenkore, and creates a Desktop launcher icon.
set -euo pipefail

REPO="${NENKORE_REPO:-bdalnbyasma268-sketch/nenkore}"
VERSION="${NENKORE_VERSION:-2.6.0}"
BASE_URL="${NENKORE_BASE_URL:-https://github.com/${REPO}/releases/download/v${VERSION}}"
ARCHIVE="nenkore-v${VERSION}-linux.tar.gz"
INSTALL_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/nenkore"
VENV_DIR="${INSTALL_ROOT}/venv"
BIN_DIR="$HOME/.local/bin"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

echo "=== NenKore v${VERSION} · Linux Installer ==="

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 (3.10+) is required. Install it first (e.g. sudo apt install python3 python3-venv)." >&2
  exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "[1/4] Downloading ${ARCHIVE} from GitHub Releases..."
curl -fsSL "${BASE_URL}/${ARCHIVE}" -o "${TMP_DIR}/${ARCHIVE}"

if curl -fsSL "${BASE_URL}/SHA256SUMS.txt" -o "${TMP_DIR}/SHA256SUMS.txt" 2>/dev/null; then
  echo "[2/4] Verifying SHA-256 checksum..."
  EXPECTED="$(awk -v f="${ARCHIVE}" '$2 == f || $2 == "*"f {print $1}' "${TMP_DIR}/SHA256SUMS.txt" | head -n 1)"
  if [ -n "${EXPECTED}" ]; then
    ACTUAL="$(sha256sum "${TMP_DIR}/${ARCHIVE}" | awk '{print $1}')"
    if [ "${ACTUAL}" != "${EXPECTED}" ]; then
      echo "SHA-256 mismatch! Expected ${EXPECTED}, got ${ACTUAL}" >&2
      exit 1
    fi
    echo "      SHA-256 verified OK (${ACTUAL:0:16}...)"
  fi
else
  echo "[2/4] Checksum file skipped (offline/local test)."
fi

echo "[3/4] Installing into ${INSTALL_ROOT}..."
mkdir -p "${INSTALL_ROOT}" "${BIN_DIR}" "${APP_DIR}" "${ICON_DIR}"
rm -rf "${INSTALL_ROOT}/app"
mkdir -p "${INSTALL_ROOT}/app"
tar -xzf "${TMP_DIR}/${ARCHIVE}" -C "${INSTALL_ROOT}/app" --strip-components=1

if [ ! -x "${VENV_DIR}/bin/python" ]; then
  python3 -m venv "${VENV_DIR}"
fi
"${VENV_DIR}/bin/pip" install --quiet --upgrade pip
"${VENV_DIR}/bin/pip" install --quiet --no-build-isolation --no-deps -e "${INSTALL_ROOT}/app" 2>/dev/null \
  || "${VENV_DIR}/bin/pip" install --quiet "${INSTALL_ROOT}/app"
"${VENV_DIR}/bin/pip" install --quiet "aiohttp>=3.9" "websockets>=10" "qrcode>=7.4"

cat > "${BIN_DIR}/nenkore" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export PYTHONPATH="${INSTALL_ROOT}/app/src\${PYTHONPATH:+:\${PYTHONPATH}}"
exec "${VENV_DIR}/bin/python" -m tonytak_cc "\$@"
EOF
chmod +x "${BIN_DIR}/nenkore"

echo "[4/4] Creating Desktop & Applications launcher icon..."
ICON_SRC="${INSTALL_ROOT}/app/src/tonytak_cc/resources/icon.svg"
ICON_DST="${ICON_DIR}/nenkore.svg"
if [ -f "${ICON_SRC}" ]; then
  cp "${ICON_SRC}" "${ICON_DST}"
fi

DESKTOP_ENTRY="[Desktop Entry]
Version=1.0
Type=Application
Name=NenKore
GenericName=Multi-Agent AI Command Studio
Comment=Open-Core Multi-Agent AI Command Studio by Yusef Altony
Exec=${BIN_DIR}/nenkore
Icon=${ICON_DST}
Terminal=false
Categories=Development;Utility;
StartupWMClass=NenKore
"
printf '%s' "${DESKTOP_ENTRY}" > "${APP_DIR}/nenkore.desktop"
chmod +x "${APP_DIR}/nenkore.desktop"

if [ -d "$HOME/Desktop" ]; then
  printf '%s' "${DESKTOP_ENTRY}" > "$HOME/Desktop/NenKore.desktop"
  chmod +x "$HOME/Desktop/NenKore.desktop"
  if command -v gio >/dev/null 2>&1; then
    gio set "$HOME/Desktop/NenKore.desktop" metadata::trusted true 2>/dev/null || true
  fi
fi

echo ""
echo "NenKore v${VERSION} installed successfully!"
echo "Launch from your Desktop icon or run: ${BIN_DIR}/nenkore"
