#!/usr/bin/env bash
set -euo pipefail

# Build a Debian/Ubuntu .deb package for Tvashter v2.0.0
PKG_NAME="tvashter"
VERSION="${TVASHTER_VERSION:-2.0.0}"
ARCH="all"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BUILD_DIR="${ROOT_DIR}/dist/deb/${PKG_NAME}_${VERSION}_${ARCH}"

rm -rf "${BUILD_DIR}"
mkdir -p "${BUILD_DIR}/DEBIAN" \
         "${BUILD_DIR}/usr/lib/tvashter" \
         "${BUILD_DIR}/usr/bin" \
         "${BUILD_DIR}/usr/share/applications"

cat > "${BUILD_DIR}/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: science
Priority: optional
Architecture: ${ARCH}
Depends: python3 (>= 3.11), python3-pip
Recommends: calculix-ccx, gmsh, kicad, blender, poppler-utils
Maintainer: Tvashter Maintainers <maintainers@tvashter.dev>
Description: Local-first AI-native Physical Product Engineering Studio
 Tvashter combines parametric CSG/B-Rep CAD, pin-level KiCad ECAD, real native
 CalculiX FEA, SciPy 3D FVM Thermal, MuJoCo dynamics, interactive WebGL2 PBR,
 direct 3D printer integration, and multi-tenant Streamable HTTP MCP.
EOF

cp -r "${ROOT_DIR}/src" "${ROOT_DIR}/pyproject.toml" "${ROOT_DIR}/README.md" "${BUILD_DIR}/usr/lib/tvashter/"

cat > "${BUILD_DIR}/usr/bin/tvashter" <<'EOF'
#!/usr/bin/env bash
exec python3 -m tvashter "$@"
EOF
chmod 0755 "${BUILD_DIR}/usr/bin/tvashter"

cat > "${BUILD_DIR}/usr/share/applications/tvashter-studio.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Tvashter Studio
Comment=AI-First Physical Product Engineering Studio
Exec=tvashter dev
Terminal=false
Categories=Science;Engineering;Development;
EOF

if command -v dpkg-deb >/dev/null 2>&1; then
  dpkg-deb --build "${BUILD_DIR}" "${ROOT_DIR}/dist/${PKG_NAME}_${VERSION}_${ARCH}.deb"
  echo "Built ${ROOT_DIR}/dist/${PKG_NAME}_${VERSION}_${ARCH}.deb"
else
  echo "Staged Debian package tree at ${BUILD_DIR} (install dpkg-deb to archive .deb)"
fi
