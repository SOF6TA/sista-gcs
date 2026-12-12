#!/bin/bash
# Construit le paquet Debian/Ubuntu installable sista-gcs_<version>_amd64.deb
# a partir du bundle PyInstaller (dist/sista_gcs/, onedir). A lancer depuis
# la racine du projet sista_gcs/ :
#
#   bash packaging/linux/build_deb.sh [VERSION]
#
# Prerequis : pyinstaller deja execute (pyinstaller pyinstaller/sista_gcs.spec
# --noconfirm), dpkg-deb present (paquet dpkg-dev sur Ubuntu/Debian).
set -euo pipefail

VERSION="${1:-0.1.0}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PKG_ROOT="$ROOT/packaging/linux/_build/sista-gcs_${VERSION}_amd64"

if [ ! -d "$ROOT/dist/sista_gcs" ]; then
    echo "ERREUR: $ROOT/dist/sista_gcs introuvable -- lancez d'abord :" >&2
    echo "  pyinstaller pyinstaller/sista_gcs.spec --noconfirm" >&2
    exit 1
fi

rm -rf "$PKG_ROOT"
mkdir -p "$PKG_ROOT/DEBIAN"
mkdir -p "$PKG_ROOT/opt/sista_gcs"
mkdir -p "$PKG_ROOT/usr/bin"
mkdir -p "$PKG_ROOT/usr/share/applications"
mkdir -p "$PKG_ROOT/usr/share/icons/hicolor/256x256/apps"

# Application figee (PyInstaller onedir)
cp -a "$ROOT/dist/sista_gcs/." "$PKG_ROOT/opt/sista_gcs/"

# Lanceur sur le PATH
install -m 0755 "$ROOT/packaging/linux/sista-gcs.launcher" "$PKG_ROOT/usr/bin/sista-gcs"

# Entree menu applications + icone
install -m 0644 "$ROOT/packaging/linux/sista-gcs.desktop" "$PKG_ROOT/usr/share/applications/sista-gcs.desktop"
install -m 0644 "$ROOT/app/resources/icon.png" "$PKG_ROOT/usr/share/icons/hicolor/256x256/apps/sista-gcs.png"

# Metadonnees DEBIAN/control (taille installee requise par dpkg)
INSTALLED_SIZE_KB=$(du -sk "$PKG_ROOT" | cut -f1)
sed "s/VERSION_PLACEHOLDER/${VERSION}/" "$ROOT/packaging/linux/control.template" > "$PKG_ROOT/DEBIAN/control"
echo "Installed-Size: ${INSTALLED_SIZE_KB}" >> "$PKG_ROOT/DEBIAN/control"

chmod -R go-w "$PKG_ROOT"
find "$PKG_ROOT" -type d -exec chmod 0755 {} \;

DEB_FILE="$ROOT/packaging/linux/sista-gcs_${VERSION}_amd64.deb"
dpkg-deb --root-owner-group --build "$PKG_ROOT" "$DEB_FILE"

echo ""
echo "Paquet construit : $DEB_FILE"
echo "Installation :  sudo apt install ./$(basename "$DEB_FILE")"
echo "Lancement     :  sista-gcs"
