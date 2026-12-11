import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGraphicsItem,
    QGraphicsScene,
    QPushButton,
)

from clipboard_space.app import ClipboardCanvas, MainWindow


class ClipboardCanvasWheelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.scene = QGraphicsScene()
        self.canvas = ClipboardCanvas(self.scene)
        self.canvas.resize(640, 480)
        self.canvas.show()
        self.app.processEvents()

    def tearDown(self) -> None:
        self.canvas.close()
        self.app.processEvents()

    def send_wheel(self, position: QPoint, delta: int) -> None:
        self.send_wheel_to(self.canvas, position, delta)

    def send_wheel_to(
        self, canvas: ClipboardCanvas, position: QPoint, delta: int
    ) -> None:
        global_position = canvas.viewport().mapToGlobal(position)
        event = QWheelEvent(
            QPointF(position),
            QPointF(global_position),
            QPoint(),
            QPoint(0, delta),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.ScrollUpdate,
            False,
        )
        self.app.sendEvent(canvas.viewport(), event)

    def test_wheel_zooms_in_and_out_without_control(self) -> None:
        self.send_wheel(QPoint(180, 130), 120)
        self.assertAlmostEqual(self.canvas.transform().m11(), 1.15)

        self.send_wheel(QPoint(180, 130), -120)
        self.assertAlmostEqual(self.canvas.transform().m11(), 1.0)

    def test_wheel_keeps_the_hovered_canvas_point_fixed(self) -> None:
        cursor = QPoint(420, 270)
        scene_point_before = self.canvas.mapToScene(cursor)

        self.send_wheel(cursor, 120)

        scene_point_after = self.canvas.mapToScene(cursor)
        self.assertLess((scene_point_after - scene_point_before).manhattanLength(), 2)

    def test_primary_drag_on_empty_space_pans_without_selecting(self) -> None:
        item = self.scene.addRect(-20, -20, 40, 40)
        item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        start = QPoint(350, 260)
        end = QPoint(410, 300)
        before = (
            self.canvas.horizontalScrollBar().value(),
            self.canvas.verticalScrollBar().value(),
        )

        QTest.mousePress(
            self.canvas.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            start,
        )
        QTest.mouseMove(self.canvas.viewport(), end, 100)
        QTest.mouseRelease(
            self.canvas.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            end,
        )
        self.app.processEvents()

        after = (
            self.canvas.horizontalScrollBar().value(),
            self.canvas.verticalScrollBar().value(),
        )
        self.assertNotEqual(after, before)
        self.assertFalse(item.isSelected())

    def test_main_window_percentage_tracks_wheel_and_toolbar_zoom(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(
                os.environ,
                {
                    "XDG_DATA_HOME": str(Path(temp_dir) / "data"),
                    "XDG_CONFIG_HOME": str(Path(temp_dir) / "config"),
                },
            ):
                window = MainWindow()
                try:
                    window.show()
                    self.app.processEvents()
                    percentage = window.findChild(QPushButton, "zoomPercentage")

                    self.send_wheel_to(window.canvas, QPoint(240, 180), 120)
                    self.assertEqual(percentage.text(), "115%")

                    window.findChild(QPushButton, "zoomIn").click()
                    self.assertEqual(percentage.text(), "132%")

                    percentage.click()
                    self.assertEqual(percentage.text(), "100%")
                finally:
                    window.close()
                    self.app.processEvents()

    def test_indefinite_retention_keeps_unpinned_clips(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(
                os.environ,
                {
                    "XDG_DATA_HOME": str(Path(temp_dir) / "data"),
                    "XDG_CONFIG_HOME": str(Path(temp_dir) / "config"),
                },
            ):
                window = MainWindow()
                try:
                    retention = window.findChild(QComboBox)
                    indefinite_index = retention.findText("Indefinitely")
                    self.assertGreaterEqual(indefinite_index, 0)
                    retention.setCurrentIndex(indefinite_index)

                    clip = window.store.add("keep this", "clipboard")

                    self.assertIsNone(clip.expires_at)
                    self.assertEqual(window.store.prune_expired(now=clip.last_used + 10**9), 0)
                    self.assertIsNotNone(window.store.get_by_content("keep this"))
                    self.assertEqual(
                        window.settings.value("retention_seconds"), "never"
                    )
                finally:
                    window.close()
                    self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
