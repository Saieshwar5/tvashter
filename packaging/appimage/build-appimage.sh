#!/usr/bin/env bash
set -euo pipefail

# Assemble Linux AppImage AppDir layout for Tvashter Studio v2.0.0
VERSION="${TVASHTER_VERSION:-2.0.0}"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APPDIR="${ROOT_DIR}/dist/Tvashter-${VERSION}.AppDir"

rm -rf "${APPDIR}"
mkdir -p "${APPDIR}/usr/bin" "${APPDIR}/usr/lib/tvashter"

cp -r "${ROOT_DIR}/src" "${ROOT_DIR}/pyproject.toml" "${ROOT_DIR}/README.md" "${APPDIR}/usr/lib/tvashter/"

cat > "${APPDIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
export PYTHONPATH="${HERE}/usr/lib/tvashter/src:${PYTHONPATH:-}"
exec python3 -m tvashter "${@:-dev}"
EOF
chmod 0755 "${APPDIR}/AppRun"

cat > "${APPDIR}/tvashter.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Tvashter Studio
Exec=AppRun
Icon=tvashter
Categories=Science;Engineering;
EOF

if command -v appimagetool >/dev/null 2>&1; then
  appimagetool "${APPDIR}" "${ROOT_DIR}/dist/Tvashter-${VERSION}-x86_64.AppImage"
else
  echo "Staged AppImage AppDir at ${APPDIR} (run appimagetool to produce .AppImage)"
fi
