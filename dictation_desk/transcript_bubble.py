"""A small transcript preview beside Core."""

from gi.repository import Gio, GLib, Gtk, Pango

from .gemini_flow import clipboard_command


def transcript_preview(text):
    words = text.split()
    preview = " ".join(words[:9])
    return f"{preview}…" if len(words) > 9 else preview


class TranscriptBubble(Gtk.Window):
    def __init__(self, toolbar):
        super().__init__(type=Gtk.WindowType.POPUP, title="Core transcript")
        self.toolbar = toolbar
        self.transcript = ""
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        visual = toolbar.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        card.set_name("transcript-bubble")
        card.set_size_request(260, -1)
        self.add(card)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title = Gtk.Label(label="Your transcript is ready", xalign=0)
        title.set_name("transcript-title")
        header.pack_start(title, True, True, 0)
        close = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        close.get_style_context().add_class("bubble-dismiss")
        close.set_tooltip_text("Dismiss transcript preview")
        close.get_accessible().set_name("Dismiss transcript preview")
        close.connect("clicked", lambda _button: self.hide())
        header.pack_end(close, False, False, 0)
        card.pack_start(header, False, False, 0)

        self.preview = Gtk.Label(xalign=0)
        self.preview.set_name("transcript-preview")
        self.preview.set_ellipsize(Pango.EllipsizeMode.END)
        self.preview.set_max_width_chars(34)
        card.pack_start(self.preview, False, False, 0)

        self.copy = Gtk.Button(label="Copy")
        self.copy.get_style_context().add_class("bubble-copy")
        self.copy.set_tooltip_text("Copy full transcript")
        self.copy.set_halign(Gtk.Align.END)
        self.copy.connect("clicked", self.copy_transcript)
        card.pack_start(self.copy, False, False, 0)

    def show_transcript(self, text):
        self.transcript = text
        self.preview.set_text(transcript_preview(text))
        self.copy.set_label("Copy")
        self.copy.set_sensitive(True)
        self.reposition()
        self.show_all()
        self.reposition()

    def reposition(self):
        anchor = self.toolbar.get_window()
        if anchor is None:
            return
        area = self.toolbar.get_display().get_monitor_at_window(anchor).get_workarea()
        x, y = self.toolbar.get_position()
        width, height = self.toolbar.get_size()
        _minimum, natural = self.get_preferred_size()
        bubble_width = max(natural.width, 260)
        bubble_height = max(natural.height, 95)
        left = x + (width - bubble_width) // 2
        top = y - bubble_height - 8
        if top < area.y:
            top = y + height + 8
        self.move(
            max(area.x, min(left, area.x + area.width - bubble_width)),
            max(area.y, min(top, area.y + area.height - bubble_height)),
        )

    def copy_transcript(self, _button):
        try:
            worker = Gio.Subprocess.new(
                clipboard_command(), Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDERR_SILENCE,
            )
        except (GLib.Error, RuntimeError):
            self.copy.set_label("Copy failed")
            return
        self.copy.set_sensitive(False)
        text = self.transcript
        worker.communicate_async(GLib.Bytes.new(text.encode("utf-8")), None, self.copy_finished, text)

    def copy_finished(self, worker, result, text):
        try:
            worker.communicate_finish(result)
            copied = worker.get_successful()
        except GLib.Error:
            copied = False
        if text == self.transcript:
            self.copy.set_label("Copied" if copied else "Copy failed")
            self.copy.set_sensitive(True)
