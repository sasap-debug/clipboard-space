#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ENTRY_TEMPLATE = ROOT / "data" / "clipboard-space.desktop"
ICON_SOURCE = ROOT / "data" / "clipboard-space.svg"


def find_executable(explicit_path: str | None) -> Path:
    if explicit_path:
        executable = Path(explicit_path).expanduser().resolve()
    else:
        candidates = []
        if sys.prefix != sys.base_prefix:
            candidates.append(Path(sys.prefix) / "bin" / "clipboard-space")
        on_path = shutil.which("clipboard-space")
        if on_path:
            candidates.append(Path(on_path))
        candidates.append(Path.home() / ".local" / "bin" / "clipboard-space")
        executable = next(
            (candidate.resolve() for candidate in candidates if candidate.is_file()),
            None,
        )
        if executable is None:
            raise FileNotFoundError(
                "Could not locate clipboard-space. Install it first or pass "
                "--executable /absolute/path/to/clipboard-space."
            )

    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise FileNotFoundError(f"Not an executable file: {executable}")
    return executable


def desktop_quote(value: str) -> str:
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("`", "\\`")
        .replace("$", "\\$")
    )
    return f'"{escaped}"'


def install(executable: Path, data_home: Path) -> Path:
    template = ENTRY_TEMPLATE.read_text(encoding="utf-8")
    lines = template.splitlines()
    for index, line in enumerate(lines):
        if line.startswith("Exec="):
            lines[index] = f"Exec={desktop_quote(str(executable))}"
            break
    else:
        raise ValueError(f"No Exec= entry found in {ENTRY_TEMPLATE}")

    applications_dir = data_home / "applications"
    applications_dir.mkdir(parents=True, exist_ok=True)
    entry_path = applications_dir / "clipboard-space.desktop"
    entry_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    icon_dir = data_home / "icons" / "hicolor" / "scalable" / "apps"
    icon_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ICON_SOURCE, icon_dir / "clipboard-space.svg")
    return entry_path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Install a desktop entry using Clipboard Space's absolute executable path."
    )
    parser.add_argument(
        "--executable",
        help="Path to the clipboard-space executable (detected automatically if omitted).",
    )
    args = parser.parse_args()

    executable = find_executable(args.executable)
    data_home = Path(
        os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")
    )
    entry_path = install(executable, data_home)
    print(f"Installed desktop entry: {entry_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
