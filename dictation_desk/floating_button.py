#!/usr/bin/env python3
"""Dictation Desk's always-on-top control for GNOME with XWayland."""

import fcntl
import os
from pathlib import Path
import shlex
import sqlite3
import subprocess
import sys
from threading import Thread
import time

import gi

from .core_sounds import play, set_sound_enabled, sound_enabled
from .gemini_flow import APP, active_phase, notify, recently_copied, runtime_dir

os.environ["GDK_BACKEND"] = "x11"
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GioUnix, GLib, Gtk

from .mic_mascot import CoreMascot
from .recording_history import get_transcript
from .transcript_bubble import TranscriptBubble


ROOT = Path(__file__).resolve().parents[1]
STATES = {
    "idle": ("Start recording", None),
    "starting": ("Starting…", "content-loading-symbolic"),
    "setup": ("Set up provider", "dialog-password-symbolic"),
    "listening": ("Stop recording", "media-playback-stop-symbolic"),
    "transcribing": ("Transcribing…", "content-loading-symbolic"),
}

CSS = b"""
window, eventbox { background-color: transparent; }
.core-control {
    color: #f4f6fa; background: transparent; box-shadow: none; border: 0;
    border-radius: 18px; padding: 7px; -gtk-icon-shadow: 0 1px 3px #111329;
}
.core-control:hover { background-color: alpha(#1e2440, 0.85); }
.core-control.listening { color: #ff91a7; }
.core-control:disabled { opacity: 0.7; }
#transcript-bubble {
    background-color: #1d223d; color: #f4f6ff; border: 1px solid #565b82;
    border-radius: 12px; padding: 9px 11px;
}
#transcript-title { color: #f4f6ff; font-weight: bold; }
#transcript-preview { color: #c7cbe4; }
.bubble-dismiss, .bubble-copy {
    color: #f4f6ff; background: transparent; border: 0; box-shadow: none; border-radius: 7px;
}
.bubble-dismiss { padding: 3px; }
.bubble-dismiss:hover { background: #343a5a; }
.bubble-copy { background: #3b4879; padding: 4px 10px; }
.bubble-copy:hover { background: #4c5b92; }
"""


