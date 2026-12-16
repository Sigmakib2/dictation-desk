"""Listen to the desktop portal's shortcut events, never to the raw keyboard."""

import contextlib
import fcntl
import json
from pathlib import Path
import re
import signal
import subprocess
import sys
from uuid import uuid4

from gi.repository import Gio, GLib, GLibUnix

from .gemini_flow import active_phase, notify, runtime_dir
from .modifier_release import ModifierRelease, required_modifiers
from .shortcut_settings import PRESETS, ShortcutSettings, hold_preference, hold_revision, parse


APP_ID = "io.geminiflow.Desktop"
PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
SHORTCUTS = "org.freedesktop.portal.GlobalShortcuts"
SESSION = "org.freedesktop.portal.Session"
REQUEST = "org.freedesktop.portal.Request"
SHORTCUT_ID = "hold-to-dictate"
STATUS_FILE = "push-to-talk-status"


def status():
    try:
        return json.loads((runtime_dir() / STATUS_FILE).read_text())
    except (FileNotFoundError, ValueError):
        return {}


def portal_trigger(binding):
    tokens = {"Control": "CTRL", "Alt": "ALT", "Shift": "SHIFT", "Super": "LOGO"}
    return re.sub(r"<([^>]+)>", lambda match: tokens[match[1]] + "+", binding)


