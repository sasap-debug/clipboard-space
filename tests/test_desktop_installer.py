import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "scripts" / "install_desktop_entry.py"


class DesktopInstallerTests(unittest.TestCase):
    def test_installs_entry_with_absolute_executable_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            executable = temp_path / "app bin" / "clipboard-space"
            executable.parent.mkdir()
            executable.write_text("#!/bin/sh\n", encoding="utf-8")
            executable.chmod(0o755)
            env = os.environ | {"XDG_DATA_HOME": str(temp_path / "data")}

            result = subprocess.run(
                [
                    sys.executable,
                    str(INSTALLER),
                    "--executable",
                    str(executable),
                ],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )

            entry = (
                temp_path
                / "data"
                / "applications"
                / "clipboard-space.desktop"
            ).read_text(encoding="utf-8")
            icon = (
                temp_path
                / "data"
                / "icons"
                / "hicolor"
                / "scalable"
                / "apps"
                / "clipboard-space.svg"
            )
            self.assertIn(f'Exec="{executable}"', entry)
            self.assertIn("Icon=clipboard-space", entry)
            self.assertNotIn("Exec=clipboard-space", entry)
            self.assertEqual(icon.read_bytes(), (ROOT / "data" / "clipboard-space.svg").read_bytes())
            self.assertIn("Installed desktop entry:", result.stdout)


if __name__ == "__main__":
    unittest.main()