def waveform_icon():
    size = 20
    pixels = bytearray(size * size * 4)
    for center, height in zip((2, 6, 10, 14, 18), (6, 11, 17, 11, 6)):
        top = (size - height) // 2
        for y in range(top, top + height):
            for x in (center - 1, center):
                offset = (y * size + x) * 4
                pixels[offset:offset + 4] = bytes((165, 246, 255, 255))
    return GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(bytes(pixels)), GdkPixbuf.Colorspace.RGB, True, 8, size, size, size * 4,
    )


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
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(panel)
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9, halign=Gtk.Align.CENTER)
        self.core_press = None
        self.core = Gtk.EventBox()
        self.core.set_tooltip_text("Drag Core to move it")
        self.core.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.POINTER_MOTION_MASK,
        )
        self.core.connect("realize", self.set_grab_cursor)
        self.core.connect("button-press-event", self.core_pressed)
        self.core.connect("motion-notify-event", self.core_moved)
        self.core.connect("button-release-event", self.core_released)
        self.mascot = CoreMascot()
        self.core.add(self.mascot)
        panel.pack_start(self.core, False, False, 0)
        panel.pack_start(controls, False, False, 0)

        self.button = Gtk.Button()
        self.button.set_focus_on_click(False)
        self.button.get_style_context().add_class("core-control")
        self.button.set_size_request(38, 38)
        self.waveform = waveform_icon()
        self.icon = Gtk.Image()
        self.button.add(self.icon)
        self.button.connect("clicked", lambda _button: self.run_worker())
        controls.pack_start(self.button, False, False, 0)

        history = Gtk.Button.new_from_icon_name("view-grid-symbolic", Gtk.IconSize.BUTTON)
        history.get_style_context().add_class("core-control")
        history.set_size_request(38, 38)
        history.set_tooltip_text("Open Dictation Desk")
        history.get_accessible().set_name("Open Dictation Desk")
        history.connect("clicked", self.open_history)
        controls.pack_start(history, False, False, 0)
        self.core_menu = Gtk.Menu()
        self.sound_item = Gtk.CheckMenuItem(label="Sound effects")
        self.sound_item.set_active(sound_enabled())
        self.sound_item.connect("toggled", self.toggle_sounds)
        self.core_menu.append(self.sound_item)
        self.hide_item = Gtk.MenuItem(label="Hide Core")
        self.hide_item.connect("activate", lambda _item: self.destroy())
        self.core_menu.append(self.hide_item)
        self.core_menu.show_all()

        self.transcript_marker = runtime_dir() / "last-transcript"
        self.last_seen_transcript = self.transcript_revision()
        self.bubble = TranscriptBubble(self)
        self.connect("configure-event", self.move_bubble)
        self.connect("destroy", lambda _window: self.bubble.destroy())
        self.phase = ""
        self.pending_until = 0
        self.update_state()
        timer = GLib.timeout_add(100, self.update_state)
        self.connect("destroy", lambda _window: GLib.source_remove(timer))
        self.connect("destroy", Gtk.main_quit)
        self.show_all()

        display = self.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        workarea = monitor.get_workarea()
        width, height = self.get_size()
        self.move(workarea.x + workarea.width - width - 24, workarea.y + workarea.height - height - 24)

    def set_grab_cursor(self, widget):
        widget.get_window().set_cursor(Gdk.Cursor.new_from_name(self.get_display(), "grab"))

    def core_pressed(self, _widget, event):
        if event.button == 1:
            self.core_press = int(event.x_root), int(event.y_root)
            return True
        if event.button == 3:
            self.hide_item.set_sensitive(self.phase == "idle")
            self.core_menu.popup_at_pointer(event)
            return True
        return False

    def core_moved(self, widget, event):
        if self.core_press is None or not event.state & Gdk.ModifierType.BUTTON1_MASK:
            return False
        x, y = int(event.x_root), int(event.y_root)
        if widget.drag_check_threshold(*self.core_press, x, y):
            self.core_press = None
            self.begin_move_drag(1, x, y, event.time)
        return True

    def core_released(self, _widget, event):
        if event.button != 1 or self.core_press is None:
            return False
        self.core_press = None
        if self.phase == "idle" and self.mascot.reaction_step is None and self.sound_item.get_active():
            Thread(target=play, args=("tap",), daemon=True).start()
        self.mascot.react()
        return True

    def toggle_sounds(self, item):
        try:
            set_sound_enabled(item.get_active())
        except OSError:
            notify("Could not save Core’s sound setting.")

    def transcript_revision(self):
        try:
            marker = self.transcript_marker.stat()
            return marker.st_ino, marker.st_mtime_ns
        except OSError:
            return None

    def show_new_transcript(self):
        revision = self.transcript_revision()
        if revision is None or revision == self.last_seen_transcript:
            return
        try:
            text = get_transcript(self.transcript_marker.read_text())
        except (OSError, sqlite3.Error):
            return
        self.last_seen_transcript = revision
        if text:
            self.bubble.show_transcript(text)

    def move_bubble(self, *_args):
        if self.bubble.get_visible():
            self.bubble.reposition()
        return Gdk.EVENT_PROPAGATE

    def open_history(self, _button):
        try:
            launcher = GioUnix.DesktopAppInfo.new("io.geminiflow.Desktop.desktop")
            if launcher is None:
                command = [sys.executable, "-B", str(ROOT / "history_app.py")]
                launcher = Gio.AppInfo.create_from_commandline(
                    shlex.join(command), APP, Gio.AppInfoCreateFlags.SUPPORTS_STARTUP_NOTIFICATION,
                )
            context = self.get_display().get_app_launch_context()
            context.set_timestamp(Gtk.get_current_event_time())
            if not launcher.launch([], context):
                notify("Could not open Dictation Desk.")
        except GLib.Error as error:
            notify(f"Could not open Dictation Desk. {error.message}")

    def run_worker(self):
        command = [sys.executable, "-B", str(ROOT / "gemini_flow.py"), "toggle", "--auto-paste"]
        if self.sound_item.get_active():
            command.append("--sound-effects")
        try:
            worker = subprocess.Popen(command)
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
            if phase in ("starting", "listening"):
                self.bubble.hide()
            action, icon = STATES[phase]
            if icon:
                self.icon.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
            else:
                self.icon.set_from_pixbuf(self.waveform)
            self.button.set_tooltip_text(action)
            self.button.get_accessible().set_name(f"Core · {action}")
            style = self.button.get_style_context()
            if phase == "listening":
                style.add_class("listening")
            else:
                style.remove_class("listening")
        self.mascot.set_phase("done" if phase == "idle" and recently_copied() else phase)
        if phase == "idle":
            self.show_new_transcript()
        ready = time.monotonic() >= self.pending_until
        self.button.set_sensitive(ready and phase in ("idle", "listening"))
        return GLib.SOURCE_CONTINUE


def main():
    directory = runtime_dir()
    directory.mkdir(mode=0o700, exist_ok=True)
    with (directory / "floating-button.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        button = FloatingButton()
        Gtk.main()


if __name__ == "__main__":
    main()