class PushToTalk:
    def __init__(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.loop = GLib.MainLoop()
        self.desktop = ShortcutSettings()
        self.session = None
        self.binding = ""
        self.worker = None
        self.modifier_watch = None
        self.pressed = False
        self.last_revision = None
        self.configuring = False
        self.closing = False
        self.request_loop = None
        self.registered = False
        self.bus.signal_subscribe(
            PORTAL, SHORTCUTS, None, PORTAL_PATH, None,
            Gio.DBusSignalFlags.NONE, self.shortcut_event,
        )
        self.bus.signal_subscribe(
            PORTAL, SESSION, "Closed", None, None,
            Gio.DBusSignalFlags.NONE, self.session_closed,
        )

    def call(self, path, interface, method, args=None):
        return self.bus.call_sync(
            PORTAL, path, interface, method, args, None, Gio.DBusCallFlags.NONE, 5000, None,
        ).unpack()

    def request(self, method, args):
        token = "dictation_" + uuid4().hex
        sender = self.bus.get_unique_name()[1:].replace(".", "_")
        handle = f"{PORTAL_PATH}/request/{sender}/{token}"
        loop = GLib.MainLoop()
        self.request_loop = loop
        response = []

        def completed(_connection, _sender, _path, _iface, _name, parameters):
            response.extend(parameters.unpack())
            loop.quit()

        subscription = self.bus.signal_subscribe(
            PORTAL, REQUEST, "Response", handle, None, Gio.DBusSignalFlags.NONE, completed,
        )
        timeout = GLib.timeout_source_new_seconds(180)
        timeout.set_callback(lambda *_: loop.quit())
        try:
            self.call(PORTAL_PATH, SHORTCUTS, method, args({"handle_token": GLib.Variant("s", token)}))
            timeout.attach()
            if not response:
                loop.run()
        finally:
            timeout.destroy()
            self.bus.signal_unsubscribe(subscription)
            self.request_loop = None
        if not response:
            with contextlib.suppress(GLib.Error):
                self.call(handle, REQUEST, "Close")
            raise RuntimeError("GNOME did not finish the shortcut request.")
        code, result = response
        if code != 0:
            raise RuntimeError("GNOME did not approve the shortcut. Click Apply shortcut to try again.")
        return result

    def update_cached_binding(self, binding, description):
        schema = Gio.SettingsSchemaSource.get_default().lookup(
            "org.gnome.settings-daemon.global-shortcuts.application", True,
        )
        if not schema:
            return
        settings = Gio.Settings.new_full(schema, None, f"/org/gnome/settings-daemon/global-shortcuts/{APP_ID}/")
        entries = settings.get_value("shortcuts")
        rebuilt = []
        changed = False
        for index in range(entries.n_children()):
            item = entries.get_child_value(index)
            key = item.get_child_value(0).unpack()
            options = item.get_child_value(1)
            properties = {entry.get_child_value(0).unpack(): entry.get_child_value(1).get_variant()
                          for entry in (options.get_child_value(i) for i in range(options.n_children()))}
            if key == SHORTCUT_ID and "shortcuts" in properties:
                current = properties["shortcuts"].unpack()
                # An existing approved binding can be changed by the explicit preset choice.
                if current and (
                    parse(current[0]) != parse(binding)
                    or properties.get("description") != GLib.Variant("s", description)
                ):
                    properties["shortcuts"] = GLib.Variant("as", [binding])
                    properties["description"] = GLib.Variant("s", description)
                    changed = True
            rebuilt.append((key, properties))
        if changed:
            settings.set_value("shortcuts", GLib.Variant("a(sa{sv})", rebuilt))
            Gio.Settings.sync()

    def configure(self, binding):
        self.close_session()
        if not binding:
            self.desktop.set_legacy_enabled(False)
            self.set_status(binding, "off")
            return
        preset = next((value for value in PRESETS if value.binding == binding), None)
        if preset is None:
            raise RuntimeError("Choose a supported shortcut preset.")
        if not self.registered:
            self.call(PORTAL_PATH, "org.freedesktop.host.portal.Registry", "Register",
                      GLib.Variant("(sa{sv})", (APP_ID, {})))
            self.registered = True
        self.desktop.set_legacy_enabled(False)
        description = f"Hold to dictate ({preset.title})"
        self.update_cached_binding(binding, description)
        session_token = "dictation_" + uuid4().hex
        created = self.request("CreateSession", lambda options: GLib.Variant(
            "(a{sv})", ({**options, "session_handle_token": GLib.Variant("s", session_token)},),
        ))
        self.session = created["session_handle"]
        payload = [(SHORTCUT_ID, {
            "description": GLib.Variant("s", description),
            "preferred_trigger": GLib.Variant("s", portal_trigger(binding)),
        })]
        bound = self.request("BindShortcuts", lambda options: GLib.Variant(
            "(oa(sa{sv})sa{sv})", (self.session, payload, "", options),
        ))
        if not dict(bound.get("shortcuts", [])).get(SHORTCUT_ID, {}).get("trigger_description"):
            raise RuntimeError("GNOME did not assign a key. Choose another preset and apply it.")
        self.binding = binding
        self.set_status(binding, "active")

    def set_status(self, binding, state, detail=""):
        path = runtime_dir() / STATUS_FILE
        pending = path.with_suffix(".tmp")
        pending.write_text(json.dumps({"binding": binding, "state": state, "detail": detail}))
        pending.replace(path)

    def poll(self):
        if self.worker and self.worker.poll() is not None:
            self.stop_watching_modifiers()
        if self.closing or self.configuring or (self.worker and self.worker.poll() is None) or active_phase() != "idle":
            return GLib.SOURCE_CONTINUE
        revision = hold_revision()
        if revision is None or revision == self.last_revision:
            return GLib.SOURCE_CONTINUE
        binding = hold_preference()
        if binding is None:
            return GLib.SOURCE_CONTINUE
        self.last_revision = revision
        self.configuring = True
        legacy = bool(self.desktop.current())
        try:
            self.set_status(binding, "pending")
            self.configure(binding)
        except (GLib.Error, RuntimeError, KeyError, OSError) as error:
            self.close_session()
            if legacy:
                with contextlib.suppress(RuntimeError):
                    self.desktop.set_legacy_enabled(True)
            self.set_status(binding, "error", str(error))
            if not self.closing:
                notify(str(error))
        finally:
            self.configuring = False
        return GLib.SOURCE_CONTINUE

    def shortcut_event(self, _connection, _sender, _path, _iface, name, parameters):
        if name not in ("Activated", "Deactivated"):
            return
        session, shortcut, _, _ = parameters.unpack()
        if session != self.session or shortcut != SHORTCUT_ID or self.configuring:
            return
        if name == "Activated":
            if self.pressed:
                return
            self.pressed = True
            if not self.worker or self.worker.poll() is not None:
                binding = self.binding
                try:
                    self.watch_modifiers(binding)
                except (GLib.Error, OSError, RuntimeError) as error:
                    if binding.endswith(("Alt_L", "Control_R")):
                        self.pressed = False
                        notify(f"Could not detect release of the modifier shortcut. {error}")
                        return
                self.worker = subprocess.Popen(
                    [sys.executable, "-B", str(Path(__file__).resolve().parents[1] / "gemini_flow.py"), "hold"],
                    stdin=subprocess.PIPE,
                )
        else:
            self.release()

    def watch_modifiers(self, binding):
        self.stop_watching_modifiers()

        def released():
            if self.modifier_watch is watcher:
                self.release()
            return GLib.SOURCE_REMOVE

        def disconnected():
            if self.modifier_watch is watcher:
                self.stop_watching_modifiers()
                if binding.endswith(("Alt_L", "Control_R")):
                    self.pressed = False
                    if self.worker and not self.worker.stdin.closed:
                        self.worker.stdin.close()
            return GLib.SOURCE_REMOVE

        watcher = ModifierRelease(required_modifiers(binding), released, disconnected)
        self.modifier_watch = watcher

    def stop_watching_modifiers(self):
        if self.modifier_watch:
            watcher, self.modifier_watch = self.modifier_watch, None
            watcher.close()

    def release(self):
        self.pressed = False
        self.stop_watching_modifiers()
        if self.worker and not self.worker.stdin.closed:
            with contextlib.suppress(BrokenPipeError):
                self.worker.stdin.write(b"S")
            with contextlib.suppress(BrokenPipeError):
                self.worker.stdin.close()

    def session_closed(self, _connection, _sender, path, _iface, _name, _parameters):
        if path == self.session:
            self.session = None
            self.pressed = False
            self.stop_watching_modifiers()
            if self.worker and not self.worker.stdin.closed:
                self.worker.stdin.close()
            self.last_revision = None

    def close_session(self):
        self.pressed = False
        self.binding = ""
        self.stop_watching_modifiers()
        if self.session:
            session, self.session = self.session, None
            with contextlib.suppress(GLib.Error):
                self.call(session, SESSION, "Close")

    def stop(self):
        self.closing = True
        if self.request_loop:
            self.request_loop.quit()
        if self.worker and not self.worker.stdin.closed:
            with contextlib.suppress(BrokenPipeError):
                self.worker.stdin.close()
        self.loop.quit()
        return GLib.SOURCE_REMOVE

    def run(self):
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.stop)
        GLib.timeout_add(350, self.poll)
        try:
            self.loop.run()
        finally:
            self.close_session()


if __name__ == "__main__":
    directory = runtime_dir()
    directory.mkdir(mode=0o700, exist_ok=True)
    with (directory / "push-to-talk.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit(0)
        PushToTalk().run()
