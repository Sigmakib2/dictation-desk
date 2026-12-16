"""Send the standard paste shortcut to GNOME's focused window."""

from gi.repository import Gio, GioUnix, GLib

from .modifier_release import ModifierRelease, PASTE_MODIFIERS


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


def paste_focused(text):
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
    loop = GLib.MainLoop()
    delivered = False
    payload = text.encode("utf-8")
    cancellable = Gio.Cancellable()
    mime_types = ("text/plain;charset=utf-8", "text/plain", "UTF8_STRING")

    def transfer(_bus, _sender, _path, _interface, _signal, parameters):
        mime_type, serial = parameters.unpack()
        try:
            if mime_type not in mime_types:
                raise RuntimeError("Unsupported clipboard format.")
            handle, descriptors = bus.call_with_unix_fd_list_sync(
                destination, session, interface, "SelectionWrite", GLib.Variant("(u)", (serial,)),
                None, Gio.DBusCallFlags.NONE, 3000, None, None,
            )
            stream = GioUnix.OutputStream.new(descriptors.get(handle.unpack()[0]), True)

            def written(pipe, result):
                nonlocal delivered
                success = False
                try:
                    success, count = pipe.write_all_finish(result)
                    success = success and count == len(payload)
                    pipe.close(None)
                except GLib.Error:
                    pass
                try:
                    call(session, interface, "SelectionWriteDone", GLib.Variant("(ub)", (serial, success)))
                except GLib.Error:
                    return
                delivered |= success

            stream.write_all_async(payload, GLib.PRIORITY_DEFAULT, cancellable, written)
        except (GLib.Error, OSError, RuntimeError):
            try:
                call(session, interface, "SelectionWriteDone", GLib.Variant("(ub)", (serial, False)))
            except GLib.Error:
                pass

    subscription = bus.signal_subscribe(
        destination, interface, "SelectionTransfer", session, None, Gio.DBusSignalFlags.NONE, transfer,
    )
    timeout = GLib.timeout_source_new(1300)
    timeout.set_callback(lambda *_: loop.quit())
    try:
        call(session, interface, "Start")
        options = {"mime-types": GLib.Variant("as", mime_types)}
        call(session, interface, "EnableClipboard", GLib.Variant("(a{sv})", (options,)))
        for code, pressed in ((29, True), (47, True), (47, False), (29, False)):
            call(session, interface, "NotifyKeyboardKeycode", GLib.Variant("(ub)", (code, pressed)))
        timeout.attach()
        loop.run()
    finally:
        timeout.destroy()
        cancellable.cancel()
        bus.signal_unsubscribe(subscription)
        try:
            call(session, interface, "Stop")
        except GLib.Error:
            pass
    if not delivered:
        raise RuntimeError("The focused app did not request a clipboard paste.")
