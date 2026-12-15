"""Observe only the held modifiers reported by GNOME's emulated-input sender."""

import contextlib
import ctypes as ct
import os

from gi.repository import Gio, GLib


KEYBOARD_CAPABILITY = 1 << 2
REMOTE = "org.gnome.Mutter.RemoteDesktop"
SESSION = REMOTE + ".Session"
MODIFIERS = {"<Shift>": 1 << 0, "<Control>": 1 << 2, "<Alt>": 1 << 3, "<Super>": 1 << 6,
             "Alt_L": 1 << 3, "Control_R": 1 << 2}
PASTE_MODIFIERS = MODIFIERS["<Shift>"] | MODIFIERS["<Control>"] | MODIFIERS["<Alt>"] | MODIFIERS["<Super>"]


def required_modifiers(binding):
    mask = 0
    for key, bit in MODIFIERS.items():
        if key in binding:
            mask |= bit
    return mask


class ModifierRelease:
    def __init__(self, required, released, disconnected, *, wait_until_clear=False):
        self.required = required
        self.wait_until_clear = wait_until_clear
        self.released = released
        self.disconnected = disconnected
        self.source = None
        self.session = None
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.lib = ct.CDLL("libei.so.1")
        pointer, integer = ct.c_void_p, ct.c_int
        signatures = {
            "ei_new_sender": (pointer, [pointer]),
            "ei_unref": (pointer, [pointer]),
            "ei_setup_backend_fd": (integer, [pointer, integer]),
            "ei_get_fd": (integer, [pointer]),
            "ei_dispatch": (None, [pointer]),
            "ei_get_event": (pointer, [pointer]),
            "ei_event_get_type": (integer, [pointer]),
            "ei_event_type_to_string": (ct.c_char_p, [integer]),
            "ei_event_get_seat": (pointer, [pointer]),
            "ei_seat_bind_capabilities": (None, [pointer]),
            "ei_event_keyboard_get_xkb_mods_depressed": (ct.c_uint32, [pointer]),
            "ei_event_unref": (pointer, [pointer]),
        }
        for name, (result, arguments) in signatures.items():
            function = getattr(self.lib, name)
            function.restype = result
            function.argtypes = arguments
        self.context = self.lib.ei_new_sender(None)
        if not self.context:
            raise RuntimeError("Could not open GNOME’s modifier connection.")
        try:
            response = self.bus.call_sync(
                REMOTE, "/org/gnome/Mutter/RemoteDesktop", REMOTE, "CreateSession",
                None, None, Gio.DBusCallFlags.NONE, 3000, None,
            )
            self.session, = response.unpack()
            result, descriptors = self.bus.call_with_unix_fd_list_sync(
                REMOTE, self.session, SESSION, "ConnectToEIS",
                GLib.Variant("(a{sv})", ({"device-types": GLib.Variant("u", 1)},)),
                None, Gio.DBusCallFlags.NONE, 3000, None, None,
            )
            descriptor = descriptors.get(result.unpack()[0])
            if self.lib.ei_setup_backend_fd(self.context, descriptor) < 0:
                os.close(descriptor)
                raise RuntimeError("Could not connect to GNOME’s modifier state.")
            self.call("Start")
            self.source = GLib.io_add_watch(
                self.lib.ei_get_fd(self.context), GLib.PRIORITY_DEFAULT,
                GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.dispatch,
            )
        except (GLib.Error, OSError, RuntimeError):
            self.close()
            raise

    def call(self, method):
        self.bus.call_sync(REMOTE, self.session, SESSION, method, None, None, Gio.DBusCallFlags.NONE, 3000, None)

    def dispatch(self, _descriptor, condition):
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            self.source = None
            self.disconnected()
            return GLib.SOURCE_REMOVE
        self.lib.ei_dispatch(self.context)
        while event := self.lib.ei_get_event(self.context):
            try:
                kind = self.lib.ei_event_type_to_string(self.lib.ei_event_get_type(event))
                if kind == b"EI_EVENT_SEAT_ADDED":
                    self.lib.ei_seat_bind_capabilities(
                        self.lib.ei_event_get_seat(event), ct.c_int(KEYBOARD_CAPABILITY), ct.c_int(0),
                    )
                if kind == b"EI_EVENT_KEYBOARD_MODIFIERS":
                    bits = self.lib.ei_event_keyboard_get_xkb_mods_depressed(event)
                    remaining = bits & self.required
                    if remaining == 0 or (not self.wait_until_clear and remaining != self.required):
                        self.source = None
                        GLib.idle_add(self.released)
                        return GLib.SOURCE_REMOVE
                if kind == b"EI_EVENT_DISCONNECT":
                    self.source = None
                    GLib.idle_add(self.disconnected)
                    return GLib.SOURCE_REMOVE
            finally:
                self.lib.ei_event_unref(event)
        return GLib.SOURCE_CONTINUE

    def close(self):
        if self.source:
            GLib.source_remove(self.source)
            self.source = None
        if self.context:
            self.lib.ei_unref(self.context)
            self.context = None
        if self.session:
            with contextlib.suppress(GLib.Error):
                self.call("Stop")
            self.session = None
