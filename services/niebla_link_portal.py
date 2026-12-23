# SPDX-License-Identifier: MIT
"""Wayland portal sessions. All capture and emulation stay under compositor consent."""
import uuid
from time import monotonic

from gi.repository import Gio, GLib

DEST = "org.freedesktop.portal.Desktop"
PATH = "/org/freedesktop/portal/desktop"
CAPTURE = "org.freedesktop.portal.InputCapture"
REMOTE = "org.freedesktop.portal.RemoteDesktop"
SCREENCAST = "org.freedesktop.portal.ScreenCast"
SESSION = "org.freedesktop.portal.Session"
REQUEST = "org.freedesktop.portal.Request"
DEVICES = 3  # keyboard + pointer; no screen cast or clipboard requested


class ConsentError(RuntimeError):
    """The user or compositor did not grant the requested permission."""


def variant(signature, value):
    return GLib.Variant(signature, value)


def token():
    return "niebla_" + uuid.uuid4().hex


class Portal:
    def __init__(self, stopped):
        self.stopped = stopped
        self.context = GLib.MainContext.new()
        self.context.push_thread_default()
        self.connection = None
        self.sessions = []
        self.subscriptions = []
        try:
            address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
            flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
            self.connection = Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
            self.connection.set_exit_on_close(False)
        except BaseException:
            self.context.pop_thread_default()
            raise

    def call(self, interface, method, signature, args, path=PATH, timeout=5000):
        result = self.connection.call_sync(DEST, path, interface, method, variant(signature, tuple(args)), None,
                                           Gio.DBusCallFlags.NONE, timeout, None)
        return result.unpack()

    def pump(self):
        while self.context.pending():
            self.context.iteration(False)

    def watch(self, interface, name, callback, path=PATH):
        ident = self.connection.signal_subscribe(DEST, interface, name, path, None, Gio.DBusSignalFlags.NONE,
            lambda _c, _sender, _path, _iface, signal_name, parameters: callback(signal_name, parameters.unpack()))
        self.subscriptions.append(ident)
        return ident

    def request(self, interface, method, signature, args, options_index=-1, timeout=90):
        args = list(args)
        options = dict(args[options_index])
        value = token()
        options["handle_token"] = variant("s", value)
        args[options_index] = options
        sender = self.connection.get_unique_name().lstrip(":").replace(".", "_")
        predicted = f"{PATH}/request/{sender}/{value}"
        response = []
        ident = self.connection.signal_subscribe(DEST, REQUEST, "Response", predicted, None, Gio.DBusSignalFlags.NONE,
            lambda _c, _sender, _p, _i, _s, parameters: response.append(parameters.unpack()))
        handle = predicted
        try:
            handle, = self.call(interface, method, signature, args)
            if handle != predicted:
                self.connection.signal_unsubscribe(ident)
                ident = self.connection.signal_subscribe(DEST, REQUEST, "Response", handle, None, Gio.DBusSignalFlags.NONE,
                    lambda _c, _sender, _p, _i, _s, parameters: response.append(parameters.unpack()))
            deadline = monotonic() + timeout
            while not response and not self.stopped.is_set() and monotonic() < deadline:
                self.pump()
                self.stopped.wait(0.02)
            if not response:
                try:
                    self.call(REQUEST, "Close", "()", (), path=handle, timeout=1000)
                except GLib.Error:
                    pass
                error = ConsentError if method in ("CreateSession", "SelectDevices", "Start") and not self.stopped.is_set() else RuntimeError
                raise error("Se canceló o agotó la autorización de Wayland.")
            code, result = response[0]
            if code != 0:
                error = ConsentError if method in ("CreateSession", "SelectDevices", "Start") else RuntimeError
                raise error("El compositor no autorizó la sesión solicitada.")
            return result
        finally:
            self.connection.signal_unsubscribe(ident)

    def version(self, interface):
        value, = self.call("org.freedesktop.DBus.Properties", "Get", "(ss)", (interface, "version"))
        return int(value)

    def session(self, interface, persist=False, restore=None):
        session_options = {"session_handle_token": variant("s", token())}
        options = {"persist_mode": variant("u", 2 if persist else 0)}
        if persist and restore:
            options["restore_token"] = variant("s", restore)
        if interface == CAPTURE and self.version(CAPTURE) >= 2:
            created, = self.call(CAPTURE, "CreateSession2", "(a{sv})", (session_options,))
            session = created["session_handle"]
            self.sessions.append(session)
            result = self.request(CAPTURE, "Start", "(osa{sv})", (session, "", options | {"capabilities": variant("u", DEVICES)}))
            granted = result.get("capabilities", 0)
        elif interface == CAPTURE:
            result = self.request(CAPTURE, "CreateSession", "(sa{sv})", ("", session_options | {"capabilities": variant("u", DEVICES)}))
            session = result["session_handle"]
            self.sessions.append(session)
            granted = result.get("capabilities", 0)
        else:
            result = self.request(REMOTE, "CreateSession", "(a{sv})", (session_options,))
            session = result["session_handle"]
            self.sessions.append(session)
            selection = {"types": variant("u", DEVICES)}
            if self.version(REMOTE) >= 2:
                selection.update(options)
            self.request(REMOTE, "SelectDevices", "(oa{sv})", (session, selection))
            result = self.request(REMOTE, "Start", "(osa{sv})", (session, "", {}))
            granted = result.get("devices", 0)
        if granted & DEVICES != DEVICES:
            raise ConsentError("La autorización de Wayland debe incluir teclado y puntero.")
        return session, result.get("restore_token")

    def desktop(self, control, persist=False, restore=None):
        interface = REMOTE if control else SCREENCAST
        created = self.request(interface, "CreateSession", "(a{sv})",
                               ({"session_handle_token": variant("s", token())},))
        session = created["session_handle"]
        self.sessions.append(session)
        sources = {"types": variant("u", 1), "multiple": variant("b", True),
                   "cursor_mode": variant("u", 2)}
        persistence = {"persist_mode": variant("u", 2 if persist else 0)}
        if persist and restore:
            persistence["restore_token"] = variant("s", restore)
        if control:
            devices = {"types": variant("u", DEVICES)}
            if self.version(REMOTE) >= 2:
                devices.update(persistence)
            self.request(REMOTE, "SelectDevices", "(oa{sv})", (session, devices))
        elif self.version(SCREENCAST) >= 4:
            sources.update(persistence)
        self.request(SCREENCAST, "SelectSources", "(oa{sv})", (session, sources))
        result = self.request(interface, "Start", "(osa{sv})", (session, "", {}))
        if control and result.get("devices", 0) & DEVICES != DEVICES:
            raise ConsentError("Wayland no autorizó el teclado y el puntero.")
        if not result.get("streams"):
            raise ConsentError("Wayland no autorizó ningún monitor.")
        return session, result["streams"], result.get("restore_token")

    def pipewire(self, session):
        returned, descriptors = self.connection.call_with_unix_fd_list_sync(
            DEST, PATH, SCREENCAST, "OpenPipeWireRemote",
            variant("(oa{sv})", (session, {})), GLib.VariantType.new("(h)"),
            Gio.DBusCallFlags.NONE, 5000, None, None)
        index, = returned.unpack()
        return descriptors.get(index)

    def eis(self, interface, session):
        returned, descriptors = self.connection.call_with_unix_fd_list_sync(DEST, PATH, interface, "ConnectToEIS",
            variant("(oa{sv})", (session, {})), GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, 5000, None, None)
        index, = returned.unpack()
        return descriptors.get(index)

    def zones(self, session):
        return self.request(CAPTURE, "GetZones", "(oa{sv})", (session, {}), timeout=8)

    def barriers(self, session, barriers, zone_set):
        options = [{"barrier_id": variant("u", ident), "position": variant("(iiii)", position)}
                   for ident, position in barriers.items()]
        result = self.request(CAPTURE, "SetPointerBarriers", "(oa{sv}aa{sv}u)", (session, {}, options, zone_set),
                              options_index=1, timeout=8)
        return set(result.get("failed_barriers", []))

    def enable(self, session):
        self.call(CAPTURE, "Enable", "(oa{sv})", (session, {}))

    def disable(self, session):
        self.call(CAPTURE, "Disable", "(oa{sv})", (session, {}))

    def release(self, session, activation, cursor=None):
        options = {"activation_id": variant("u", activation)} if activation is not None else {}
        if cursor is not None:
            options["cursor_position"] = variant("(dd)", cursor)
        self.call(CAPTURE, "Release", "(oa{sv})", (session, options), timeout=1200)

    def close(self):
        if self.connection is not None:
            for session in reversed(self.sessions):
                try:
                    self.call(SESSION, "Close", "()", (), path=session, timeout=1000)
                except GLib.Error:
                    pass
            for ident in self.subscriptions:
                self.connection.signal_unsubscribe(ident)
            try:
                self.connection.close_sync(None)
            except GLib.Error:
                pass
        self.context.pop_thread_default()
