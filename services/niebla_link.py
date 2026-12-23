#!/usr/bin/python3
# SPDX-License-Identifier: MIT
"""Niebla Link's unprivileged session service."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import http.client
import json
import math
import os
from pathlib import Path
import re
import signal
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
from threading import Event, RLock, Thread
import time
from urllib.parse import quote, unquote
import uuid

from gi.repository import Gio, GLib, GLibUnix

import niebla_core as core
from niebla_link_clipboard import safe_text
import niebla_link_desktop as desktop_share
import niebla_link_discovery as discovery
import niebla_link_projects as project_sync
import niebla_link_remote as remote_desktop
import niebla_link_remote_codex as remote_codex
from niebla_link_remote_network import RemoteNetwork
import niebla_link_settings as settings_sync
import niebla_link_terminal as terminal
import niebla_link_transport as net
import niebla_link_wake as wake
from niebla_privacy import CREDENTIAL

NAME = "org.niebla.Link"
LINK_VERSION = "1.2"
PATH = "/org/niebla/Link"
PROPERTIES = "org.freedesktop.DBus.Properties"
CAPABILITIES = {"clipboard", "clipboardSync", "files", "metrics", "settings", "terminal", "projects", "wake", "input", "audio"} | remote_desktop.CAPS | remote_codex.CAPS
SENSOR_SERVICE = "org.kde.ksystemstats1"
SENSOR_PATH = "/org/kde/ksystemstats1"
SENSORS = {"cpu/all/usage": "cpu", "memory/physical/usedPercent": "ram", "gpu/all/usage": "gpu"}
GPU_SENSOR = re.compile(r"gpu/(?!all/)[^/]+/usage")
MAX_INBOX = 2 * 1024 ** 3
CHUNK = 128 * 1024
TRANSFER_TIMEOUT = 300
XML = f"""
<node><interface name="{NAME}">
<property name="State" type="s" access="read"/>
<method name="Act"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/></method>
<method name="TakeText"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
<method name="Terminal"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="out"/></method>
</interface></node>
"""


def safe_name(name):
    sensitive_names = {"credentials", "credentials.json", "authorized_keys", "known_hosts",
                       "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", "shadow", "machine-id", "fstab"}
    return (bool(name) and not name.startswith(".") and len(name.encode()) <= 160
            and all(char.isprintable() and char not in "/\\" for char in name)
            and name.casefold() not in sensitive_names
            and not name.casefold().endswith((".pem", ".key", ".p12", ".pfx", ".kdbx", ".ovpn", ".nmconnection")))


def safe_source(path):
    try:
        source = Path(path).resolve(strict=True)
        if not source.is_file() or not safe_name(source.name):
            raise ValueError()
        private_folders = {".ssh", ".gnupg", ".aws", ".docker", ".kube", ".pki", ".config", ".git",
                           "keyrings", "etc", "sys", "proc", "dev"}
        if any(part.casefold() in private_folders or part.casefold().startswith(".env") for part in source.parts):
            raise ValueError()
        return source
    except (OSError, ValueError):
        raise ValueError("Selecciona un archivo regular sin claves, credenciales ni configuración local.") from None


def percentage(value):
    return value if type(value) in (int, float) and 0 <= value <= 100 and math.isfinite(value) else None


def numeric_readings(data):
    return {name: percentage(data.get(name)) for name in SENSORS.values()}


class Sensors:
    def __init__(self, bus):
        self.bus = bus
        self.lock = RLock()
        self.lease = 0
        self.subscribed = False
        self.values = {}
        self.gpu_sensors = []
        self.bus.signal_subscribe(SENSOR_SERVICE, SENSOR_SERVICE, "newSensorData", SENSOR_PATH, None,
                                  Gio.DBusSignalFlags.NONE, self.changed)
        self.bus.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged",
                                  "/org/freedesktop/DBus", SENSOR_SERVICE, Gio.DBusSignalFlags.NONE, self.owner)

    def call(self, method, callback=None):
        sensor_ids = list(SENSORS) + self.gpu_sensors
        self.bus.call(SENSOR_SERVICE, SENSOR_PATH, SENSOR_SERVICE, method, GLib.Variant("(as)", (sensor_ids,)),
                      None, Gio.DBusCallFlags.NONE, 1500, None, callback)

    def subscribe(self):
        self.bus.call(SENSOR_SERVICE, SENSOR_PATH, SENSOR_SERVICE, "allSensors", None, None,
                      Gio.DBusCallFlags.NONE, 1500, None, self.sensor_list)

    def sensor_list(self, bus, result):
        with self.lock:
            if self.subscribed:
                try:
                    sensors = bus.call_finish(result).unpack()[0]
                    self.gpu_sensors = [sensor for sensor in sensors if GPU_SENSOR.fullmatch(sensor)]
                    self.call("subscribe", self.subscribed_reply)
                except GLib.Error:
                    self.subscribed = False

    def changed(self, _bus, _sender, _path, _iface, _signal, parameters):
        with self.lock:
            if self.subscribed:
                for sensor, value in parameters.unpack()[0]:
                    if sensor in SENSORS or sensor in self.gpu_sensors:
                        self.values[sensor] = (value, time.monotonic())

    def owner(self, _bus, _sender, _path, _iface, _signal, parameters):
        if parameters.unpack()[1]:
            with self.lock:
                self.subscribed = False
                self.values.clear()
                self.gpu_sensors = []

    def subscribed_reply(self, bus, result):
        try:
            bus.call_finish(result)
        except GLib.Error:
            with self.lock:
                self.subscribed = False
                self.values.clear()

    def read(self):
        with self.lock:
            now = time.monotonic()
            self.lease = now + 12
            if not self.subscribed:
                self.subscribed = True
                GLib.idle_add(self.subscribe)
            current = {key: value for key, (value, stamp) in self.values.items() if now - stamp < 6}
            readings = numeric_readings({name: current.get(sensor) for sensor, name in SENSORS.items()})
            if not any(percentage(current.get(sensor)) is not None for sensor in self.gpu_sensors):
                readings["gpu"] = None
            return readings

    def tick(self):
        with self.lock:
            if self.subscribed and time.monotonic() >= self.lease:
                self.call("unsubscribe")
                self.subscribed = False
                self.values.clear()


class Link:
    def __init__(self, directory, sensor_read, *, address="0.0.0.0", port=net.PORT, interfaces=None):
        self.directory = directory
        self.inbox = directory / "inbox"
        self.pem = directory / "identity.pem"
        self.peers_path = directory / "peers.json"
        self.id = net.identity(self.pem)
        self.inbox.mkdir(mode=0o700, exist_ok=True)
        for path in self.inbox.glob(".part-*"):
            path.unlink(missing_ok=True)
        self.address, self.port = address, port
        self.interfaces = net.lan_interfaces() if interfaces is None else interfaces
        self.sensor_read = sensor_read
        self.lock = RLock()
        self.closed = Event()
        self.discovered = {}
        self.connected = {}
        self.metrics = {}
        self.texts = {}
        self.active_files = {}
        self.events = {}
        self.error = ""
        self.avahi = set()
        self.public_tls = net.tls(self.pem, server=True)
        self.peers = core.read_json(self.peers_path, {})
        self.permissions = {peer: {None: object()} for peer in self.peers}
        self.settings = settings_sync.SettingsSync(directory, peers=self.peers)
        self.settings_due = {}
        self.terminals = terminal.Terminals()
        self.projects = project_sync.Projects(directory, peers=self.peers)
        self.wake_info = wake.WakeInfo()
        self.server_tls = self.trust(self.peers)
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="link-client")
        self.terminal_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="link-terminal")
        self.jobs = set()
        self.servers = []
        self.connections = set()
        self.desktop = desktop_share.Desktop(self, directory)
        self.remote_desktop = remote_desktop.Remote(self)
        self.remote_codex = remote_codex.CodexRemote(self)
        self.remote_network = RemoteNetwork(self, directory)

    def trust(self, peers):
        return net.tls(self.pem, server=True, certificates=[peer["certificate"] for peer in peers.values()])

    def update_peers(self, peers):
        context = self.trust(peers)
        core.write_json(self.peers_path, peers)
        self.server_tls, self.peers = context, peers

    def start(self):
        try:
            self.servers.append(net.Server(self.address, self.port, self, public=True))
            self.servers.append(net.Server(self.address, self.port + 1, self))
        except BaseException:
            for server in self.servers:
                server.server_close()
            self.servers.clear()
            raise
        for server in self.servers:
            Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()
        self.remote_network.start()

    def stop(self):
        self.closed.set()
        with self.lock:
            for process in self.avahi:
                if process.poll() is None:
                    process.terminate()
            for connection in self.connections:
                net.shutdown(connection)
        self.remote_network.stop()
        self.remote_desktop.stop()
        self.remote_codex.stop()
        self.desktop.close()
        self.terminals.close_peer()
        for server in self.servers:
            server.shutdown()
            server.server_close()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.terminal_pool.shutdown(wait=False, cancel_futures=True)

    def watch_avahi(self, publish):
        command = (["avahi-publish", "-s", self.id, net.SERVICE, str(self.port)] if publish else
                   ["avahi-browse", "-prk", net.SERVICE])
        while not self.closed.is_set():
            try:
                with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as process:
                    # Separate children also lose their registrations when the systemd service exits.
                    with self.lock:
                        if self.closed.is_set():
                            process.terminate()
                        else:
                            self.avahi.add(process)
                    for line in process.stdout:
                        if publish:
                            continue
                        event = net.browse_event(line)
                        if event and event[0] != self.id:
                            self.discovery_event(*event)
                    with self.lock:
                        self.avahi.discard(process)
            except OSError:
                pass
            with self.lock:
                if not publish:
                    for peer, endpoints in tuple(self.discovered.items()):
                        for interface in tuple(endpoints):
                            if isinstance(interface, str):
                                self.discovery_event(peer, interface, None)
            self.closed.wait(5)

    def watch_unicast(self):
        seen = {}
        while not self.closed.is_set():
            interfaces = self.interfaces
            for interface in interfaces:
                if self.closed.is_set():
                    return
                marker = ("unicast", interface.ip)
                try:
                    for peer, host, address, port in discovery.query(interface):
                        if peer == self.id or self.closed.is_set():
                            continue
                        with self.lock:
                            self.discovery_event(peer, marker, (address, port, host.removesuffix(".local")))
                            if marker in self.discovered.get(peer, {}):
                                seen[peer, marker] = time.monotonic()
                except OSError:
                    continue
            active = {("unicast", interface.ip) for interface in interfaces}
            now = time.monotonic()
            for (peer, marker), stamp in tuple(seen.items()):
                if marker not in active or now - stamp > 15:
                    self.discovery_event(peer, marker, None)
                    del seen[peer, marker]
            self.closed.wait(3)

    def start_discovery(self):
        for publish in (False, True):
            Thread(target=self.watch_avahi, args=(publish,), daemon=True).start()
        Thread(target=self.watch_unicast, daemon=True).start()
        Thread(target=self.watch_broadcast, daemon=True).start()

    def watch_broadcast(self):
        # Broadcasts use the existing public port over UDP; every connection
        # still verifies the certificate over TLS, just as with Avahi.
        packet = discovery.beacon(self.id, socket.gethostname())
        while not self.closed.is_set():
            seen = {}
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
                    listener.bind((self.address, self.port))
                    listener.settimeout(1)
                    due = 0
                    while not self.closed.is_set():
                        now = time.monotonic()
                        if now >= due:
                            discovery.broadcast(self.interfaces, self.port, packet)
                            due = now + discovery.BEACON_INTERVAL
                        for (peer, marker), stamp in tuple(seen.items()):
                            if now - stamp > discovery.BEACON_LEASE or not net.on_link(self.interfaces, marker[1]):
                                self.discovery_event(peer, marker, None)
                                del seen[peer, marker]
                        try:
                            data, (address, _) = listener.recvfrom(256)
                        except TimeoutError:
                            continue
                        if not net.on_link(self.interfaces, address):
                            continue
                        result = discovery.parse_beacon(data)
                        if not result or result[0] == self.id:
                            continue
                        peer, name = result
                        marker = ("broadcast", address)
                        with self.lock:
                            self.discovery_event(peer, marker, (address, self.port, name))
                            if marker in self.discovered.get(peer, {}):
                                seen[peer, marker] = time.monotonic()
            except OSError:
                pass
            finally:
                for peer, marker in seen:
                    self.discovery_event(peer, marker, None)
            self.closed.wait(5)

    def discovery_event(self, peer, interface, endpoint):
        with self.lock:
            if endpoint:
                if len(self.discovered) >= 80 and peer not in self.discovered and peer not in self.peers:
                    return
                self.discovered.setdefault(peer, {})[interface] = endpoint
            elif peer in self.discovered:
                self.discovered[peer].pop(interface, None)
                if not self.discovered[peer]:
                    self.discovered.pop(peer)
                    self.connected.pop(peer, None)
                    self.metrics.pop(peer, None)
                    if peer not in self.peers:
                        self.events.pop(peer, None)

    def endpoints(self, peer):
        return list(dict.fromkeys(entry for entry in self.discovered.get(peer, {}).values()
                                  if net.on_link(self.interfaces, entry[0])))

    def state(self):
        conflicts = self.settings.view()
        project_conflicts = self.projects.view()
        with self.lock:
            paired_ids = tuple(self.peers)
        desktop_state, desktop_peers = self.desktop.view(paired_ids)
        with self.lock:
            now = time.monotonic()
            devices = []
            for peer in sorted(self.peers.keys() | self.discovered.keys()):
                endpoints = self.endpoints(peer)
                saved = self.peers.get(peer)
                if not (endpoints or saved):
                    continue
                status, stamp = self.connected.get(peer, ("", 0))
                readings, sampled = self.metrics.get(peer, ({}, 0))
                devices.append({
                    "id": peer, "name": saved["name"] if saved else endpoints[0][2],
                    "paired": saved is not None, "available": bool(endpoints),
                    "allowed": saved["allowed"] if saved else [],
                    "status": status if endpoints and now - stamp < 14 else "",
                    "metrics": readings if endpoints and now - sampled < 14 else {},
                    "hasText": peer in self.texts,
                    "busy": any((action, peer) in self.jobs for action in ("pair", "sendText", "sendFile", "syncSettings", "resolveSettings",
                                                                          "syncProject", "resolveProject", "openProject")),
                    "event": self.events.get(peer, ""),
                    "settingsCategories": saved.get("settings", {}).get("categories", []) if saved else [],
                    "settingsAuto": saved.get("settings", {}).get("automatic", False) if saved else False,
                    "settingsConflicts": {category: value for category, value in conflicts.get(peer, {}).items()
                                          if category in saved.get("settings", {}).get("categories", [])} if saved else {},
                    "sharedProjects": [{"name": name, "path": path,
                                        "limits": saved.get("projectLimits", {}).get(name, project_sync.DEFAULT_LIMITS)}
                                       for name, path in saved.get("projects", {}).items()] if saved else [],
                    "projectConflicts": {name: value for name, value in project_conflicts.get(peer, {}).items()
                                         if name in saved.get("projects", {})} if saved else {},
                    "canWake": bool(saved.get("wake")) if saved else False,
                    "desktopOptions": saved.get("desktop", {}) if saved else {},
                    **desktop_peers.get(peer, {}),
                })
            return {"id": self.id, "version": LINK_VERSION, "devices": devices, "discovery": len(self.avahi) == 2,
                    "error": self.error, "desktop": desktop_state, "remote": self.remote_desktop.view(),
                    "remoteNetwork": self.remote_network.view(), "remoteCodex": self.remote_codex.view()}

    def require(self, peer, cap=None, ticket=None):
        allowed = self.peers.get(peer)
        if (self.closed.is_set() or not allowed or (cap is not None and cap not in allowed["allowed"])
                or (ticket is not None and ticket != self.ticket(peer, cap))):
            raise net.Rejected(403, "El equipo receptor no ha autorizado esta capacidad.")
        return allowed

    def ticket(self, peer, cap):
        tokens = self.permissions.get(peer, {})
        return tokens.get(None), tokens.get(cap)

    def pair(self, peer, code):
        deadline = time.monotonic() + net.TIMEOUT
        if code.replace("-", "").replace(" ", "").upper() != peer:
            raise ValueError("El código no coincide con el que anuncia el equipo seleccionado.")
        with self.lock:
            endpoints = self.endpoints(peer)
        for address, port, host in endpoints:
            try:
                cert = net.public_certificate(address, port, peer, deadline)
                # Validate that the PEM can be installed before persisting it.
                with self.lock:
                    if peer not in self.peers and not self.closed.is_set():
                        if len(self.peers) >= 32:
                            raise ValueError("Se alcanzó el máximo de 32 equipos emparejados.")
                        self.update_peers(self.peers | {peer: {"name": host, "certificate": cert, "allowed": []}})
                        self.permissions[peer] = {None: object()}
                return
            except OSError:
                continue
        net.time_remaining(deadline)
        raise ValueError("El equipo no responde para emparejarse.")

    def local(self, action, peer, value):
        if action == "remoteNetwork":
            self.remote_network.configure(json.loads(value))
            self.remote_desktop.stop()
            self.remote_codex.stop()
            return
        if action == "remotePair":
            data = json.loads(value)
            if not isinstance(data, dict):
                raise ValueError("Identidad móvil inválida.")
            certificate, name = data.get("certificate", ""), data.get("name", "")
            if not isinstance(certificate, str) or len(certificate) > 4096 or not isinstance(name, str) or not 1 <= len(name) <= 120 or not name.isprintable():
                raise ValueError("Identidad móvil inválida.")
            if certificate.count(net.PEM_END) != 1 or "PRIVATE KEY" in certificate:
                raise ValueError("Se requiere únicamente el certificado público.")
            if not net.DEVICE.fullmatch(peer) or peer == self.id or net.device_id(ssl.PEM_cert_to_DER_cert(certificate)) != peer:
                raise ValueError("El certificado no coincide con el código del teléfono.")
            with self.lock:
                if peer not in self.peers:
                    if len(self.peers) >= 32:
                        raise ValueError("Se alcanzó el máximo de 32 equipos emparejados.")
                    self.update_peers(self.peers | {peer: {"name": name, "certificate": certificate, "allowed": []}})
                    self.permissions[peer] = {None: object()}
            return
        if action == "remoteStop":
            self.remote_desktop.stop(peer)
            self.remote_codex.stop(peer)
            return
        if not net.DEVICE.fullmatch(peer) or peer == self.id:
            raise ValueError("Equipo inválido.")
        if action == "forget":
            with self.lock:
                self.require(peer)
                self.update_peers({key: info for key, info in self.peers.items() if key != peer})
                self.permissions.pop(peer, None)
                self.settings_due.pop(peer, None)
                for cache in (self.texts, self.metrics, self.connected, self.events):
                    cache.pop(peer, None)
            self.settings.forget(peer)
            self.terminals.close_peer(peer)
            self.projects.forget(peer)
            self.remote_desktop.stop(peer)
            self.remote_desktop.forget(peer)
            self.remote_codex.stop(peer)
            self.desktop.revoke(peer, forget=True)
            return
        if action == "desktopLayout":
            self.desktop.move(peer, json.loads(value))
            return
        if action in ("inputOptions", "audioOptions"):
            capability = "input" if action == "inputOptions" else "audio"
            options = desktop_share.configuration(json.loads(value), capability)
            if not options["enabled"]:
                options["automatic"] = False
            with self.lock:
                saved = self.require(peer, capability) if options["enabled"] else self.require(peer)
                if capability == "audio" and options["automatic"] and any(
                        name != peer and "audio" in other["allowed"] and other.get("desktop", {}).get("audio", {}).get("automatic")
                        for name, other in self.peers.items()):
                    raise ValueError("Solo un equipo puede tener audio automático habilitado.")
            self.desktop.enable(peer, capability, options)
            try:
                with self.lock:
                    current = self.require(peer, capability) if options["enabled"] else self.require(peer)
                    data = current.get("desktop", {}) | {capability: options}
                    self.update_peers(self.peers | {peer: current | {"desktop": data}})
            except (OSError, ValueError):
                self.desktop.revoke(peer, capability)
                raise
            return
        if action == "releaseInput":
            self.desktop.input.recover_local()
            return
        if action in ("shareProject", "unshareProject"):
            if action == "shareProject":
                data = json.loads(value)
                if not isinstance(data, dict):
                    raise ValueError("Proyecto inválido.")
                alias = project_sync.alias_name(data.get("project"))
                root = project_sync.project_root(data.get("path"))
                new_limits = project_sync.validate_limits(data["limits"]) if "limits" in data else None
            else:
                alias, root = project_sync.alias_name(value), None
                new_limits = None
            with self.projects.lock, self.lock:
                saved = self.require(peer)
                mappings = dict(saved.get("projects", {}))
                limits = dict(saved.get("projectLimits", {}))
                previous = mappings.get(alias)
                if root is None:
                    mappings.pop(alias, None)
                    limits.pop(alias, None)
                else:
                    if len(mappings) >= 20 and alias not in mappings:
                        raise ValueError("Se alcanzó el límite de proyectos compartidos.")
                    project_sync.register(root)
                    mappings[alias] = str(root)
                    if new_limits is not None:
                        limits[alias] = new_limits
                if previous != mappings.get(alias):
                    self.projects.forget(peer, alias)
                self.update_peers(self.peers | {peer: saved | {"projects": mappings, "projectLimits": limits}})
                self.permissions[peer]["projects"] = object()
            return
        if action == "projectLimits":
            data = json.loads(value)
            if not isinstance(data, dict):
                raise ValueError("Límites de proyecto inválidos.")
            alias = project_sync.alias_name(data.get("project"))
            limits = project_sync.validate_limits(data.get("limits"))
            with self.lock:
                saved = self.require(peer)
                if alias not in saved.get("projects", {}):
                    raise ValueError("Proyecto no compartido.")
                updated = saved.get("projectLimits", {}) | {alias: limits}
                self.update_peers(self.peers | {peer: saved | {"projectLimits": updated}})
                self.permissions[peer]["projects"] = object()
            return
        if action in ("allow", "revoke"):
            if value not in CAPABILITIES:
                raise ValueError("Capacidad inválida.")
            with self.lock:
                saved = self.require(peer)
                allowed = set(saved["allowed"])
                allowed.add(value) if action == "allow" else allowed.discard(value)
                updated = saved | {"allowed": sorted(allowed)}
                if action == "revoke" and value in desktop_share.CAPS:
                    options = saved.get("desktop", {})
                    updated["desktop"] = options | {value: options.get(value, {}) | {"enabled": False, "automatic": False}}
                self.update_peers(self.peers | {peer: updated})
                if action == "revoke":
                    self.permissions[peer][value] = object()
                    if value == "clipboard":
                        self.texts.pop(peer, None)
            if action == "revoke" and value in remote_codex.CAPS:
                self.remote_codex.stop(peer)
            if action == "revoke" and value in remote_desktop.CAPS:
                self.remote_desktop.stop(peer, value)
                self.remote_desktop.forget(peer)
            if action == "revoke" and value == "terminal":
                self.terminals.close_peer(peer)
            if action == "revoke" and value in desktop_share.CAPS:
                self.desktop.revoke(peer, value)
            if value == "clipboardSync":
                self.desktop.input.clipboard_permission_changed(peer)
            return
        with self.lock:
            if action == "openTerminal":
                self.require(peer)
                if not self.endpoints(peer):
                    raise ValueError("El equipo no aparece en la red local.")
                core.spawn("konsole", "--separate", "--hold", "-e", sys.executable,
                           str(Path(__file__).with_name("niebla_link_terminal_client.py")), peer)
                return
            if action == "settingsOptions":
                saved = self.require(peer)
                options = json.loads(value)
                if not isinstance(options, dict) or type(options.get("automatic")) is not bool:
                    raise ValueError("Opciones de sincronización inválidas.")
                options = {"categories": settings_sync.selection(options.get("categories")),
                           "automatic": options["automatic"]}
                self.update_peers(self.peers | {peer: saved | {"settings": options}})
                self.permissions[peer]["settings"] = object()
                self.settings_due.pop(peer, None)
                return
            if action not in {"pair", "monitor", "sendText", "sendFile", "syncSettings", "resolveSettings",
                              "syncProject", "resolveProject", "openProject", "wake"}:
                raise ValueError("Operación inválida.")
            if action != "pair":
                self.require(peer)
            job = (action, peer)
            if job in self.jobs and action == "monitor":
                return
            if action in ("syncSettings", "resolveSettings") and any(
                    (name, peer) in self.jobs for name in ("syncSettings", "resolveSettings")):
                raise ValueError("Ya hay una sincronización de ajustes en curso.")
            if action in ("syncProject", "resolveProject", "openProject") and any(
                    (name, peer) in self.jobs for name in ("syncProject", "resolveProject", "openProject")):
                raise ValueError("Ya hay una operación de proyectos en curso.")
            if job in self.jobs or len(self.jobs) >= (2 if action == "monitor" else 6):
                raise ValueError("Hay otras operaciones en curso.")
            self.jobs.add(job)
            self.pool.submit(self.work, action, peer, value, self.ticket(peer, None))

    def settings_authorize(self, peer, categories, ticket=None):
        with self.lock:
            saved = self.require(peer, "settings", ticket)
            if not set(categories) <= set(saved.get("settings", {}).get("categories", [])):
                raise net.Rejected(403, "La categoría no está autorizada para este equipo.")

    def exchange_settings(self, peer, value, resolve, identity_ticket):
        with self.lock:
            self.require(peer, ticket=identity_ticket)
            ticket = self.ticket(peer, "settings")
        if resolve:
            spec = json.loads(value)
            if (not isinstance(spec, dict) or spec.get("choice") not in ("local", "remote")
                    or spec.get("category") not in settings_sync.CATEGORIES):
                raise ValueError("Resolución inválida.")
            categories = [spec["category"]]
            spec["local"] = settings_sync.validate(categories[0], spec.get("local"))
            spec["remote"] = settings_sync.validate(categories[0], spec.get("remote"))
        else:
            spec = None
            categories = settings_sync.selection(json.loads(value))

        def authorize():
            self.settings_authorize(peer, categories, ticket)

        def request(method, path, data=None):
            authorize()
            return self.request(peer, method, path, json.dumps(data).encode() if data is not None else None,
                                ticket=identity_ticket, deadline=time.monotonic() + 45, response_timeout=40)

        changed = self.settings.synchronize(peer, categories, request, authorize, spec)
        return f"Sincronización de Niebla completada. Categorías actualizadas: {changed}."

    def auto_settings(self, now):
        with self.lock:
            for peer, saved in self.peers.items():
                options = saved.get("settings", {})
                if ("settings" not in saved["allowed"] or not options.get("automatic") or not options.get("categories")
                        or now < self.settings_due.get(peer, 0) or not self.endpoints(peer)):
                    continue
                job = ("syncSettings", peer)
                if job in self.jobs or ("resolveSettings", peer) in self.jobs or len(self.jobs) >= 6:
                    continue
                self.settings_due[peer] = now + 30
                self.jobs.add(job)
                self.pool.submit(self.work, "syncSettings", peer, json.dumps(options["categories"]), self.ticket(peer, None))

    def terminal_request(self, peer, action, value):
        if action not in terminal.ACTIONS:
            raise ValueError("Operación de terminal inválida.")
        with self.lock:
            self.require(peer)
            ticket = self.ticket(peer, None)
        return self.request(peer, "POST", f"/v1/terminal/{action}", value.encode(), ticket=ticket)

    def remember_wake(self, peer, result, ticket):
        try:
            targets = wake.validate_targets(result.get("wake", []))
        except (TypeError, ValueError):
            targets = []
        with self.lock:
            saved = self.require(peer, ticket=ticket)
            if saved.get("wake", []) != targets:
                self.update_peers(self.peers | {peer: saved | {"wake": targets}})

    def project_root(self, peer, alias, ticket, expected=None):
        project_sync.alias_name(alias)
        with self.lock:
            saved = self.require(peer, "projects", ticket)
            location = saved.get("projects", {}).get(alias)
        if location is None or (expected is not None and str(expected) != location):
            raise net.Rejected(403, "El proyecto no está compartido con este equipo.")
        root = project_sync.project_root(location)
        if str(root) != location:
            raise net.Rejected(409, "La ubicación del proyecto cambió.")
        return root

    def project_limits(self, peer, alias, ticket):
        with self.lock:
            saved = self.require(peer, "projects", ticket)
            if alias not in saved.get("projects", {}):
                raise net.Rejected(403, "El proyecto no está compartido con este equipo.")
            return project_sync.validate_limits(saved.get("projectLimits", {}).get(alias, project_sync.DEFAULT_LIMITS))

    def exchange_project(self, peer, action, value, identity_ticket):
        with self.lock:
            self.require(peer, ticket=identity_ticket)
            ticket = self.ticket(peer, "projects")
        spec = json.loads(value) if action == "resolveProject" else None
        if action == "resolveProject":
            if (not isinstance(spec, dict) or spec.get("choice") not in ("local", "remote")
                    or not {"local", "remote"} <= spec.keys()):
                raise ValueError("Resolución de proyecto inválida.")
            project_sync.relative_path(spec.get("path"))
            for side in ("local", "remote"):
                if spec[side] is not None:
                    project_sync.validate_entry(spec[side])
        alias = project_sync.alias_name(spec.get("project") if spec is not None else value)
        root = self.project_root(peer, alias, ticket)
        limits = self.project_limits(peer, alias, ticket)

        def authorize():
            self.project_root(peer, alias, ticket, root)

        def request(path, data):
            authorize()
            return self.request(peer, "POST", path, json.dumps(data, ensure_ascii=False).encode(),
                                ticket=identity_ticket, deadline=time.monotonic() + TRANSFER_TIMEOUT, response_timeout=60,
                                response_limit=project_sync.PROJECT_JSON_LIMIT)

        def download(name, expected, target, effective, previous, resolving):
            authorize()
            data = {"project": alias, "path": name, "entry": expected, "limits": effective,
                    "previous": previous, "resolve": resolving}
            self.request(peer, "POST", "/v1/projects/read", json.dumps(data, ensure_ascii=False).encode(),
                         ticket=identity_ticket, deadline=time.monotonic() + TRANSFER_TIMEOUT,
                         download=(target, expected["size"], authorize), response_timeout=60)

        def upload(name, previous, entry, staged, preserve, effective):
            authorize()
            deadline = time.monotonic() + TRANSFER_TIMEOUT
            headers = {"Content-Length": str(entry["size"]), "X-Niebla-Project": quote(alias, safe=""),
                       "X-Niebla-Relative": quote(name, safe=""), "X-Niebla-Previous": json.dumps(previous),
                       "X-Niebla-Entry": json.dumps(entry), "X-Niebla-Preserve": "true" if preserve else "false",
                       "X-Niebla-Limits": json.dumps(effective)}
            self.request(peer, "POST", "/v1/projects/write", staged.chunks(deadline), headers,
                         ticket=identity_ticket, deadline=deadline, response_timeout=60)

        if action == "openProject":
            request("/v1/projects/open", {"project": alias})
            return f"Proyecto abierto en el otro equipo: {alias}."
        updated, conflicts, excluded = self.projects.synchronize(peer, alias, root, request, download, upload,
                                                                authorize, spec, limits)
        return f"Proyecto {alias}: {updated} archivos sincronizados, {conflicts} conflictos y {excluded} exclusiones."

    def work(self, action, peer, value, ticket):
        try:
            if action == "pair":
                self.pair(peer, value)
                message = "Identidad verificada. Confirma el código también en el otro equipo."
            elif action == "monitor":
                self.desktop.request_geometry()
                deadline = time.monotonic() + net.TIMEOUT
                try:
                    result = self.request(peer, "GET", "/v1/metrics", ticket=ticket, deadline=deadline)
                    readings = numeric_readings(result)
                except net.Rejected as error:
                    if error.code != 403:
                        raise
                    result = self.request(peer, "GET", "/v1/status", ticket=ticket, deadline=deadline)
                    readings = {}
                self.remember_wake(peer, result, ticket)
                self.desktop.remember_geometry(peer, result)
                with self.lock:
                    if peer in self.peers:
                        self.metrics[peer] = (readings, time.monotonic())
                        self.connected[peer] = ("online", time.monotonic())
                return
            elif action == "sendText":
                if not safe_text(value):
                    raise ValueError("Texto excluido por el filtro de privacidad o el límite de tamaño.")
                deadline = time.monotonic() + net.TIMEOUT
                self.request(peer, "GET", "/v1/clipboard", ticket=ticket, deadline=deadline)
                self.request(peer, "POST", "/v1/clipboard", json.dumps(value, ensure_ascii=False).encode(),
                             ticket=ticket, deadline=deadline)
                message = "Texto entregado."
            elif action in ("syncSettings", "resolveSettings"):
                message = self.exchange_settings(peer, value, action == "resolveSettings", ticket)
            elif action in ("syncProject", "resolveProject", "openProject"):
                message = self.exchange_project(peer, action, value, ticket)
            elif action == "wake":
                with self.lock:
                    saved = self.require(peer, ticket=ticket)
                    targets = saved.get("wake", [])
                count = wake.send(targets, self.interfaces)
                message = f"Paquete de encendido enviado por {count} interfaz(es)."
            else:
                self.send_file(peer, value, ticket)
                message = "Archivo entregado."
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, http.client.HTTPException) as error:
            if action == "monitor":
                with self.lock:
                    self.metrics.pop(peer, None)
                    if peer in self.peers:
                        self.connected[peer] = ("unreachable", time.monotonic())
                return
            message = str(error) if isinstance(error, ValueError) else "Se interrumpió la conexión con el equipo."
        finally:
            with self.lock:
                self.jobs.discard((action, peer))
        with self.lock:
            if peer in self.peers or action == "pair":
                self.events[peer] = message

    def request(self, peer, method, path, body=None, headers=None, ticket=None, *, deadline=None, download=None,
                response_timeout=net.TIMEOUT, response_limit=net.MAX_JSON):
        if deadline is None:
            deadline = time.monotonic() + net.TIMEOUT
        with self.lock:
            saved = self.require(peer, ticket=ticket)
            endpoints = self.endpoints(peer)
        if not endpoints:
            raise ValueError("El equipo no aparece en la red local.")
        with ExitStack() as stack:
            for address, port, _ in endpoints:
                try:
                    connection = stack.enter_context(net.peer_connection(address, port + 1, self.pem,
                                                                         saved["certificate"], peer, deadline))
                    break
                except OSError:
                    continue
            else:
                net.time_remaining(deadline)
                raise ValueError("El otro equipo no responde o todavía no confirmó el emparejamiento.")
            with self.lock:
                self.require(peer, ticket=ticket)
                secured = connection.sock
                self.connections.add(secured)
                stack.callback(self.release_connection, secured)
            connection.request(method, path, body=body, headers=headers or {})
            connection.sock.settimeout(min(response_timeout, net.time_remaining(deadline)))
            with connection.getresponse() as response:
                if download is not None and response.status == 200:
                    target, size, authorize = download
                    if not 0 <= size <= net.MAX_FILE or response.getheader("Content-Length") != str(size):
                        raise ValueError("Longitud de archivo remoto inválida.")
                    remaining = size
                    while remaining:
                        authorize()
                        net.time_remaining(deadline)
                        chunk = response.read(min(CHUNK, remaining))
                        if not chunk:
                            raise ValueError("Archivo remoto incompleto.")
                        target.write(chunk)
                        remaining -= len(chunk)
                    return {}
                raw = response.read(response_limit + 1)
            net.time_remaining(deadline)
            if len(raw) > response_limit:
                raise ValueError("Respuesta demasiado grande.")
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError("Respuesta inválida.")
            if response.status != 200:
                if response.status == 413:
                    raise net.Rejected(413, "La operación supera los límites autorizados de tamaño o cantidad de archivos.")
                raise net.Rejected(response.status, "La operación fue rechazada por el equipo receptor." if
                                   response.status != 403 else "El equipo receptor no ha autorizado esta capacidad.")
            return value

    def release_connection(self, connection):
        with self.lock:
            self.connections.discard(connection)

    def take_text(self, peer):
        with self.lock:
            self.require(peer, "clipboard")
            entry = self.texts.pop(peer, None)
            return entry[0] if entry and entry[1] > time.monotonic() else ""

    def send_file(self, peer, value, ticket=None):
        source = safe_source(value)
        self.request(peer, "GET", "/v1/file", ticket=ticket)
        with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > net.MAX_FILE:
                raise ValueError("El archivo debe ser regular y ocupar como máximo 512 MiB.")
            # Stage a bounded, validated snapshot before sending bytes to a peer.
            with tempfile.TemporaryFile(dir=self.directory) as staged:
                self.copy_file(file, staged, info.st_size, peer, ticket=ticket)
                staged.seek(0)
                deadline = time.monotonic() + TRANSFER_TIMEOUT
                self.request(peer, "POST", "/v1/file", body=self.outgoing(staged, peer, ticket, deadline), headers={
                    "Content-Length": str(info.st_size), "X-Niebla-Filename": quote(source.name, safe=""),
                }, ticket=ticket, deadline=deadline)

    def outgoing(self, file, peer, ticket, deadline):
        while chunk := file.read(CHUNK):
            with self.lock:
                self.require(peer, ticket=ticket)
            net.time_remaining(deadline)
            yield chunk

    def copy_file(self, source, target, remaining, peer, cap=None, ticket=None):
        tail = ""
        deadline = time.monotonic() + TRANSFER_TIMEOUT
        while remaining:
            with self.lock:
                self.require(peer, cap, ticket)
            if time.monotonic() > deadline:
                raise ValueError("La transferencia agotó el tiempo disponible.")
            raw = source.read1(min(CHUNK, remaining))
            if not raw:
                raise ValueError("Archivo incompleto.")
            candidate = tail + raw.decode("utf-8", errors="replace")
            if CREDENTIAL.search(candidate):
                raise net.Rejected(422, "El archivo contiene indicios de credenciales o claves privadas.")
            tail = candidate[-1024:]
            target.write(raw)
            remaining -= len(raw)

    def receive_file(self, request, peer, ticket):
        size = request.length(net.MAX_FILE)
        name = unquote(request.headers.get("X-Niebla-Filename", ""), errors="strict")
        if not safe_name(name):
            raise net.Rejected(422, "Nombre de archivo excluido o inválido.")
        with self.lock:
            saved = self.require(peer, "files", ticket)
            files = [file for file in self.inbox.iterdir() if not file.name.startswith(".")]
            used = sum(file.stat().st_size for file in files if file.is_file())
            if (len(files) + len(self.active_files) >= 128 or len(self.active_files) >= 3
                    or used + sum(self.active_files.values()) + size > MAX_INBOX):
                raise net.Rejected(507, "La bandeja de archivos está llena u ocupada.")
            token = uuid.uuid4().hex
            self.active_files[token] = size
        try:
            with tempfile.NamedTemporaryFile(dir=self.inbox, prefix=".part-", delete=False) as output:
                temp = Path(output.name)
                try:
                    self.copy_file(request.rfile, output, size, peer, "files", ticket)
                    output.flush()
                    with self.lock:
                        self.require(peer, "files", ticket)
                        try:
                            os.link(temp, self.inbox / name)
                        except FileExistsError:
                            os.link(temp, self.inbox / f"{token[:12]}-{name}")
                        self.events[peer] = f"Archivo recibido de {saved['name']}: {name}"
                finally:
                    temp.unlink(missing_ok=True)
        finally:
            with self.lock:
                self.active_files.pop(token, None)
        return {}

    def remote_project(self, request, peer, ticket):
        action = request.path.rsplit("/", 1)[1]
        if action == "write":
            alias = unquote(request.headers.get("X-Niebla-Project", ""), errors="strict")
            name = unquote(request.headers.get("X-Niebla-Relative", ""), errors="strict")
            previous = json.loads(request.headers.get("X-Niebla-Previous", "null"))
            item = project_sync.validate_entry(json.loads(request.headers.get("X-Niebla-Entry", "null")))
            if previous is not None:
                project_sync.validate_entry(previous)
            offered = json.loads(request.headers.get("X-Niebla-Limits", "null"))
        else:
            data = request.json_body(project_sync.PROJECT_JSON_LIMIT if action == "ack" else net.MAX_JSON)
            if not isinstance(data, dict):
                raise ValueError("Proyecto inválido.")
            alias = data.get("project")
            offered = data.get("limits")
        root = self.project_root(peer, alias, ticket)
        limits = project_sync.negotiated_limits(self.project_limits(peer, alias, ticket), offered)

        def authorize():
            self.project_root(peer, alias, ticket, root)

        if action == "write":
            preserve = request.headers.get("X-Niebla-Preserve") == "true"

            def authorize_write():
                authorize()
                self.projects.guard_conflict(peer, alias, name, previous, item, preserve)

            def receive(target):
                size = request.length(net.MAX_FILE)
                if size != item["size"]:
                    raise ValueError("Longitud de archivo inválida.")
                self.copy_file(request.rfile, target, size, peer, "projects", ticket)

            self.projects.install(root, name, previous, item, receive, authorize_write,
                                  preserve=preserve, limits=limits)
        elif action == "manifest":
            return project_sync.manifest(root, authorize, limits)
        elif action == "read":
            name = data.get("path")
            expected = project_sync.validate_entry(data.get("entry"))
            previous = data.get("previous")
            if previous is not None:
                project_sync.validate_entry(previous)
            if type(data.get("resolve", False)) is not bool:
                raise ValueError("Resolución de archivo inválida.")
            def authorize_read():
                authorize()
                self.projects.guard_conflict(peer, alias, name, previous, expected, data.get("resolve", False))

            authorize_read()
            project_sync.check_capacity(root, name, None, authorize_read, limits)
            return self.projects.stage(root, name, expected, authorize_read)
        elif action == "ack":
            entries = project_sync.validate_manifest({"files": data.get("files")}, limits)
            for name, item in entries.items():
                if project_sync.entry(root, name, authorize) != item:
                    raise net.Rejected(409, "El proyecto cambió antes de confirmar la sincronización.")
            authorize()
            self.projects.remember(peer, alias, entries, authorize)
        elif action == "open":
            authorize()
            core.spawn(str(core.HOME / ".local/bin/niebla-projects"), "--continuity", str(root))
        return {}

    def remote(self, request, peer, method):
        if request.path.startswith("/v1/remote/codex/"):
            return self.remote_codex.request(request, peer, method)
        if request.path.startswith("/v1/remote/"):
            return self.remote_desktop.request(request, peer, method)
        actions = {("GET", "/v1/status"): None, ("GET", "/v1/metrics"): "metrics",
                   ("GET", "/v1/clipboard"): "clipboard", ("POST", "/v1/clipboard"): "clipboard",
                   ("GET", "/v1/file"): "files",
                   ("POST", "/v1/file"): "files", ("GET", "/v1/settings"): "settings",
                   ("POST", "/v1/settings"): "settings"}
        actions.update({("POST", f"/v1/terminal/{action}"): "terminal" for action in terminal.ACTIONS})
        actions.update({("POST", f"/v1/projects/{action}"): "projects" for action in ("manifest", "read", "write", "ack", "open")})
        try:
            cap = actions[(method, request.path)]
        except KeyError:
            raise net.Rejected(404, "Operación desconocida.") from None
        with self.lock:
            saved = self.require(peer, cap)
            ticket = self.ticket(peer, cap)
            if cap == "settings":
                categories = self.peers[peer].get("settings", {}).get("categories", [])
            wake_allowed = "wake" in saved["allowed"]
            input_allowed = "input" in saved["allowed"]
        if cap in (None, "metrics"):
            response = self.sensor_read() if cap == "metrics" else {}
            if wake_allowed:
                targets = self.wake_info.get()
                with self.lock:
                    saved = self.require(peer, cap, ticket)
                    if "wake" in saved["allowed"]:
                        response = response | {"wake": targets}
            if input_allowed:
                geometry = self.desktop.advertised_screens()
                with self.lock:
                    saved = self.require(peer, cap, ticket)
                    if "input" in saved["allowed"]:
                        response = response | {"screens": geometry}
            return response
        if cap == "terminal":
            def authorize():
                with self.lock:
                    self.require(peer, "terminal", ticket)

            return self.terminals.handle(peer, request.path.rsplit("/", 1)[1], request.json_body(), ticket, authorize)
        if cap == "projects":
            try:
                return self.remote_project(request, peer, ticket)
            except subprocess.SubprocessError as error:
                raise net.Rejected(409, "No se pudo leer el proyecto compartido.") from error
        if cap == "settings":
            if method == "GET":
                values = self.settings.snapshot(categories)
                self.settings_authorize(peer, categories, ticket)
                return {"values": values}
            data = request.json_body()
            if not isinstance(data, dict) or data.get("category") not in categories:
                raise net.Rejected(403, "Categoría no autorizada.")
            category = data["category"]
            if any(type(data.get(flag, False)) is not bool for flag in ("resolve", "check")):
                raise ValueError("Confirmación de sincronización inválida.")
            source = data.get("source")
            if source is not None and (not isinstance(source, str) or not project_sync.DIGEST.fullmatch(source)):
                raise ValueError("Huella de configuración inválida.")
            try:
                self.settings.apply(peer, category, data.get("expected"), data.get("value"),
                                    lambda: self.settings_authorize(peer, [category], ticket),
                                    resolving=data.get("resolve", False), check=data.get("check", False), source=source)
            except (RuntimeError, subprocess.SubprocessError) as error:
                raise net.Rejected(409, "El equipo no pudo aplicar la configuración.") from error
            return {}
        if cap == "clipboard" and method == "POST":
            text = request.json_body()
            if not safe_text(text):
                raise net.Rejected(422, "Texto excluido por el filtro de privacidad o el límite de tamaño.")
            with self.lock:
                self.require(peer, cap, ticket)
                self.texts[peer] = (text, time.monotonic() + 300)
                self.events[peer] = "Texto recibido. Puedes copiarlo durante cinco minutos."
        if cap == "files" and method == "POST":
            return self.receive_file(request, peer, ticket)
        return {}


class Session:
    def __init__(self):
        self.loop = GLib.MainLoop()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.sensors = Sensors(self.bus)
        self.bus.signal_subscribe("org.freedesktop.ScreenSaver", "org.freedesktop.ScreenSaver",
                                  "ActiveChanged", None, None, Gio.DBusSignalFlags.NONE, self.desktop_inactive)
        try:
            self.system_bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
            self.system_bus.signal_subscribe("org.freedesktop.login1", "org.freedesktop.login1.Manager",
                                             "PrepareForSleep", "/org/freedesktop/login1", None,
                                             Gio.DBusSignalFlags.NONE, self.desktop_inactive)
        except GLib.Error:
            self.system_bus = None
        self.link = Link(core.STATE / "link", self.sensors.read)
        self.introspection = Gio.DBusNodeInfo.new_for_xml(XML)
        self.bus.register_object(PATH, self.introspection.interfaces[0], self.dispatch, self.property, None)
        self.previous = ""
        self.refresh_count = 0
        self.exit_code = 0
        self.owner = Gio.bus_own_name_on_connection(self.bus, NAME, Gio.BusNameOwnerFlags.DO_NOT_QUEUE,
                                                    self.ready, self.lost)

    def desktop_inactive(self, _bus, _sender, _path, _interface, _signal, parameters):
        if parameters.unpack()[0]:
            self.link.remote_desktop.stop()

    def ready(self, *_args):
        try:
            self.link.start()
        except OSError as error:
            self.link.error = f"No se pudieron abrir los puertos de Niebla Link: {error.strerror}"
            self.tick()
            return
        self.link.start_discovery()
        GLib.timeout_add_seconds(1, self.tick)
        self.tick()

    def lost(self, *_args):
        self.exit_code = 1
        self.loop.quit()

    def tick(self):
        self.refresh_count += 1
        if self.refresh_count % 5 == 0:
            try:
                self.link.interfaces = net.lan_interfaces()
            except (OSError, ValueError, subprocess.SubprocessError):
                self.link.interfaces = ()
        with self.link.lock:
            now = time.monotonic()
            self.link.texts = {peer: entry for peer, entry in self.link.texts.items() if entry[1] > now}
        self.sensors.tick()
        self.link.auto_settings(now)
        self.link.terminals.expire(now)
        self.link.desktop.tick(now)
        self.link.remote_desktop.tick(now)
        self.link.remote_codex.tick(now)
        state = self.encode()
        if state != self.previous:
            self.previous = state
            self.bus.emit_signal(None, PATH, PROPERTIES, "PropertiesChanged",
                                 GLib.Variant("(sa{sv}as)", (NAME, {"State": GLib.Variant("s", state)}, [])))
        return GLib.SOURCE_CONTINUE

    def encode(self):
        return json.dumps(self.link.state(), ensure_ascii=False, separators=(",", ":"))

    def property(self, *_args):
        return GLib.Variant("s", self.encode())

    def dispatch(self, _bus, _sender, _path, _iface, method, parameters, reply):
        try:
            if method == "TakeText":
                reply.return_value(GLib.Variant("(s)", (self.link.take_text(*parameters.unpack()),)))
            elif method == "Terminal":
                task = self.link.terminal_pool.submit(self.link.terminal_request, *parameters.unpack())
                task.add_done_callback(lambda completed: GLib.idle_add(self.terminal_reply, reply, completed))
            else:
                self.link.local(*parameters.unpack())
                reply.return_value(None)
        except (OSError, ValueError) as error:
            reply.return_dbus_error(f"{NAME}.Error", str(error))

    def terminal_reply(self, reply, task):
        try:
            reply.return_value(GLib.Variant("(s)", (json.dumps(task.result()),)))
        except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
            reply.return_dbus_error(f"{NAME}.Error", str(error))
        return GLib.SOURCE_REMOVE

    def quit(self):
        self.loop.quit()
        return GLib.SOURCE_REMOVE

    def run(self):
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.quit)
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self.quit)
        try:
            self.loop.run()
        finally:
            self.link.stop()
            Gio.bus_unown_name(self.owner)
        return self.exit_code


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(Session().run())
