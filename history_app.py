#!/usr/bin/env python3
"""Dictation Desk's recordings and transcripts window."""

from datetime import datetime
from pathlib import Path
import sqlite3
import sys

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from dashboard import Dashboard
from gemini_flow import APP, active_phase
from provider_panel import ProviderPanel
from providers import PROVIDERS, active_provider
from recording_history import list_recordings, recordings_dir
from settings_panel import SettingsPanel


APP_ID = "io.geminiflow.Desktop"
DIRECTORY = Path(__file__).resolve().parent
STATUSES = {
    "saved": "Audio saved",
    "transcribed": "Transcribed",
    "failed": "Transcription failed",
    "no_speech": "No speech detected",
}


def date_label(recording):
    return datetime.fromtimestamp(recording.recorded_at).strftime("%b %-d, %Y · %-I:%M %p")


def status_label(recording):
    status = STATUSES[recording.status]
    if recording.duration is not None:
        minutes, seconds = divmod(round(recording.duration), 60)
        status = f"{minutes}:{seconds:02d} · {status}"
    if recording.provider in PROVIDERS:
        status += f" · Transcript by {PROVIDERS[recording.provider].name}"
    if not recording.available:
        status += " · Audio file missing"
    return status


def label(text="", *, style=None):
    widget = Gtk.Label(label=text, xalign=0)
    if style:
        widget.get_style_context().add_class(style)
    return widget


