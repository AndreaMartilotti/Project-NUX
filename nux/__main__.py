import sys
from pathlib import Path

from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from nux.ui.backend import Backend

app = QGuiApplication(sys.argv)
QQuickStyle.setStyle("Fusion")
backend = Backend()
engine = QQmlApplicationEngine()
engine.rootContext().setContextProperty("backend", backend)
engine.load(Path(__file__).parent / "ui" / "Main.qml")
if not engine.rootObjects():
    sys.exit(1)
sys.exit(app.exec())
