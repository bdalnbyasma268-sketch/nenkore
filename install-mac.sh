#!/usr/bin/env bash
# NenKore Open-Core macOS Installer (Apple Silicon & Intel)
# Downloads verified macOS package from GitHub Releases and installs ~/Applications/NenKore.app + ~/.local/bin/nenkore
set -euo pipefail

REPO="${NENKORE_REPO:-bdalnbyasma268-sketch/nenkore}"
VERSION="${NENKORE_VERSION:-2.6.0}"
BASE_URL="${NENKORE_BASE_URL:-https://github.com/${REPO}/releases/download/v${VERSION}}"
ARCHIVE="nenkore-v${VERSION}-macos.tar.gz"
INSTALL_ROOT="$HOME/Library/Application Support/NenKore"
VENV_DIR="${INSTALL_ROOT}/venv"
BIN_DIR="$HOME/.local/bin"
APP_BUNDLE="$HOME/Applications/NenKore.app"

echo "=== NenKore v${VERSION} · macOS Installer ==="

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 (3.10+) is required. Install via Homebrew: brew install python@3.12" >&2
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
    ACTUAL="$(shasum -a 256 "${TMP_DIR}/${ARCHIVE}" | awk '{print $1}')"
    if [ "${ACTUAL}" != "${EXPECTED}" ]; then
      echo "SHA-256 mismatch! Expected ${EXPECTED}, got ${ACTUAL}" >&2
      exit 1
    fi
    echo "      SHA-256 verified OK (${ACTUAL:0:16}...)"
  fi
fi

echo "[3/4] Installing into ${INSTALL_ROOT}..."
mkdir -p "${INSTALL_ROOT}/app" "${BIN_DIR}" "$HOME/Applications"
rm -rf "${INSTALL_ROOT}/app"
mkdir -p "${INSTALL_ROOT}/app"
tar -xzf "${TMP_DIR}/${ARCHIVE}" -C "${INSTALL_ROOT}/app" --strip-components=1

if [ ! -x "${VENV_DIR}/bin/python" ]; then
  python3 -m venv "${VENV_DIR}"
fi
"${VENV_DIR}/bin/pip" install --quiet --upgrade pip
"${VENV_DIR}/bin/pip" install --quiet "aiohttp>=3.9" "websockets>=10" "qrcode>=7.4"

cat > "${BIN_DIR}/nenkore" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export PYTHONPATH="${INSTALL_ROOT}/app/src\${PYTHONPATH:+:\${PYTHONPATH}}"
exec "${VENV_DIR}/bin/python" -m tonytak_cc "\$@"
EOF
chmod +x "${BIN_DIR}/nenkore"

echo "[4/4] Creating ${APP_BUNDLE}..."
rm -rf "${APP_BUNDLE}"
mkdir -p "${APP_BUNDLE}/Contents/MacOS" "${APP_BUNDLE}/Contents/Resources"

cat > "${APP_BUNDLE}/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>NenKore</string>
  <key>CFBundleDisplayName</key><string>NenKore</string>
  <key>CFBundleIdentifier</key><string>dev.nenkore.studio</string>
  <key>CFBundleVersion</key><string>${VERSION}</string>
  <key>CFBundleShortVersionString</key><string>${VERSION}</string>
  <key>CFBundleExecutable</key><string>NenKore</string>
  <key>CFBundlePackageType</key><string>APPL</string>
</dict>
</plist>
EOF

cat > "${APP_BUNDLE}/Contents/MacOS/NenKore" <<EOF
#!/usr/bin/env bash
exec "${BIN_DIR}/nenkore"
EOF
chmod +x "${APP_BUNDLE}/Contents/MacOS/NenKore"

echo ""
echo "NenKore v${VERSION} installed successfully!"
echo "Open ~/Applications/NenKore.app or run: ${BIN_DIR}/nenkore"
