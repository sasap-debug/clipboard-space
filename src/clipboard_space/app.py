from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRectF,
    QSettings,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMainWindow,
    QPushButton,
    QStyle,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from clipboard_space import __version__
from clipboard_space.monitor import ClipboardMonitor
from clipboard_space.shortcuts import GlobalShortcut
from clipboard_space.store import Clip, ClipStore


RETENTION_OPTIONS: tuple[tuple[str, int | None], ...] = (
    ("1 hour", 60 * 60),
    ("6 hours", 6 * 60 * 60),
    ("24 hours", 24 * 60 * 60),
    ("7 days", 7 * 24 * 60 * 60),
    ("Indefinitely", None),
)


class ClipCard(QGraphicsItem):
    WIDTH = 260.0
    HEIGHT = 184.0
    MIN_WIDTH = 200.0
    MIN_HEIGHT = 150.0

    def __init__(
        self,
        clip: Clip,
        on_copy,
        on_pin,
        on_delete,
        on_move,
        on_resize,
        on_zoom,
        on_color,
        on_link,
        on_card_click,
        on_move_live,
    ) -> None:
        super().__init__()
        self.clip = clip
        self.on_copy = on_copy
        self.on_pin = on_pin
        self.on_delete = on_delete
        self.on_move = on_move
        self.on_resize = on_resize
        self.on_zoom = on_zoom
        self.on_color = on_color
        self.on_link = on_link
        self.on_card_click = on_card_click
        self.on_move_live = on_move_live
        self._press_scene_pos: QPointF | None = None
        self._resize_start: QPointF | None = None
        self._resize_size: tuple[float, float] | None = None
        self._resizing = False
        self.setPos(clip.x, clip.y)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self.setToolTip(
            "Click the color dot to change this card; drag the lower-right corner to resize."
        )
        self.setZValue(1 if clip.pinned else 0)

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self.clip.width, self.clip.height)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        rect = self.boundingRect()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#86a7d2" if self.clip.pinned else "#303b50"), 1.2))
        painter.setBrush(QColor(self.clip.color))
        painter.drawRoundedRect(rect, 12, 12)

        painter.setPen(QColor("#dce8f8"))
        painter.setFont(QFont("Sans Serif", 9, QFont.Weight.DemiBold))
        badge = "PINNED" if self.clip.pinned else self.clip.source.upper()
        painter.drawText(QRectF(13, 9, self.clip.width - 158, 24), Qt.AlignmentFlag.AlignVCenter, badge)

        painter.setBrush(QColor("#93b7e5"))
        painter.setPen(QPen(QColor("#dce8f8"), 1))
        painter.drawEllipse(QRectF(self.clip.width - 130, 14, 12, 12))

        pin_rect = QRectF(self.clip.width - 82, 8, 48, 25)
        painter.setPen(QColor("#96a9c5"))
        painter.setFont(QFont("Sans Serif", 8))
        painter.drawText(
            pin_rect, Qt.AlignmentFlag.AlignCenter, "Unpin" if self.clip.pinned else "Pin"
        )
        painter.drawText(
            QRectF(self.clip.width - 29, 8, 20, 25), Qt.AlignmentFlag.AlignCenter, "×"
        )

        content_rect = QRectF(13, 40, self.clip.width - 26, self.clip.height - 82)
        painter.save()
        painter.setClipRect(content_rect)
        painter.setPen(QColor("#e6edf7"))
        painter.setFont(QFont("Monospace", max(6, round(9 * self.clip.zoom))))
        preview = self.clip.content[:1200]
        if len(self.clip.content) > len(preview):
            preview += "…"
        painter.drawText(
            content_rect,
            Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextExpandTabs,
            preview,
        )
        painter.restore()

        painter.setPen(QColor("#9aabc2"))
        painter.setFont(QFont("Sans Serif", 8))
        painter.drawText(
            QRectF(13, self.clip.height - 34, 42, 22),
            Qt.AlignmentFlag.AlignVCenter,
            "Copy",
        )
        painter.drawText(
            QRectF(52, self.clip.height - 34, 38, 22),
            Qt.AlignmentFlag.AlignVCenter,
            "Link",
        )
        painter.drawText(
            QRectF(98, self.clip.height - 34, 22, 22),
            Qt.AlignmentFlag.AlignCenter,
            "−",
        )
        painter.drawText(
            QRectF(121, self.clip.height - 34, 22, 22),
            Qt.AlignmentFlag.AlignCenter,
            "+",
        )
        painter.drawText(
            QRectF(143, self.clip.height - 34, 32, 22),
            Qt.AlignmentFlag.AlignCenter,
            f"{self.clip.zoom:.1f}×",
        )
        relative = self._relative_time(self.clip.last_used)
        if self.clip.width >= 260:
            painter.drawText(
                QRectF(175, self.clip.height - 34, self.clip.width - 205, 22),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                relative,
            )
        painter.setPen(QPen(QColor("#96a9c2"), 1.5))
        grip_x, grip_y = self.clip.width - 13, self.clip.height - 13
        painter.drawLine(QPointF(grip_x + 7, grip_y), QPointF(grip_x, grip_y + 7))
        painter.drawLine(QPointF(grip_x + 11, grip_y), QPointF(grip_x, grip_y + 11))

    def mousePressEvent(self, event) -> None:
        self._press_scene_pos = event.scenePos()
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._resize_handle(event.pos())
        ):
            self._resizing = True
            self._resize_start = event.scenePos()
            self._resize_size = (self.clip.width, self.clip.height)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._resizing and self._resize_start and self._resize_size:
            delta = event.scenePos() - self._resize_start
            width = max(self.MIN_WIDTH, self._resize_size[0] + delta.x())
            height = max(self.MIN_HEIGHT, self._resize_size[1] + delta.y())
            self.prepareGeometryChange()
            self.clip = replace(self.clip, width=width, height=height)
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)
        if self._press_scene_pos is not None:
            self.on_move_live(self, self.pos().x(), self.pos().y())

    def mouseReleaseEvent(self, event) -> None:
        was_resizing = self._resizing
        moved = (
            self._press_scene_pos is not None
            and (event.scenePos() - self._press_scene_pos).manhattanLength() > 4
        )
        self._resizing = False
        super().mouseReleaseEvent(event)
        if was_resizing:
            self.on_resize(self.clip, self.clip.width, self.clip.height)
        elif not moved:
            pos = event.pos()
            if self.on_card_click(self.clip):
                pass
            elif pos.y() <= 38 and pos.x() >= self.clip.width - 38:
                self.on_delete(self.clip)
            elif pos.y() <= 38 and pos.x() >= self.clip.width - 82:
                self.on_pin(self.clip)
            elif pos.y() <= 38 and pos.x() >= self.clip.width - 140:
                self.on_color(self.clip)
            elif pos.y() >= self.clip.height - 42:
                if pos.x() < 50:
                    self.on_copy(self.clip)
                elif pos.x() < 94:
                    self.on_link(self.clip)
                elif 98 <= pos.x() < 121:
                    self._change_zoom(-0.1)
                elif 121 <= pos.x() < 144:
                    self._change_zoom(0.1)
        if moved:
            self.on_move(self.clip, self.pos().x(), self.pos().y())
        self._press_scene_pos = None
        self._resize_start = None
        self._resize_size = None

    def hoverMoveEvent(self, event) -> None:
        self.setCursor(
            Qt.CursorShape.SizeFDiagCursor
            if self._resize_handle(event.pos())
            else Qt.CursorShape.ArrowCursor
        )
        super().hoverMoveEvent(event)

    def _change_zoom(self, delta: float) -> None:
        zoom = min(1.8, max(0.7, round(self.clip.zoom + delta, 1)))
        if zoom == self.clip.zoom:
            return
        self.clip = replace(self.clip, zoom=zoom)
        self.on_zoom(self.clip, zoom)
        self.update()

    def _resize_handle(self, pos: QPointF) -> bool:
        return (
            pos.x() >= self.clip.width - 16
            and pos.y() >= self.clip.height - 16
        )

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


