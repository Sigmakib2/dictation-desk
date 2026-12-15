"""Provider settings and read-only API key checks."""

from datetime import datetime
import os
from threading import Thread

from gi.repository import GLib, Gtk

from providers import (
    PROVIDERS, active_provider, last_key_check, load_key, save_key,
    save_key_check, select_provider, verify_key,
)


class ProviderRow(Gtk.ListBoxRow):
    def __init__(self, provider_id, panel):
        super().__init__(activatable=False, selectable=False)
        self.provider_id = provider_id
        provider = PROVIDERS[provider_id]
        row = Gtk.Grid(column_spacing=12, row_spacing=5, margin=14)
        self.add(row)

        name = Gtk.Label(label=provider.name, xalign=0)
        name.set_markup(f"<b>{provider.name}</b>")
        name.set_valign(Gtk.Align.START)
        row.attach(name, 0, 0, 1, 1)
        model = Gtk.Label(label=provider.model, xalign=0)
        model.get_style_context().add_class("dim-label")
        model.set_valign(Gtk.Align.START)
        row.attach(model, 0, 1, 1, 1)
        panel.provider_width.add_widget(name)
        panel.provider_width.add_widget(model)

        status = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        status.set_hexpand(True)
        status.set_valign(Gtk.Align.START)
        row.attach(status, 1, 0, 1, 1)
        self.icon = Gtk.Image()
        self.icon.set_name("provider-check-icon")
        self.icon.set_pixel_size(16)
        status.pack_start(self.icon, False, False, 0)
        self.status = Gtk.Label(xalign=0)
        status.pack_start(self.status, False, False, 0)
        self.note = Gtk.Label(xalign=0, wrap=True, margin_start=22, valign=Gtk.Align.START)
        self.note.get_style_context().add_class("dim-label")
        row.attach(self.note, 1, 1, 1, 1)

        self.edit = Gtk.Button()
        self.edit.connect("clicked", lambda _button: panel.edit_key(provider_id))
        self.test = Gtk.Button(label="Test key")
        self.test.connect("clicked", lambda _button: panel.test_key(provider_id))
        self.use = Gtk.Button(label="Use provider")
        self.use.connect("clicked", lambda _button: panel.use_provider(provider_id))
        for column, button in enumerate((self.edit, self.test, self.use), start=2):
            button.set_valign(Gtk.Align.CENTER)
            panel.action_widths[column - 2].add_widget(button)
            row.attach(button, column, 0, 1, 2)

    def update_state(self, *, has_key, env_key, checked, checking, active, message):
        style = self.icon.get_style_context()
        style.remove_class("verified")
        if checking:
            icon, title = "view-refresh-symbolic", "Checking key…"
        elif not has_key:
            icon, title = "dialog-password-symbolic", "No API key"
        elif checked is None:
            icon, title = "dialog-information-symbolic", "Key saved · not checked"
        elif checked.error:
            icon, title = "dialog-warning-symbolic", "Key check failed"
        else:
            icon, title = "object-select-symbolic", "Key verified"
            style.add_class("verified")
        note = message
        tooltip = None
        if not note and checked is not None and not checking:
            if checked.error:
                note = checked.error
            else:
                note = datetime.fromtimestamp(checked.checked_at).strftime("%b %-d, %-I:%M %p")
                tooltip = f"Last verified {note}"

        self.icon.set_from_icon_name(icon, Gtk.IconSize.MENU)
        self.status.set_text(title)
        self.note.set_text(note)
        self.note.set_tooltip_text(tooltip)
        self.edit.set_label("Environment key" if env_key else ("Replace key" if has_key else "Add key"))
        self.edit.set_tooltip_text(f"Set by {env_key}" if env_key else None)
        self.edit.set_sensitive(not checking and not env_key)
        self.test.set_sensitive(has_key and not checking)
        self.use.set_label("In use" if active else "Use provider")
        self.use.set_sensitive(has_key and not active)


