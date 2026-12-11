from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from clipboard_space import __version__
from clipboard_space.monitor import ClipboardMonitor
from clipboard_space.store import Clip, ClipStore


RETENTION_OPTIONS: tuple[tuple[str, int | None], ...] = (
    ("1 hour", 60 * 60),
    ("6 hours", 6 * 60 * 60),
    ("24 hours", 24 * 60 * 60),
    ("7 days", 7 * 24 * 60 * 60),
    ("Never", None),
)


class ClipCard(QGraphicsItem):
    WIDTH = 260.0
    HEIGHT = 184.0

    def __init__(
        self,
        clip: Clip,
        on_copy,
        on_pin,
        on_delete,
        on_move,
    ) -> None:
        super().__init__()
        self.clip = clip
        self.on_copy = on_copy
        self.on_pin = on_pin
        self.on_delete = on_delete
        self.on_move = on_move
        self._press_scene_pos: QPointF | None = None
        self.setPos(clip.x, clip.y)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setZValue(1 if clip.pinned else 0)

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self.WIDTH, self.HEIGHT)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        rect = self.boundingRect()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#40506a" if self.clip.pinned else "#303b50"), 1.2))
        painter.setBrush(QColor("#202b3d" if self.clip.pinned else "#1a2231"))
        painter.drawRoundedRect(rect, 12, 12)

        painter.setPen(QColor("#dce8f8"))
        painter.setFont(QFont("Sans Serif", 9, QFont.Weight.DemiBold))
        badge = "PINNED" if self.clip.pinned else self.clip.source.upper()
        painter.drawText(QRectF(13, 9, 130, 24), Qt.AlignmentFlag.AlignVCenter, badge)

        pin_rect = QRectF(self.WIDTH - 78, 8, 48, 25)
        painter.setPen(QColor("#96a9c5"))
        painter.setFont(QFont("Sans Serif", 8))
        painter.drawText(
            pin_rect, Qt.AlignmentFlag.AlignCenter, "Unpin" if self.clip.pinned else "Pin"
        )
        painter.drawText(
            QRectF(self.WIDTH - 29, 8, 20, 25), Qt.AlignmentFlag.AlignCenter, "×"
        )

        painter.setPen(QColor("#e6edf7"))
        painter.setFont(QFont("Monospace", 9))
        preview = self.clip.content[:1200]
        if len(self.clip.content) > len(preview):
            preview += "…"
        painter.drawText(
            QRectF(13, 42, self.WIDTH - 26, 98),
            Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextExpandTabs,
            preview,
        )

        painter.setPen(QColor("#9aabc2"))
        painter.setFont(QFont("Sans Serif", 8))
        painter.drawText(
            QRectF(13, self.HEIGHT - 34, 96, 22),
            Qt.AlignmentFlag.AlignVCenter,
            "Copy",
        )
        relative = self._relative_time(self.clip.last_used)
        painter.drawText(
            QRectF(72, self.HEIGHT - 34, self.WIDTH - 84, 22),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            relative,
        )

    def mousePressEvent(self, event) -> None:
        self._press_scene_pos = event.scenePos()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        moved = (
            self._press_scene_pos is not None
            and (event.scenePos() - self._press_scene_pos).manhattanLength() > 4
        )
        super().mouseReleaseEvent(event)
        if not moved:
            pos = event.pos()
            if pos.x() >= self.WIDTH - 82 and pos.y() <= 38:
                if pos.x() >= self.WIDTH - 38:
                    self.on_delete(self.clip)
                else:
                    self.on_pin(self.clip)
            elif pos.y() >= self.HEIGHT - 40:
                self.on_copy(self.clip)
        if moved:
            self.on_move(self.clip, self.pos().x(), self.pos().y())
        self._press_scene_pos = None

    @staticmethod
    def _relative_time(timestamp: float) -> str:
        seconds = max(0, int(time.time() - timestamp))
        if seconds < 60:
            return "just now"
        if seconds < 3600:
            return f"{seconds // 60}m ago"
        if seconds < 86400:
            return f"{seconds // 3600}h ago"
        return f"{seconds // 86400}d ago"


