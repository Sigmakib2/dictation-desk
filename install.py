#!/usr/bin/env python3
"""Register Dictation Desk in the current user's GNOME session."""

import json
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
    background = str(SOURCE / "push_to_talk.py")
    write_install_file(data_home / "applications" / f"{APP_ID}.desktop", f"""[Desktop Entry]
Type=Application
Name=Dictation Desk
Comment=Dictate with a push-to-talk shortcut and browse your transcripts
Exec={PYTHON} -B {desktop_argument(history)}
Icon=audio-input-microphone
Terminal=false
Categories=AudioVideo;Audio;
Keywords=Dictation;Speech-to-text;Voice typing;Transcription;
DBusActivatable=true
""")
    write_install_file(data_home / "dbus-1" / "services" / f"{APP_ID}.service", f"""[D-BUS Service]
Name={APP_ID}
Exec={shlex.join((PYTHON, "-B", history, "--gapplication-service"))}
""")
    unit_path = json.dumps(background.replace("%", "%%"), ensure_ascii=False)
    write_install_file(config_home / "systemd" / "user" / UNIT, f"""[Unit]
Description=Dictation Desk push-to-talk shortcut
PartOf=graphical-session.target

[Service]
ExecStart=:{PYTHON} -B {unit_path}
Restart=on-failure
RestartSec=2

[Install]
WantedBy=graphical-session.target
""")
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", UNIT], check=True)
    print("Dictation Desk is available in the GNOME app launcher.")


if __name__ == "__main__":
    main()