class HistoryWindow(Gtk.ApplicationWindow):
    def __init__(self, application):
        super().__init__(application=application, title=APP)
        self.set_default_size(900, 580)
        self.set_icon_name("audio-input-microphone")
        self.snapshot = None
        self.selected = None
        self.retry_worker = None
        self.player = None

        header = Gtk.HeaderBar(title=APP, show_close_button=True)
        self.set_titlebar(header)
        show_button = Gtk.Button(label="Show Dictate")
        show_button.connect("clicked", lambda _button: self.start_script("floating_button.py"))
        header.pack_start(show_button)
        open_folder = Gtk.Button.new_from_icon_name("folder-open-symbolic", Gtk.IconSize.BUTTON)
        open_folder.set_tooltip_text("Open recordings folder")
        open_folder.connect("clicked", self.open_folder)
        header.pack_end(open_folder)
        self.provider_button = Gtk.Button()
        self.provider_button.connect("clicked", lambda _button: self.tabs.set_current_page(1))
        header.pack_end(self.provider_button)

        self.tabs = Gtk.Notebook()
        self.add(self.tabs)
        split = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        split.set_position(305)
        self.tabs.append_page(split, Gtk.Label(label="Recordings"))
        self.providers = ProviderPanel(self)
        self.tabs.append_page(self.providers, Gtk.Label(label="Providers"))
        self.dashboard = Dashboard()
        self.tabs.append_page(self.dashboard, Gtk.Label(label="Dashboard"))
        self.settings = SettingsPanel()
        self.tabs.append_page(self.settings, Gtk.Label(label="Settings"))
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        heading = label("Recordings", style="title")
        heading.set_margin_top(16)
        heading.set_margin_start(16)
        sidebar.pack_start(heading, False, False, 0)
        sidebar_scroll = Gtk.ScrolledWindow()
        sidebar_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sidebar.pack_start(sidebar_scroll, True, True, 0)
        self.recordings = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.recordings.connect("row-selected", self.select_row)
        sidebar_scroll.add(self.recordings)
        split.pack1(sidebar, resize=False, shrink=False)

        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=22)
        split.pack2(details, resize=True, shrink=False)
        self.title = label(style="title")
        self.status = label(style="dim-label")
        details.pack_start(self.title, False, False, 0)
        details.pack_start(self.status, False, False, 0)
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        details.pack_start(actions, False, False, 0)
        self.play = Gtk.Button(label="Play audio")
        self.play.connect("clicked", self.play_audio)
        actions.pack_start(self.play, False, False, 0)
        self.retry = Gtk.Button(label="Transcribe")
        self.retry.connect("clicked", self.retry_recording)
        actions.pack_start(self.retry, False, False, 0)
        self.copy = Gtk.Button(label="Copy transcript")
        self.copy.connect("clicked", self.copy_transcript)
        actions.pack_end(self.copy, False, False, 0)

        details.pack_start(label("Transcript", style="title"), False, False, 0)
        self.transcript = Gtk.TextView(
            editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR,
            left_margin=12, right_margin=12, top_margin=12, bottom_margin=12,
        )
        scroll = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN)
        scroll.add(self.transcript)
        details.pack_start(scroll, True, True, 0)
        self.message = label(style="dim-label")
        self.message.set_line_wrap(True)
        self.message.set_selectable(True)
        details.pack_start(self.message, False, False, 0)

        self.refresh()
        self.refresh_source = GLib.timeout_add(1250, self.refresh)
        self.tabs.connect("switch-page", self.switch_tab)
        self.connect("destroy", self.on_close)
        self.show_all()

    def switch_tab(self, _notebook, page, _number):
        if page == self.providers:
            self.providers.refresh(check_new=True)
        elif page == self.dashboard:
            self.dashboard.refresh()
        elif page == self.settings:
            self.settings.refresh()

    def start_script(self, script, *args):
        try:
            return Gio.Subprocess.new(
                [sys.executable, "-B", str(DIRECTORY / script), *args], Gio.SubprocessFlags.NONE,
            )
        except GLib.Error as error:
            self.message.set_text(error.message)
            return None

    def refresh(self):
        try:
            recordings = list_recordings()
        except (OSError, sqlite3.Error) as error:
            self.message.set_text(f"Could not load recording history. {error}")
            return GLib.SOURCE_CONTINUE
        if self.snapshot != recordings:
            selected_path = self.selected.path if self.selected else None
            selected_row = None
            self.snapshot = recordings
            self.dashboard.set_recordings(recordings)
            for row in self.recordings.get_children():
                self.recordings.remove(row)
            for recording in recordings:
                row = Gtk.ListBoxRow()
                row.recording = recording
                item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=13)
                item.pack_start(label(date_label(recording)), False, False, 0)
                summary = label(status_label(recording), style="dim-label")
                summary.set_line_wrap(True)
                item.pack_start(summary, False, False, 0)
                row.add(item)
                self.recordings.add(row)
                if recording.path == selected_path:
                    selected_row = row
            self.recordings.show_all()
            self.recordings.select_row(selected_row or self.recordings.get_row_at_index(0))
            if not recordings:
                self.select_row(self.recordings, None)
        self.update_actions()
        return GLib.SOURCE_CONTINUE

    def select_row(self, _list, row):
        self.selected = row.recording if row else None
        recording = self.selected
        title = date_label(recording) if recording else "No recordings yet"
        self.title.set_text(title)
        self.status.set_text(status_label(recording) if recording else "")
        self.transcript.get_buffer().set_text((recording.transcript or "") if recording else "")
        if recording:
            self.message.set_text(recording.detail or ("" if recording.transcript else "No transcript saved for this recording."))
        else:
            self.message.set_text("Use the floating Dictate button to make your first recording.")
        self.update_actions()

    def update_actions(self):
        recording = self.selected
        audio_ready = bool(recording and recording.available)
        self.play.set_sensitive(audio_ready or self.player is not None)
        self.copy.set_sensitive(bool(recording and recording.transcript))
        idle = active_phase() == "idle" and self.retry_worker is None
        self.retry.set_sensitive(audio_ready and idle)
        self.provider_button.set_label(f"Provider · {PROVIDERS[active_provider()].name}")
        self.retry.set_label("Retry transcription" if recording and recording.status != "saved" else "Transcribe")
        self.settings.update_status()

    def retry_recording(self, _button):
        self.retry_worker = self.start_script("gemini_flow.py", "retry", str(self.selected.path))
        if self.retry_worker:
            self.message.set_text(f"Transcribing with {PROVIDERS[active_provider()].name}…")
            self.retry_worker.wait_async(None, self.retry_finished)
            self.update_actions()

    def retry_finished(self, worker, result):
        worker.wait_finish(result)
        self.retry_worker = None
        self.refresh()
        if worker.get_successful():
            self.select_row(self.recordings, self.recordings.get_selected_row())
        elif self.selected and not self.selected.detail:
            self.message.set_text("Transcription could not finish. The audio is available for another attempt.")

    def copy_transcript(self, _button):
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(self.selected.transcript, -1)
        self.message.set_text("Transcript copied.")

    def play_audio(self, _button):
        if self.player:
            self.player.force_exit()
            return
        try:
            self.player = Gio.Subprocess.new(["pw-play", str(self.selected.path)], Gio.SubprocessFlags.NONE)
            self.player.wait_async(None, self.play_finished)
            self.play.set_label("Stop audio")
        except GLib.Error as error:
            self.message.set_text(f"Could not play audio. {error.message}")

    def play_finished(self, player, result):
        player.wait_finish(result)
        self.player = None
        self.play.set_label("Play audio")
        if player.get_if_exited() and not player.get_successful():
            self.message.set_text("Could not play this recording.")
        self.update_actions()

    def open_folder(self, _button):
        try:
            directory = recordings_dir()
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            Gio.AppInfo.launch_default_for_uri(directory.as_uri(), None)
        except (OSError, GLib.Error) as error:
            self.message.set_text(f"Could not open recordings folder. {error}")

    def on_close(self, _window):
        GLib.source_remove(self.refresh_source)
        if self.player:
            self.player.force_exit()


class GeminiFlow(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_activate(self):
        window = self.get_active_window() or HistoryWindow(self)
        window.present()


if __name__ == "__main__":
    raise SystemExit(GeminiFlow().run(sys.argv))
