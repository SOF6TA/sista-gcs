# -*- mode: python ; coding: utf-8 -*-
"""
Spec PyInstaller pour SISTA GCS, utilise pour la build Linux (.deb/AppImage,
ici testee en 'onedir' pour verification rapide) ET pour la build Windows
(.exe) lancee par le pipeline CI GitHub Actions (.github/workflows/build-windows.yml).

Lancement local :
    pyinstaller pyinstaller/sista_gcs.spec --noconfirm
"""
import os
import autobahn

block_cipher = None

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(SPEC)), ".."))

# autobahn.nvx (acceleration CFFI optionnelle du websocket utilise par
# roslibpy) lit ses propres fichiers .c a l'import (ex. _utf8validator.c,
# _xormasker.c) meme quand l'acceleration n'est pas activee -- PyInstaller ne
# les embarque pas automatiquement puisque ce sont des sources C et non des
# modules Python. Sans ca, l'executable fige plante au demarrage avec un
# FileNotFoundError des le premier "import roslibpy". On embarque donc tout
# le dossier autobahn/nvx tel quel.
AUTOBAHN_DIR = os.path.dirname(autobahn.__file__)

datas = [
    (os.path.join(ROOT, "app", "resources"), os.path.join("app", "resources")),
    (os.path.join(AUTOBAHN_DIR, "nvx"), os.path.join("autobahn", "nvx")),
]

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "roslibpy",
        "autobahn.twisted.websocket",
        "twisted.internet.reactor",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    cipher=block_cipher,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="sista_gcs",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=os.path.join(ROOT, "app", "resources", "icon.ico") if os.path.exists(
        os.path.join(ROOT, "app", "resources", "icon.ico")) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="sista_gcs",
)
