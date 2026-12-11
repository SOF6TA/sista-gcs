#!/usr/bin/env python3
"""
SISTA GCS -- point d'entree de l'application.
Cross-platform (Windows / Ubuntu) : PySide6 (Qt) + roslibpy pour la connexion
reelle, aucune dependance ROS2 locale requise sur le poste de pilotage.

Lancement en developpement :  python3 main.py
Build installeur             :  voir pyinstaller/ et windows/ (README.md)
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# QtWebEngine (utilise pour la carte GPS "Mission Planner") doit avoir le
# partage de contexte OpenGL active AVANT la creation de QApplication, et a
# besoin d'etre lance sans sandbox Chromium quand le process tourne en root
# ou dans un conteneur restreint (sinon il plante au demarrage). Ces reglages
# sont sans danger sur un poste utilisateur normal (Windows/Ubuntu desktop).
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu --disable-software-rasterizer")

from PySide6.QtCore import Qt, QCoreApplication
QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon

from app.widgets.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("SISTA GCS")
    app.setOrganizationName("SISTA_ROBOTIC_DZ")
    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app", "resources", "icon.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
