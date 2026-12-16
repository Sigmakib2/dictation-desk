"""Dictation Desk's preset shortcut settings."""

from gi.repository import Gtk

from .push_to_talk import status
from .shortcut_settings import PRESETS, ShortcutSettings, hold_preference, parse


class SettingsPanel(Gtk.ScrolledWindow):
    def __init__(self):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=22)
        self.add(content)

        title = Gtk.Label(xalign=0)
        title.set_markup("<b>Dictation shortcut</b>")
        content.pack_start(title, False, False, 0)
        purpose = Gtk.Label(
            label="Hold to record. Release to transcribe and paste at the focused text cursor.",
            xalign=0, wrap=True,
        )
        purpose.get_style_context().add_class("dim-label")
        content.pack_start(purpose, False, False, 0)
        self.active = Gtk.Label(xalign=0, wrap=True)
        content.pack_start(self.active, False, False, 0)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        content.pack_start(actions, False, False, 0)
        self.picker = Gtk.ComboBoxText()
        self.picker.get_accessible().set_name("Dictation shortcut preset")
        for preset in PRESETS:
            self.picker.append_text(preset.title)
        actions.pack_start(self.picker, False, False, 0)
        self.apply = Gtk.Button(label="Apply shortcut")
        self.apply.get_style_context().add_class("suggested-action")
        self.apply.connect("clicked", self.apply_preset)
        actions.pack_start(self.apply, False, False, 0)

        self.description = Gtk.Label(xalign=0, wrap=True)
        self.description.get_style_context().add_class("dim-label")
        content.pack_start(self.description, False, False, 0)
        self.feedback = Gtk.Label(xalign=0, wrap=True)
        self.feedback.set_no_show_all(True)
        content.pack_start(self.feedback, False, False, 0)
        note = Gtk.Label(label="Double-tap Alt requires a separate keyboard remapper.", xalign=0, wrap=True)
        note.get_style_context().add_class("dim-label")
        content.pack_start(note, False, False, 0)

        try:
            self.shortcuts = ShortcutSettings()
        except RuntimeError as error:
            self.shortcuts = None
            self.active.set_text(str(error))
            self.picker.set_sensitive(False)
            self.apply.set_sensitive(False)
        else:
            self.picker.connect("changed", self.preset_changed)
            self.refresh()

    def refresh(self):
        if self.shortcuts is None:
            return
        current = hold_preference()
        if current is None:
            current = self.shortcuts.current()
        matching = next((index for index, preset in enumerate(PRESETS)
                         if parse(preset.binding) == parse(current) and (preset.binding or not current)), None)
        self.picker.set_active(matching if matching is not None else 0)
        self.preset_changed(self.picker)

    def update_status(self):
        if self.shortcuts is None:
            return
        preferred = hold_preference()
        saved = status()
        current = self.shortcuts.current()
        if preferred is not None and saved.get("binding") == preferred and saved.get("state") == "active":
            current = preferred
        title = next((preset.title for preset in PRESETS if preset.binding == current), current)
        self.active.set_text(f"Active shortcut: {title}")
        index = self.picker.get_active()
        if index < 0:
            self.apply.set_sensitive(False)
            return
        selected = PRESETS[index].binding
        matched = saved.get("binding") == selected
        state = saved.get("state") if matched else None
        self.apply.set_sensitive(
            (selected != preferred or state not in ("active", "off", "pending"))
            and (bool(selected) or bool(current) or bool(preferred)),
        )
        if matched and state == "pending":
            self.feedback.set_text("Approve the shortcut in GNOME’s confirmation window.")
            self.feedback.show()
        elif matched and state == "error":
            self.feedback.set_text(saved.get("detail", "Could not set up the shortcut."))
            self.feedback.show()
        elif matched and state in ("active", "off"):
            self.feedback.hide()

    def preset_changed(self, _picker):
        index = self.picker.get_active()
        if index < 0:
            self.apply.set_sensitive(False)
            return
        preset = PRESETS[index]
        self.description.set_text(preset.description)
        self.feedback.hide()
        self.update_status()

    def apply_preset(self, _button):
        try:
            preset = PRESETS[self.picker.get_active()]
            self.shortcuts.choose_hold(preset)
            self.feedback.set_text("Setting up push-to-talk…" if preset.binding else "Shortcut turned off.")
        except (RuntimeError, ValueError) as error:
            self.feedback.set_text(str(error))
        self.feedback.show()
