import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGraphicsItem,
    QGraphicsScene,
    QPushButton,
    QSystemTrayIcon,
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

    def test_canvas_expands_to_include_items_beyond_initial_bounds(self) -> None:
        initial = self.canvas.sceneRect()

        self.canvas.ensure_scene_contains(QRectF(1_000_000, -2_000_000, 260, 184))

        expanded = self.canvas.sceneRect()
        self.assertGreater(expanded.right(), initial.right())
        self.assertLess(expanded.top(), initial.top())
        self.assertTrue(expanded.contains(QRectF(1_000_000, -2_000_000, 260, 184)))

    def test_panning_into_a_boundary_expands_the_canvas(self) -> None:
        initial = self.canvas.sceneRect()

        self.canvas.horizontalScrollBar().setValue(
            self.canvas.horizontalScrollBar().maximum()
        )
        self.canvas.verticalScrollBar().setValue(
            self.canvas.verticalScrollBar().maximum()
        )
        self.app.processEvents()

        expanded = self.canvas.sceneRect()
        self.assertGreater(expanded.right(), initial.right())
        self.assertGreater(expanded.bottom(), initial.bottom())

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

    def test_shortcut_toggles_window_to_and_from_tray(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(
                os.environ,
                {
                    "XDG_DATA_HOME": str(Path(temp_dir) / "data"),
                    "XDG_CONFIG_HOME": str(Path(temp_dir) / "config"),
                },
            ), patch.object(
                QSystemTrayIcon, "isSystemTrayAvailable", return_value=True
            ):
                window = MainWindow()
                try:
                    window.show()
                    self.app.processEvents()

                    window.toggle_tray_visibility()
                    self.assertFalse(window.isVisible())

                    window.toggle_tray_visibility()
                    self.assertTrue(window.isVisible())
                finally:
                    window._quit()
                    self.app.processEvents()

    def test_close_hides_window_until_tray_quit_action(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(
                os.environ,
                {
                    "XDG_DATA_HOME": str(Path(temp_dir) / "data"),
                    "XDG_CONFIG_HOME": str(Path(temp_dir) / "config"),
                },
            ), patch.object(
                QSystemTrayIcon, "isSystemTrayAvailable", return_value=True
            ):
                window = MainWindow()
                try:
                    window.show()
                    self.app.processEvents()

                    window.close()
                    self.assertFalse(window.isVisible())
                    self.assertFalse(window._quit_requested)

                    window.show_from_tray()
                    self.assertTrue(window.isVisible())
                finally:
                    window._quit()
                    self.app.processEvents()

    def test_minimize_hides_window_to_tray(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(
                os.environ,
                {
                    "XDG_DATA_HOME": str(Path(temp_dir) / "data"),
                    "XDG_CONFIG_HOME": str(Path(temp_dir) / "config"),
                },
            ), patch.object(
                QSystemTrayIcon, "isSystemTrayAvailable", return_value=True
            ):
                window = MainWindow()
                try:
                    window.show()
                    self.app.processEvents()

                    window.showMinimized()
                    self.app.processEvents()

                    self.assertFalse(window.isVisible())
                finally:
                    window._quit()
                    self.app.processEvents()

    def test_linked_cable_tracks_and_jiggles_when_a_card_moves(self) -> None:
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
                    first = window.store.add("first", "clipboard")
                    second = window.store.add("second", "clipboard")
                    window.store.link(first.id, second.id)
                    window.refresh_canvas()
                    wire = window.wires[0]
                    card = next(card for card in window.cards if card.clip.id == first.id)

                    start_path = wire.path()
                    start_point = start_path.pointAtPercent(0.5)
                    start = window.canvas.mapFromScene(
                        card.mapToScene(QPointF(120, 80))
                    )
                    end = start + QPoint(120, 70)
                    QTest.mousePress(
                        window.canvas.viewport(),
                        Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier,
                        start,
                    )
                    QTest.mouseMove(window.canvas.viewport(), end, 100)
                    self.app.processEvents()
                    moved_path = wire.path()
                    moved_point = moved_path.pointAtPercent(0.5)

                    QTest.mouseRelease(
                        window.canvas.viewport(),
                        Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier,
                        end,
                    )
                    self.app.processEvents()

                    self.assertNotEqual(moved_point, start_point)
                    self.assertNotEqual(card.pos(), QPointF(0, 0))
                    self.assertGreater(
                        moved_path.elementAt(1).y,
                        moved_path.pointAtPercent(0).y(),
                    )
                    window._animate_wires()
                    self.assertNotEqual(
                        wire.path().elementAt(1).y,
                        moved_path.elementAt(1).y,
                    )
                finally:
                    window.close()
                    self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
