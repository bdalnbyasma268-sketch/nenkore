#!/usr/bin/env bash
# Build universal single-file NenKore-x86_64.AppImage (for Fedora, Arch, Manjaro, Ubuntu, etc.)
# Requires pyinstaller + appimagetool (used in GitHub Actions ubuntu-latest).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="${1:-2.7.0}"
OUT_DIR="${2:-${REPO_ROOT}/dist_release}"
OUT_APPIMAGE="${OUT_DIR}/NenKore-${VERSION}-x86_64.AppImage"

mkdir -p "${OUT_DIR}"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "[appimage] Building standalone PyInstaller binary..."
python3 -m PyInstaller \
  --noconfirm \
  --clean \
  --onedir \
  --name nenkore \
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

APPDIR="${TMP_DIR}/NenKore.AppDir"
mkdir -p "${APPDIR}/usr/bin" "${APPDIR}/usr/share/icons/hicolor/256x256/apps"
cp -r "${TMP_DIR}/dist/nenkore/." "${APPDIR}/usr/bin/"

if [ -f "${REPO_ROOT}/docs/assets/nenkore-icon.png" ]; then
  cp "${REPO_ROOT}/docs/assets/nenkore-icon.png" "${APPDIR}/nenkore.png"
  cp "${REPO_ROOT}/docs/assets/nenkore-icon.png" "${APPDIR}/usr/share/icons/hicolor/256x256/apps/nenkore.png"
fi

cat > "${APPDIR}/nenkore.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=NenKore
GenericName=Multi-Agent AI Command Studio
Comment=Multi-Agent AI Command Studio by Yusef Altony
Exec=nenkore
Icon=nenkore
Categories=Development;
Terminal=false
EOF

cat > "${APPDIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
exec "${HERE}/usr/bin/nenkore" "$@"
EOF
chmod 0755 "${APPDIR}/AppRun"

APPIMAGETOOL="${APPIMAGETOOL:-appimagetool}"
if ! command -v "${APPIMAGETOOL}" >/dev/null 2>&1; then
  APPIMAGETOOL="${TMP_DIR}/appimagetool-x86_64.AppImage"
  curl -fsSL "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage" -o "${APPIMAGETOOL}"
  chmod +x "${APPIMAGETOOL}"
fi

ARCH=x86_64 "${APPIMAGETOOL}" --appimage-extract-and-run "${APPDIR}" "${OUT_APPIMAGE}"
chmod +x "${OUT_APPIMAGE}"
echo "[appimage] Built ${OUT_APPIMAGE} ($(du -h "${OUT_APPIMAGE}" | cut -f1))"
