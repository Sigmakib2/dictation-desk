#!/usr/bin/env python3
"""Register Dictation Desk in the current user's GNOME session."""

import os
from pathlib import Path
import re
import shlex
import subprocess


APP_ID = "io.geminiflow.Desktop"
UNIT = "dictation-desk-shortcut.service"
SOURCE = Path(__file__).resolve().parent
PYTHON = "/usr/bin/python3"


def desktop_argument(value):
    # Desktop Entry string escaping is applied before Exec argument parsing.
    escaped = re.sub(r'([\\`"$])', r'\\\1', value.replace("%", "%%"))
    return '"' + escaped.replace("\\", "\\\\") + '"'


def write_install_file(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def main():
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    history = str(SOURCE / "history_app.py")
    if (config_home / "systemd" / "user" / UNIT).is_file():
        subprocess.run(["systemctl", "--user", "disable", "--now", UNIT], check=True)
    from dictation_desk.shortcut_settings import remove_installed_shortcut
    from dictation_desk.mic_mascot import GdkPixbuf, frame

    remove_installed_shortcut(APP_ID)
    icon_path = data_home / "icons" / "hicolor" / "128x128" / "apps" / f"{APP_ID}.png"
    icon_path.parent.mkdir(parents=True, exist_ok=True)
    sprite = frame("idle", 0)
    icon = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 128, 128)
    icon.fill(0)
    size = sprite.get_width()
    margin = (128 - size) // 2
    sprite.copy_area(0, 0, size, size, icon, margin, margin)
    icon.savev(str(icon_path), "png", [], [])
    write_install_file(data_home / "applications" / f"{APP_ID}.desktop", f"""[Desktop Entry]
Type=Application
Name=Dictation Desk
Comment=Dictate with a floating microphone and browse your transcripts
Exec={PYTHON} -B {desktop_argument(history)}
Icon={APP_ID}
Terminal=false
Categories=AudioVideo;Audio;
Keywords=Dictation;Speech-to-text;Voice typing;Transcription;
DBusActivatable=true
""")
    write_install_file(data_home / "dbus-1" / "services" / f"{APP_ID}.service", f"""[D-BUS Service]
Name={APP_ID}
Exec={shlex.join((PYTHON, "-B", history, "--gapplication-service"))}
""")
    print("Dictation Desk is available in the GNOME app launcher.")


if __name__ == "__main__":
    main()
