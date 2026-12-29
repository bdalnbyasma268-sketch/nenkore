#!/usr/bin/env bash
# Native macOS builder (runs on macOS runner): builds standalone NenKore.app (PyInstaller),
# native Next->Next->Install .pkg wizard (pkgbuild/productbuild), and drag-to-Applications .dmg (hdiutil).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="${1:-2.7.0}"
OUT_DIR="${2:-${REPO_ROOT}/dist_release}"
mkdir -p "${OUT_DIR}"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

ICON_ICNS="${TMP_DIR}/NenKore.icns"
python3 "${REPO_ROOT}/packaging/make_icns.py" "${REPO_ROOT}/docs/assets/nenkore-icon.png" "${ICON_ICNS}"

echo "[macos-native] Building standalone NenKore.app with PyInstaller..."
python3 -m PyInstaller \
  --noconfirm \
  --clean \
  --windowed \
  --onedir \
  --name NenKore \
  --icon "${ICON_ICNS}" \
  --osx-bundle-identifier dev.nenkore.studio \
  --distpath "${TMP_DIR}/dist" \
  --workpath "${TMP_DIR}/work" \
  --specpath "${TMP_DIR}/spec" \
  --paths "${REPO_ROOT}/src" \
  --add-data "${REPO_ROOT}/src/tonytak_cc/web/static:tonytak_cc/web/static" \
  --add-data "${REPO_ROOT}/src/tonytak_cc/resources:tonytak_cc/resources" \
  --exclude-module PyQt5 \
  --exclude-module tkinter \
  --exclude-module matplotlib \
  --exclude-module numpy \
  --exclude-module scipy \
  --exclude-module PIL \
  "${REPO_ROOT}/src/tonytak_cc/__main__.py"

APP_BUNDLE="${TMP_DIR}/dist/NenKore.app"
test -d "${APP_BUNDLE}"

# 1. Build native macOS .pkg installer wizard (Continue -> Continue -> Install -> Close)
PKG_OUT="${OUT_DIR}/NenKore-${VERSION}-macOS.pkg"
PKG_ROOT="${TMP_DIR}/pkg_root"
mkdir -p "${PKG_ROOT}/Applications"
cp -R "${APP_BUNDLE}" "${PKG_ROOT}/Applications/NenKore.app"
pkgbuild \
  --root "${PKG_ROOT}" \
  --identifier "dev.nenkore.studio" \
  --version "${VERSION}" \
  --install-location "/" \
  "${TMP_DIR}/NenKore-component.pkg"
productbuild \
  --package "${TMP_DIR}/NenKore-component.pkg" \
  "${PKG_OUT}"
echo "[macos-native] Built ${PKG_OUT} ($(du -h "${PKG_OUT}" | cut -f1))"

# 2. Build drag-to-Applications .dmg disk image
DMG_OUT="${OUT_DIR}/NenKore-${VERSION}-macOS.dmg"
DMG_STAGE="${TMP_DIR}/dmg_stage"
mkdir -p "${DMG_STAGE}"
cp -R "${APP_BUNDLE}" "${DMG_STAGE}/NenKore.app"
ln -s /Applications "${DMG_STAGE}/Applications"
hdiutil create \
  -volname "NenKore ${VERSION}" \
  -srcfolder "${DMG_STAGE}" \
  -ov -format UDZO \
  "${DMG_OUT}"
echo "[macos-native] Built ${DMG_OUT} ($(du -h "${DMG_OUT}" | cut -f1))"
