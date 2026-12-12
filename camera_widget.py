"""
Affichage d'un flux camera :
  - reel  : lit un flux MJPEG servi par web_video_server (multipart/x-mixed-
            replace) via QNetworkAccessManager, sans dependance supplementaire ;
            extrait chaque image JPEG par ses marqueurs SOI/EOI (0xFFD8..0xFFD9),
            methode standard pour ce format de flux.
  - simule : dessine une animation procedurale clairement identifiee comme
            demonstration lorsque l'URL vaut "sim://<camera>".
"""
from PySide6.QtCore import QTimer, QUrl, QByteArray, Qt
from PySide6.QtGui import QPixmap, QPainter, QColor, QLinearGradient, QImage
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout

SOI = b"\xff\xd8"
EOI = b"\xff\xd9"


class CameraWidget(QWidget):
    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self._label_text = label
        self._buffer = QByteArray()
        self._manager: QNetworkAccessManager | None = None
        self._reply = None
        self._sim_colors = {"tapo": ("#2a2a2a", "#555555"), "realsense": ("#1f3864", "#2a8c82"),
                             "kinect": ("#1b1b3a", "#3a3a7a")}
        self._sim_phase = 0.0
        self._sim_timer = QTimer(self)
        self._sim_timer.setInterval(50)
        self._sim_timer.timeout.connect(self._draw_sim_frame)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setStyleSheet("background:#0a0f16;color:#8ba0b3;")
        self.image_label.setText(f"{label} — pas de flux")
        self.image_label.setScaledContents(False)
        layout.addWidget(self.image_label)

    def set_source(self, url: str, camera_key: str):
        self._sim_timer.stop()
        if self._reply is not None:
            self._reply.abort()
            self._reply = None
        if url.startswith("sim://"):
            self._sim_key = camera_key
            self._sim_timer.start()
            return
        if self._manager is None:
            self._manager = QNetworkAccessManager(self)
        request = QNetworkRequest(QUrl(url))
        self._reply = self._manager.get(request)
        self._buffer.clear()
        self._reply.readyRead.connect(self._on_ready_read)
        self._reply.errorOccurred.connect(self._on_error)

    def stop(self):
        self._sim_timer.stop()
        if self._reply is not None:
            self._reply.abort()
            self._reply = None

    # ------------------------------------------------------------------ #
    def _on_ready_read(self):
        self._buffer.append(self._reply.readAll())
        data = bytes(self._buffer)
        start = data.find(SOI)
        end = data.find(EOI, start + 2) if start >= 0 else -1
        if start >= 0 and end >= 0:
            jpeg = data[start:end + 2]
            img = QImage.fromData(jpeg, "JPG")
            if not img.isNull():
                self.image_label.setPixmap(QPixmap.fromImage(img).scaled(
                    self.image_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self._buffer = QByteArray(data[end + 2:])

    def _on_error(self, _code):
        self.image_label.setText(f"{self._label_text} — flux indisponible (verifier web_video_server)")

    def _draw_sim_frame(self):
        self._sim_phase += 1
        w, h = max(1, self.image_label.width()), max(1, self.image_label.height())
        img = QImage(w, h, QImage.Format_RGB32)
        p = QPainter(img)
        c1, c2 = self._sim_colors.get(self._sim_key, ("#222222", "#444444"))
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0, QColor(c1))
        grad.setColorAt(1, QColor(c2))
        p.fillRect(img.rect(), grad)
        p.setPen(QColor(255, 255, 255, 20))
        for i in range(6):
            y = int((self._sim_phase * 1.5 + i * h / 6) % h)
            p.drawLine(0, y, w, y)
        p.setPen(QColor(255, 255, 255, 160))
        p.drawText(img.rect(), Qt.AlignBottom | Qt.AlignHCenter, f"{self._label_text} (demo)")
        p.end()
        self.image_label.setPixmap(QPixmap.fromImage(img))
