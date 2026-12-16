"""Preset shortcuts registered through GNOME's own keybinding service."""

from dataclasses import dataclass

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, Gtk

from .providers import config_dir, write_config


MEDIA_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM_SCHEMA = f"{MEDIA_SCHEMA}.custom-keybinding"
DICTATION_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/gemini-flow/"
LIST_KEY = "custom-keybindings"
HOLD_SETTING = "hold-shortcut"


@dataclass(frozen=True)
class ShortcutPreset:
    title: str
    binding: str
    description: str


PRESETS = (
    ShortcutPreset("Windows + Shift + D", "<Super><Shift>d", "Press the three keys together."),
    ShortcutPreset("Left Alt", "Alt_L", "Hold Left Alt to dictate, then release it."),
    ShortcutPreset("Windows + Left Alt", "<Super>Alt_L", "Hold Windows, then press Left Alt."),
    ShortcutPreset("Windows + Right Ctrl", "<Super>Control_R", "Hold Windows, then press Right Ctrl."),
    ShortcutPreset("Ctrl + Windows + Space", "<Control><Super>space", "Press the three keys together."),
    ShortcutPreset("Windows + Alt + Space", "<Super><Alt>space", "Press the three keys together."),
    ShortcutPreset("Off", "", "Use the floating Dictate button."),
)

BUILT_IN_SCHEMAS = (
    "org.gnome.desktop.wm.keybindings",
    "org.gnome.mutter.keybindings",
    "org.gnome.mutter.wayland.keybindings",
    "org.gnome.shell.keybindings",
    MEDIA_SCHEMA,
)


def parse(binding):
    key, modifiers = Gtk.accelerator_parse(binding)
    return (key, int(modifiers)) if key else None


def hold_preference():
    try:
        return (config_dir() / HOLD_SETTING).read_text().strip()
    except FileNotFoundError:
        return None


def hold_revision():
    try:
        return (config_dir() / HOLD_SETTING).stat().st_mtime_ns
    except FileNotFoundError:
        return None


def remove_installed_shortcut(app_id):
    source = Gio.SettingsSchemaSource.get_default()
    if source.lookup(MEDIA_SCHEMA, True) and source.lookup(CUSTOM_SCHEMA, True):
        ShortcutSettings().set_legacy_enabled(False)
    schema = source.lookup("org.gnome.settings-daemon.global-shortcuts", True)
    application_schema = source.lookup("org.gnome.settings-daemon.global-shortcuts.application", True)
    if schema and application_schema:
        settings = Gio.Settings.new_full(schema, None, None)
        applications = settings.get_strv("applications")
        if app_id in applications:
            settings.set_strv("applications", [item for item in applications if item != app_id])
        application = Gio.Settings.new_full(
            application_schema, None, f"/org/gnome/settings-daemon/global-shortcuts/{app_id}/",
        )
        application.reset("shortcuts")
        Gio.Settings.sync()


class ShortcutSettings:
    def __init__(self):
        self.source = Gio.SettingsSchemaSource.get_default()
        self.media_schema = self.source.lookup(MEDIA_SCHEMA, True)
        self.custom_schema = self.source.lookup(CUSTOM_SCHEMA, True)
        if not self.media_schema or not self.custom_schema:
            raise RuntimeError("This desktop does not provide GNOME custom shortcuts.")
        self.media = Gio.Settings.new_full(self.media_schema, None, None)
        self.dictation = self.custom_settings(DICTATION_PATH)

    def custom_settings(self, path):
        return Gio.Settings.new_full(self.custom_schema, None, path)

    def current(self):
        bindings = self.media.get_strv(LIST_KEY)
        return self.dictation.get_string("binding") if DICTATION_PATH in bindings else ""

    def set_legacy_enabled(self, enabled):
        paths = self.media.get_strv(LIST_KEY)
        if enabled == (DICTATION_PATH in paths):
            return
        updated = [*paths, DICTATION_PATH] if enabled else [path for path in paths if path != DICTATION_PATH]
        if not self.media.set_strv(LIST_KEY, updated):
            raise RuntimeError("GNOME could not update the old toggle shortcut.")
        Gio.Settings.sync()

    def choose_hold(self, preset):
        if preset not in PRESETS:
            raise ValueError("Choose a predefined shortcut.")
        if preset.binding:
            conflict = self.conflict_name(preset.binding, self.media.get_strv(LIST_KEY))
            if conflict:
                raise RuntimeError(f"{preset.title} is already assigned to {conflict}. Choose another preset.")
        write_config(HOLD_SETTING, preset.binding)
        if not preset.binding:
            self.set_legacy_enabled(False)

    def conflict_name(self, binding, paths):
        target = parse(binding)
        for path in paths:
            if path != DICTATION_PATH:
                shortcut = self.custom_settings(path)
                if parse(shortcut.get_string("binding")) == target:
                    return shortcut.get_string("name") or "Another custom shortcut"
        for schema_id in BUILT_IN_SCHEMAS:
            schema = self.source.lookup(schema_id, True)
            if not schema:
                continue
            settings = Gio.Settings.new_full(schema, None, None)
            for key in schema.list_keys():
                value = settings.get_value(key)
                if value.get_type_string() == "as" and any(parse(item) == target for item in value.unpack()):
                    return key.replace("-", " ").capitalize()
        return None
