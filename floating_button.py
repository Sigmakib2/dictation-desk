#!/usr/bin/env python3
"""Dictation Desk's always-on-top control for GNOME with XWayland."""

import fcntl
import os
from pathlib import Path
import subprocess
import sys
import time

import gi

from gemini_flow import APP, active_phase, notify, runtime_dir

os.environ["GDK_BACKEND"] = "x11"
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk


STATES = {
    "idle": ("Dictate", "audio-input-microphone-symbolic"),
    "starting": ("Starting…", "audio-input-microphone-symbolic"),
    "setup": ("Set up provider", "dialog-password-symbolic"),
    "listening": ("Listening…", "media-playback-stop-symbolic"),
    "transcribing": ("Transcribing…", "content-loading-symbolic"),
}

CSS = b"""
window { background-color: transparent; }
#panel { background-color: #1f2329; border: 1px solid #525965; border-radius: 14px; padding: 4px; }
button { color: #f4f6fa; background: transparent; box-shadow: none; border: 0; border-radius: 9px; }
button:hover { background: #343b46; }
button#dictate { background: #344666; font-weight: bold; padding: 4px 12px; }
button#dictate:hover { background: #415880; }
button#dictate.listening { background: #a12f42; }
button#dictate.listening:hover { background: #b83b50; }
button:disabled { opacity: 0.75; }
#grip { color: #b7bfcd; padding: 0 4px; }
"""


class FloatingButton(Gtk.Window):
    def __init__(self):
        super().__init__(title=APP)
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)

        style = Gtk.CssProvider()
        style.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        panel = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        panel.set_name("panel")
        self.add(panel)

        grip = Gtk.EventBox()
        grip.set_tooltip_text(f"Drag to move {APP}")
        grip.set_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        grip.connect("button-press-event", self.drag)
        grip_icon = Gtk.Image.new_from_icon_name("list-drag-handle-symbolic", Gtk.IconSize.BUTTON)
        grip_icon.set_name("grip")
        grip.add(grip_icon)
        panel.pack_start(grip, False, False, 0)

        self.button = Gtk.Button()
        self.button.set_name("dictate")
        self.button.set_size_request(132, 34)
        self.button.set_always_show_image(True)
        self.icon = Gtk.Image()
        self.button.set_image(self.icon)
        self.button.connect("clicked", lambda _button: self.run_worker())
        panel.pack_start(self.button, True, True, 0)

        history = Gtk.Button.new_from_icon_name("document-open-recent-symbolic", Gtk.IconSize.BUTTON)
        history.set_tooltip_text("Recording history")
        history.connect("clicked", self.open_history)
        panel.pack_start(history, False, False, 0)

        self.close_button = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.BUTTON)
        self.close_button.set_tooltip_text(f"Close {APP}")
        self.close_button.connect("clicked", lambda _button: self.destroy())
        panel.pack_end(self.close_button, False, False, 0)

        self.phase = ""
        self.pending_until = 0
        self.update_state()
        GLib.timeout_add(100, self.update_state)
        self.connect("destroy", Gtk.main_quit)
        self.show_all()

        display = self.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        workarea = monitor.get_workarea()
        width, height = self.get_size()
        self.move(workarea.x + workarea.width - width - 24, workarea.y + workarea.height - height - 24)

    def drag(self, _grip, event):
        if event.button == 1:
            self.begin_move_drag(event.button, int(event.x_root), int(event.y_root), event.time)
            return True
        return False

    def open_history(self, _button):
        try:
            launcher = Gio.DesktopAppInfo.new("io.geminiflow.Desktop.desktop")
            if launcher:
                launcher.launch([], None)
            else:
                Gio.Subprocess.new(
                    [sys.executable, "-B", str(Path(__file__).with_name("history_app.py"))],
                    Gio.SubprocessFlags.NONE,
                )
        except GLib.Error as error:
            notify(f"Could not open history: {error.message}")

    def run_worker(self):
        try:
            worker = subprocess.Popen(
                [sys.executable, str(Path(__file__).with_name("gemini_flow.py"))],
            )
        except OSError as error:
            notify(f"Could not start {APP}: {error}")
            return
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, worker.pid, self.reap_worker, worker)
        self.pending_until = time.monotonic() + 0.6
        self.update_state()

    @staticmethod
    def reap_worker(_pid, status, worker):
        worker.returncode = os.waitstatus_to_exitcode(status)

    def update_state(self):
        phase = active_phase()
        if phase not in STATES:
            phase = "idle"
        if phase != self.phase:
            self.pending_until = 0
            self.phase = phase
            label, icon = STATES[phase]
            self.button.set_label(label)
            self.icon.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
            self.button.set_tooltip_text("Click to stop recording" if phase == "listening" else None)
            style = self.button.get_style_context()
            if phase == "listening":
                style.add_class("listening")
            else:
                style.remove_class("listening")
        ready = time.monotonic() >= self.pending_until
        self.button.set_sensitive(ready and phase in ("idle", "listening"))
        self.close_button.set_sensitive(ready and phase == "idle")
        return GLib.SOURCE_CONTINUE


if __name__ == "__main__":
    directory = runtime_dir()
    directory.mkdir(mode=0o700, exist_ok=True)
    with (directory / "floating-button.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit(0)
        button = FloatingButton()
        Gtk.main()
