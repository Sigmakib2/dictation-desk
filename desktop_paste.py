"""Send the standard paste shortcut to GNOME's focused window."""

from gi.repository import Gio, GLib

from modifier_release import ModifierRelease, PASTE_MODIFIERS


def wait_for_released_modifiers():
    loop = GLib.MainLoop()
    released = False

    def ready():
        nonlocal released
        released = True
        loop.quit()
        return GLib.SOURCE_REMOVE

    def stopped():
        loop.quit()
        return GLib.SOURCE_REMOVE

    watch = ModifierRelease(PASTE_MODIFIERS, ready, stopped, wait_until_clear=True)
    timeout = GLib.timeout_source_new(2500)
    timeout.set_callback(lambda *_: stopped())
    timeout.attach()
    try:
        loop.run()
    finally:
        timeout.destroy()
        watch.close()
    if not released:
        raise RuntimeError("The keyboard modifiers did not clear before paste.")


def paste_focused():
    wait_for_released_modifiers()
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    destination = "org.gnome.Mutter.RemoteDesktop"
    interface = destination + ".Session"

    def call(path, iface, method, arguments=None):
        return bus.call_sync(
            destination, path, iface, method, arguments, None,
            Gio.DBusCallFlags.NONE, 3000, None,
        ).unpack()

    session, = call("/org/gnome/Mutter/RemoteDesktop", destination, "CreateSession")
    try:
        call(session, interface, "Start")
        for code, pressed in ((29, True), (47, True), (47, False), (29, False)):
            call(session, interface, "NotifyKeyboardKeycode", GLib.Variant("(ub)", (code, pressed)))
    finally:
        try:
            call(session, interface, "Stop")
        except GLib.Error:
            pass