class ClipboardCanvas(QGraphicsView):
    def __init__(self, scene: QGraphicsScene) -> None:
        super().__init__(scene)
        self.setObjectName("canvas")
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QColor("#111722"))
        self.setSceneRect(-1600, -1200, 3600, 2800)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
            self.scale(factor, factor)
            event.accept()
            return
        super().wheelEvent(event)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        grid = 40
        left = int(rect.left()) - (int(rect.left()) % grid)
        top = int(rect.top()) - (int(rect.top()) % grid)
        lines = []
        x = left
        while x < rect.right():
            lines.append((QPointF(x, rect.top()), QPointF(x, rect.bottom())))
            x += grid
        y = top
        while y < rect.bottom():
            lines.append((QPointF(rect.left(), y), QPointF(rect.right(), y)))
            y += grid
        painter.setPen(QPen(QColor("#1a2331"), 1))
        for start, end in lines:
            painter.drawLine(start, end)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Clipboard Space")
        self.resize(1180, 780)
        self.settings = QSettings("sasap-debug", "ClipboardSpace")
        data_dir = Path(
            os.environ.get(
                "XDG_DATA_HOME", str(Path.home() / ".local" / "share")
            )
        ) / "clipboard-space"
        retention = self.settings.value("retention_seconds", 24 * 60 * 60)
        if retention == "never":
            ttl = None
        else:
            try:
                ttl = int(retention)
            except (TypeError, ValueError):
                ttl = 24 * 60 * 60
        self.store = ClipStore(data_dir / "clips.sqlite3", ttl)
        self.scene = QGraphicsScene(self)
        self.canvas = ClipboardCanvas(self.scene)
        self.cards: list[ClipCard] = []
        self._build_ui()
        self._load_retention()
        self.refresh_canvas()

        self.monitor = ClipboardMonitor(self)
        self.monitor.captured.connect(self._capture_clip)
        self.monitor.warning.connect(self._show_warning)
        self.monitor.start()

        self.expiry_timer = QTimer(self)
        self.expiry_timer.timeout.connect(self._expire_old_clips)
        self.expiry_timer.start(30_000)

    def _build_ui(self) -> None:
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        toolbar = QHBoxLayout()
        title = QLabel("Clipboard Space")
        title.setObjectName("title")
        toolbar.addWidget(title)
        toolbar.addSpacing(14)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search clips…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_cards)
        toolbar.addWidget(self.search, 1)

        toolbar.addWidget(QLabel("Keep unpinned:"))
        self.retention = QComboBox()
        for label, seconds in RETENTION_OPTIONS:
            self.retention.addItem(label, seconds if seconds is not None else "never")
        self.retention.currentIndexChanged.connect(self._retention_changed)
        toolbar.addWidget(self.retention)

        zoom_out = QPushButton("−")
        zoom_out.setToolTip("Zoom out")
        zoom_out.clicked.connect(lambda: self.canvas.scale(1 / 1.15, 1 / 1.15))
        toolbar.addWidget(zoom_out)
        zoom_reset = QPushButton("100%")
        zoom_reset.setToolTip("Reset zoom")
        zoom_reset.clicked.connect(self.canvas.resetTransform)
        toolbar.addWidget(zoom_reset)
        zoom_in = QPushButton("+")
        zoom_in.setToolTip("Zoom in")
        zoom_in.clicked.connect(lambda: self.canvas.scale(1.15, 1.15))
        toolbar.addWidget(zoom_in)
        layout.addLayout(toolbar)
        layout.addWidget(self.canvas, 1)

        self.status = QLabel("Waiting for clipboard changes…")
        self.status.setObjectName("status")
        layout.addWidget(self.status)
        self.setCentralWidget(root)
        self.setStyleSheet(
            """
            QWidget { background: #111722; color: #e6edf7; font: 10pt "Sans Serif"; }
            QLabel#title { font-size: 16pt; font-weight: 600; }
            QLabel#status { color: #9aabc2; padding: 2px 4px; }
            QLineEdit, QComboBox {
                background: #1a2231; border: 1px solid #303b50;
                border-radius: 7px; padding: 7px 9px;
            }
            QPushButton {
                background: #202b3d; border: 1px solid #303b50;
                border-radius: 7px; padding: 6px 10px;
            }
            QPushButton:hover { background: #2a3850; }
            QGraphicsView#canvas {
                border: 1px solid #252f40; border-radius: 10px;
            }
            """
        )

    def _load_retention(self) -> None:
        value = self.settings.value("retention_seconds", 24 * 60 * 60)
        if value == "never":
            self.retention.setCurrentIndex(len(RETENTION_OPTIONS) - 1)
            self.store.ttl_seconds = None
            return
        try:
            seconds = int(value)
        except (TypeError, ValueError):
            seconds = 24 * 60 * 60
        for index, (_, option_seconds) in enumerate(RETENTION_OPTIONS):
            if option_seconds == seconds:
                self.retention.setCurrentIndex(index)
                return

    def _retention_changed(self, index: int) -> None:
        value = self.retention.itemData(index)
        if value == "never":
            self.store.ttl_seconds = None
            self.settings.setValue("retention_seconds", "never")
        else:
            self.store.ttl_seconds = int(value)
            self.settings.setValue("retention_seconds", int(value))

    def refresh_canvas(self) -> None:
        self.scene.clear()
        self.cards.clear()
        for clip in self.store.all():
            card = ClipCard(
                clip,
                self._copy_clip,
                self._toggle_pin,
                self._delete_clip,
                self._move_clip,
            )
            self.scene.addItem(card)
            self.cards.append(card)
        self._filter_cards(self.search.text() if hasattr(self, "search") else "")
        self.status.setText(f"{len(self.cards)} clips · drag cards to arrange the space")

    def _filter_cards(self, query: str) -> None:
        normalized = query.casefold().strip()
        for card in self.cards:
            card.setVisible(normalized in card.clip.content.casefold())

    def _capture_clip(self, content: str, source: str) -> None:
        if len(content.encode("utf-8")) > 2 * 1024 * 1024:
            self.status.setText("Ignored a text clip larger than 2 MiB.")
            return
        clip = self.store.add(content, source)
        if clip is None:
            return
        self.refresh_canvas()
        self.status.setText(f"Captured {source} text · {len(self.cards)} clips")

    def _copy_clip(self, clip: Clip) -> None:
        if shutil.which("wl-copy") is None:
            self._show_warning("wl-copy was not found. Install wl-clipboard to copy clips.")
            return
        try:
            result = subprocess.run(
                ["wl-copy", "--type", "text/plain"],
                input=clip.content.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=2,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self._show_warning("wl-copy timed out while copying the clip.")
            return
        if result.returncode != 0:
            message = result.stderr.decode("utf-8", errors="replace").strip()
            self._show_warning(message or "wl-copy could not set the clipboard.")
            return
        self.status.setText("Copied clip to clipboard.")

    def _toggle_pin(self, clip: Clip) -> None:
        self.store.set_pinned(clip.id, not clip.pinned)
        self.refresh_canvas()

    def _delete_clip(self, clip: Clip) -> None:
        self.store.delete(clip.id)
        self.refresh_canvas()
        self.status.setText("Clip deleted.")

    def _move_clip(self, clip: Clip, x: float, y: float) -> None:
        self.store.set_position(clip.id, x, y)

    def _expire_old_clips(self) -> None:
        if self.store.prune_expired():
            self.refresh_canvas()

    def _show_warning(self, message: str) -> None:
        self.status.setText(message)

    def closeEvent(self, event) -> None:
        if self.monitor.isRunning():
            self.monitor.requestInterruption()
            self.monitor.wait(1500)
        self.store.close()
        super().closeEvent(event)

def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Clipboard Space")
    app.setApplicationVersion(__version__)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
