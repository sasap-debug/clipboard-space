import unittest

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QGraphicsScene

from clipboard_space.app import ClipboardCanvas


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
        global_position = self.canvas.viewport().mapToGlobal(position)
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
        self.app.sendEvent(self.canvas.viewport(), event)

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


if __name__ == "__main__":
    unittest.main()