class ProviderPanel(Gtk.ScrolledWindow):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.checking = set()
        self.feedback = {}
        self.closed = False
        self.provider_width = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self.action_widths = [Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL) for _ in range(3)]
        self.connect("destroy", self.on_destroy)
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=20)
        self.add(content)
        hint = Gtk.Label(
            label="Key checks verify API access without uploading any audio.",
            xalign=0, wrap=True, margin_start=14,
        )
        hint.get_style_context().add_class("dim-label")
        content.pack_start(hint, False, False, 0)
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows.set_header_func(lambda row, previous: row.set_header(Gtk.Separator()) if previous else None)
        content.pack_start(rows, False, False, 0)
        self.rows = {}
        for provider_id in PROVIDERS:
            row = ProviderRow(provider_id, self)
            self.rows[provider_id] = row
            rows.add(row)

        style = Gtk.CssProvider()
        style.load_from_data(b"#provider-check-icon.verified { color: #2e9b55; }")
        for row in self.rows.values():
            row.icon.get_style_context().add_provider(style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.refresh()

    def refresh(self, *, check_new=False):
        active = active_provider()
        for provider_id, row in self.rows.items():
            env_var = PROVIDERS[provider_id].key_env
            env_key = env_var if os.environ.get(env_var, "").strip() else None
            try:
                key = load_key(provider_id)
                checked = last_key_check(provider_id, key) if key else None
                message = self.feedback.get(provider_id, "")
            except OSError as error:
                key, checked, message = "", None, str(error)
            if check_new and key and checked is None and provider_id not in self.checking:
                self.start_check(provider_id, key)
            row.update_state(
                has_key=bool(key), env_key=env_key, checked=checked, checking=provider_id in self.checking,
                active=active == provider_id, message=message,
            )

    def use_provider(self, provider_id):
        try:
            select_provider(provider_id)
            self.feedback.pop(provider_id, None)
            self.window.update_actions()
        except OSError as error:
            self.feedback[provider_id] = f"Could not change provider. {error}"
        self.refresh()

    def edit_key(self, provider_id):
        provider = PROVIDERS[provider_id]
        dialog = Gtk.Dialog(title=f"{provider.name} API key", transient_for=self.window, modal=True)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save and test", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=18)
        dialog.get_content_area().add(form)
        key = Gtk.Entry(visibility=False, activates_default=True, width_chars=36)
        key.set_placeholder_text("Paste API key")
        form.pack_start(key, False, False, 0)
        link = Gtk.LinkButton(uri=provider.key_url, label="Get an API key")
        link.set_halign(Gtk.Align.START)
        form.pack_start(link, False, False, 0)
        error = Gtk.Label(xalign=0, wrap=True)
        form.pack_start(error, False, False, 0)
        form.show_all()
        key.grab_focus()
        while dialog.run() == Gtk.ResponseType.OK:
            try:
                save_key(provider_id, key.get_text())
                self.test_key(provider_id)
                break
            except (OSError, RuntimeError) as failure:
                error.set_text(str(failure))
        dialog.destroy()

    def test_key(self, provider_id):
        try:
            key = load_key(provider_id)
            if key and provider_id not in self.checking:
                self.start_check(provider_id, key)
        except OSError as error:
            self.feedback[provider_id] = f"Could not read API key. {error}"
        self.refresh()

    def start_check(self, provider_id, key):
        self.checking.add(provider_id)
        self.feedback.pop(provider_id, None)

        def check():
            result = verify_key(provider_id, key)
            GLib.idle_add(self.finish_check, provider_id, key, result)

        Thread(target=check, daemon=True).start()

    def finish_check(self, provider_id, key, result):
        if self.closed:
            return GLib.SOURCE_REMOVE
        self.checking.discard(provider_id)
        try:
            if load_key(provider_id) == key:
                save_key_check(provider_id, key, result)
        except OSError as error:
            self.feedback[provider_id] = f"Could not save the key check. {error}"
        self.refresh()
        return GLib.SOURCE_REMOVE

    def on_destroy(self, _widget):
        self.closed = True
