# Clipboard Space

A desktop clipboard manager for Wayland that lays text clips out in an
expandable, zoomable, draggable 2D workspace. Pin the items you want to keep;
let the rest expire.

<img width="2083" height="1444" alt="image" src="https://github.com/user-attachments/assets/18472173-21c0-4848-a6ff-c626ebe3f140" />


## Features

- Captures text from the regular clipboard and the Wayland primary selection.
- Waits for a primary selection to settle before saving it, avoiding a trail of
  partial selections while text is being highlighted.
- Keeps pinned clips indefinitely and lets you choose a retention period for
  unpinned clips, including keeping them indefinitely.
- Search clips, copy them back to the clipboard, drag them around the canvas,
  and zoom in or out.
- Adjust each card's text zoom and color, resize cards to fit their contents,
  and connect related clips with removable, animated sagging cables.
- Stores clips, appearance, positions, and links locally in SQLite.

Clipboard Space currently handles text clips. It does not upload clipboard
contents or use a remote service.

## Requirements

- Linux running a Wayland compositor
- Python 3.10+
- `wl-clipboard` (`wl-paste` and `wl-copy`)

## Install and run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/clipboard-space
```

To add it to the KDE application launcher, install the desktop entry with the
virtual environment's absolute executable path:

```sh
.venv/bin/python scripts/install_desktop_entry.py --executable .venv/bin/clipboard-space
```

If installed with pipx, use:

```sh
pipx install .
python3 scripts/install_desktop_entry.py --executable ~/.local/bin/clipboard-space
```

The installer writes an absolute executable path into the desktop entry,
because KDE launchers may not inherit the terminal's `PATH`; it also installs
the application icon. The app needs access to the Wayland session and
`wl-paste`/`wl-copy` in `PATH`.

On KDE Wayland, press **Ctrl+Alt+H** to hide Clipboard Space to the system
tray. Minimizing or closing the window also sends it to the tray; click the tray
icon or choose **Show Clipboard Space** to restore it. Choose **Quit** from the
tray menu to exit. Change the shortcut in
**System Settings → Shortcuts → Global Shortcuts**; pressing it again toggles
the app back open.

## Using the workspace

- Click **Copy** on a card to put its text on the clipboard.
- Click **Pin** to keep a clip beyond the retention period.
- Drag cards to arrange them across the expandable workspace, or drag empty
  space to pan. Linked cables follow cards as you move them. Scroll the mouse
  wheel to zoom around the pointer, or use the toolbar zoom controls.
- Use the `−`/`+` controls on each card to change its text size, click its
  color dot to choose a background, or drag the lower-right corner to resize.
- Click **Link** on one card and then click another card to connect them.
  Click a wire to remove it.
- Search filters the visible cards. Choose a retention period in the toolbar;
  it applies to new and refreshed unpinned clips. Select **Indefinitely** to
  stop expiring unpinned clips.

The default retention is 24 hours. Clips are saved under
`~/.local/share/clipboard-space/clips.sqlite3`.

To hide Titlebar and frame in KDE, you can try System Settings → Window Management → Window Rules and set its titlebar/frame.

## Development

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m unittest discover -s tests
```