class WireItem(QGraphicsPathItem):
    def __init__(self, first_id: int, second_id: int, on_delete) -> None:
        super().__init__()
        self.first_id = first_id
        self.second_id = second_id
        self.on_delete = on_delete
        self.phase = ((first_id * 37 + second_id * 17) % 100) / 100 * 6.28
        self.setPen(QPen(QColor("#6c9bd2"), 2.5))
        self.setZValue(-1)
        self.setToolTip("Click to unlink these clips")
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)

    def update_cable(self, start: QPointF, end: QPointF, phase: float) -> None:
        delta_x = end.x() - start.x()
        delta_y = end.y() - start.y()
        sag = max(28.0, abs(delta_x) * 0.1 + abs(delta_y) * 0.12)
        wobble = 3.0 * math.sin(phase + self.phase)
        path = QPainterPath(start)
        path.cubicTo(
            QPointF(start.x() + delta_x / 3, start.y() + sag + wobble),
            QPointF(end.x() - delta_x / 3, end.y() + sag - wobble),
            end,
        )
        self.setPath(path)

    def mousePressEvent(self, event) -> None:
        self.on_delete(self.first_id, self.second_id)
        event.accept()


class ClipboardCanvas(QGraphicsView):
    zoom_changed = Signal(float)

    def __init__(self, scene: QGraphicsScene) -> None:
        super().__init__(scene)
        self.setObjectName("canvas")
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QColor("#111722"))
        self.setSceneRect(-2000, -1500, 4000, 3000)
        self._expanding_scene = False
        self.horizontalScrollBar().valueChanged.connect(self._expand_scene_if_needed)
        self.verticalScrollBar().valueChanged.connect(self._expand_scene_if_needed)

    def ensure_scene_contains(self, rect: QRectF) -> None:
        current = self.sceneRect()
        margin = max(2000.0, self.viewport().width() * 2.0, self.viewport().height() * 2.0)
        left = min(current.left(), rect.left() - margin)
        top = min(current.top(), rect.top() - margin)
        right = max(current.right(), rect.right() + margin)
        bottom = max(current.bottom(), rect.bottom() + margin)
        if (left, top, right, bottom) != (
            current.left(),
            current.top(),
            current.right(),
            current.bottom(),
        ):
            self.setSceneRect(QRectF(left, top, right - left, bottom - top))

    def _expand_scene_if_needed(self, _value: int = 0) -> None:
        if self._expanding_scene:
            return
        self._expanding_scene = True
        try:
            visible = self.mapToScene(self.viewport().rect()).boundingRect()
            margin_x = max(1000.0, visible.width() * 2)
            margin_y = max(1000.0, visible.height() * 2)
            self.ensure_scene_contains(
                QRectF(
                    visible.left() - margin_x,
                    visible.top() - margin_y,
                    visible.width() + margin_x * 2,
                    visible.height() + margin_y * 2,
                )
            )
        finally:
            self._expanding_scene = False

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            delta = event.pixelDelta().y()
        if delta == 0:
            event.ignore()
            return

        factor = 1.15 ** (delta / 120)
        self.zoom_by(factor, event.position().toPoint())
        event.accept()

    def zoom_by(self, factor: float, cursor: QPoint | None = None) -> None:
        current_scale = self.transform().m11()
        target_scale = min(3.0, max(0.25, current_scale * factor))
        factor = target_scale / current_scale
        if factor != 1.0:
            if cursor is not None:
                scene_point = self.mapToScene(cursor)
            self.scale(factor, factor)
            if cursor is not None:
                scaled_scene_point = self.mapToScene(cursor)
                offset = scene_point - scaled_scene_point
                self.horizontalScrollBar().setValue(
                    self.horizontalScrollBar().value()
                    + round(offset.x() * target_scale)
                )
                self.verticalScrollBar().setValue(
                    self.verticalScrollBar().value()
                    + round(offset.y() * target_scale)
                )
            self.zoom_changed.emit(target_scale)

    def reset_zoom(self) -> None:
        self.zoom_by(1.0 / self.transform().m11())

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
        self.wires: list[WireItem] = []
        self.pending_link_id: int | None = None
        self._cable_phase = 0.0
        self._quit_requested = False
        self._build_ui()
        self._init_tray()
        self._load_retention()
        self.refresh_canvas()
        self.global_shortcut = None
        if QGuiApplication.platformName().startswith("wayland"):
            try:
                self.global_shortcut = GlobalShortcut(
                    self.toggle_tray_visibility,
                    self._show_warning,
                    self,
                )
            except (OSError, RuntimeError) as error:
                self._show_warning(f"Global shortcut unavailable: {error}")

        self.monitor = ClipboardMonitor(self)
        self.monitor.captured.connect(self._capture_clip)
        self.monitor.warning.connect(self._show_warning)
        self.monitor.start()

        self.expiry_timer = QTimer(self)
        self.expiry_timer.timeout.connect(self._expire_old_clips)
        self.expiry_timer.start(30_000)

        self.cable_timer = QTimer(self)
        self.cable_timer.timeout.connect(self._animate_wires)
        self.cable_timer.start(70)

    def _init_tray(self) -> None:
        icon = QIcon.fromTheme(
            "edit-paste",
            QApplication.style().standardIcon(
                QStyle.StandardPixmap.SP_FileDialogContentsView
            ),
        )
        self.tray_icon = QSystemTrayIcon(icon, self)
        self.tray_icon.setToolTip("Clipboard Space")
        menu = QMenu(self)
        show_action = QAction("Show Clipboard Space", self)
        show_action.triggered.connect(self.show_from_tray)
        menu.addAction(show_action)
        menu.addSeparator()
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self._quit)
        menu.addAction(quit_action)
        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self._tray_activated)
        self.tray_icon.setVisible(True)

    def _tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_from_tray()

    def hide_to_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self._show_warning(
                "The system tray is not available; Clipboard Space stays open."
            )
            return
        self.hide()

    def toggle_tray_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide_to_tray()
        else:
            self.show_from_tray()

    def show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            QTimer.singleShot(0, self._hide_if_minimized)

    def _hide_if_minimized(self) -> None:
        if self.isMinimized():
            self.hide_to_tray()

    def _quit(self) -> None:
        self._quit_requested = True
        self.close()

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
        zoom_out.setObjectName("zoomOut")
        zoom_out.setToolTip("Zoom out")
        zoom_out.clicked.connect(lambda: self.canvas.zoom_by(1 / 1.15))
        toolbar.addWidget(zoom_out)
        zoom_reset = QPushButton("100%")
        zoom_reset.setObjectName("zoomPercentage")
        zoom_reset.setToolTip("Reset zoom")
        zoom_reset.clicked.connect(self.canvas.reset_zoom)
        self.canvas.zoom_changed.connect(
            lambda scale: zoom_reset.setText(f"{scale:.0%}")
        )
        toolbar.addWidget(zoom_reset)
        zoom_in = QPushButton("+")
        zoom_in.setObjectName("zoomIn")
        zoom_in.setToolTip("Zoom in")
        zoom_in.clicked.connect(lambda: self.canvas.zoom_by(1.15))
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
        self.wires.clear()
        for clip in self.store.all():
            card = ClipCard(
                clip,
                self._copy_clip,
                self._toggle_pin,
                self._delete_clip,
                self._move_clip,
                self._resize_clip,
                self._zoom_clip,
                self._color_clip,
                self._start_link,
                self._card_clicked,
                self._move_clip_live,
            )
            self.scene.addItem(card)
            self.cards.append(card)
            self.canvas.ensure_scene_contains(
                QRectF(clip.x, clip.y, clip.width, clip.height)
            )
        self._refresh_wires()
        self._filter_cards(self.search.text() if hasattr(self, "search") else "")
        self.status.setText(f"{len(self.cards)} clips · drag cards to arrange the space")

    def _refresh_wires(self) -> None:
        existing = {
            (wire.first_id, wire.second_id): wire
            for wire in self.wires
        }
        active: dict[tuple[int, int], WireItem] = {}
        cards_by_id = {card.clip.id: card for card in self.cards}
        for first_id, second_id in self.store.links():
            first = cards_by_id.get(first_id)
            second = cards_by_id.get(second_id)
            if first is None or second is None:
                continue
            key = (first_id, second_id)
            wire = existing.pop(key, None)
            if wire is None:
                wire = WireItem(first_id, second_id, self._unlink_clips)
                self.scene.addItem(wire)
            first_rect, second_rect = first.boundingRect(), second.boundingRect()
            first_center = first.mapToScene(first_rect.center())
            second_center = second.mapToScene(second_rect.center())
            direction = 1 if second_center.x() >= first_center.x() else -1
            start = QPointF(
                first_center.x() + direction * first_rect.width() / 2,
                first_center.y(),
            )
            end = QPointF(
                second_center.x() - direction * second_rect.width() / 2,
                second_center.y(),
            )
            wire.update_cable(start, end, self._cable_phase)
            active[key] = wire
        for wire in existing.values():
            self.scene.removeItem(wire)
        self.wires = list(active.values())

    def _animate_wires(self) -> None:
        if not self.wires:
            return
        self._cable_phase += 0.14
        self._refresh_wires()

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
        self._refresh_wires()

    def _move_clip_live(self, card: ClipCard, x: float, y: float) -> None:
        self.canvas.ensure_scene_contains(
            QRectF(x, y, card.clip.width, card.clip.height)
        )
        self._refresh_wires()

    def _resize_clip(self, clip: Clip, width: float, height: float) -> None:
        self.store.set_appearance(clip.id, width=width, height=height)
        self.canvas.ensure_scene_contains(QRectF(clip.x, clip.y, width, height))
        self._refresh_wires()

    def _zoom_clip(self, clip: Clip, zoom: float) -> None:
        self.store.set_appearance(clip.id, zoom=zoom)

    def _color_clip(self, clip: Clip) -> None:
        color = QColorDialog.getColor(QColor(clip.color), self, "Choose clip color")
        if not color.isValid():
            return
        self.store.set_appearance(clip.id, color=color.name())
        card = next((card for card in self.cards if card.clip.id == clip.id), None)
        if card is not None:
            card.clip = replace(card.clip, color=color.name())
            card.update()

    def _start_link(self, clip: Clip) -> None:
        if self.pending_link_id == clip.id:
            self.pending_link_id = None
            self.status.setText("Link cancelled.")
        else:
            self.pending_link_id = clip.id
            self.status.setText("Link selected · click another clip to connect")

    def _card_clicked(self, clip: Clip) -> bool:
        if self.pending_link_id is None:
            return False
        if self.pending_link_id == clip.id:
            self.pending_link_id = None
            self.status.setText("Link cancelled.")
            return True
        created = self.store.link(self.pending_link_id, clip.id)
        self.pending_link_id = None
        self._refresh_wires()
        self.status.setText(
            "Clips connected." if created else "Those clips are already connected."
        )
        return True

    def _unlink_clips(self, first_id: int, second_id: int) -> None:
        self.store.unlink(first_id, second_id)
        QTimer.singleShot(0, self._refresh_wires)
        self.status.setText("Clip link removed.")

    def _expire_old_clips(self) -> None:
        if self.store.prune_expired():
            self.refresh_canvas()

    def _show_warning(self, message: str) -> None:
        self.status.setText(message)

    def closeEvent(self, event) -> None:
        if not self._quit_requested and QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()
            event.ignore()
            return
        self._quit_requested = True
        self.tray_icon.hide()
        self.cable_timer.stop()
        if self.global_shortcut is not None:
            self.global_shortcut.stop()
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
