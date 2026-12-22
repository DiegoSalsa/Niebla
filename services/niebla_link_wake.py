# SPDX-License-Identifier: MIT
"""Wake-on-LAN for previously authenticated, same-LAN devices."""
from ipaddress import IPv4Interface
import json
from pathlib import Path
import re
import socket
import subprocess
from threading import RLock
from time import monotonic

MAC = re.compile(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}")


def mac_bytes(value):
    if not isinstance(value, str) or not MAC.fullmatch(value):
        raise ValueError("Dirección MAC inválida.")
    raw = bytes.fromhex(value.replace(":", ""))
    if raw == b"\0" * 6 or raw[0] & 1:
        raise ValueError("Dirección MAC no individual.")
    return raw


def magic_packet(value):
    return b"\xff" * 6 + mac_bytes(value) * 16


def validate_targets(value):
    if not isinstance(value, list) or len(value) > 8:
        raise ValueError("Información Wake-on-LAN inválida.")
    targets = []
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get("address"), str):
            raise ValueError("Información Wake-on-LAN inválida.")
        raw = mac_bytes(item.get("mac"))
        address = IPv4Interface(item["address"])
        if address.ip.is_multicast or address.ip.is_loopback or address.ip.is_unspecified:
            raise ValueError("Dirección local inválida.")
        targets.append({"mac": raw.hex(":"), "address": str(address)})
    return targets


def local_targets():
    listing = subprocess.run(["ip", "-j", "-4", "address", "show", "up"], capture_output=True, check=True, timeout=2)
    targets = []
    for interface in json.loads(listing.stdout):
        if not (Path("/sys/class/net") / interface["ifname"] / "device").exists():
            continue
        for address in interface.get("addr_info", []):
            if address.get("scope") in ("global", "link"):
                item = {"mac": interface.get("address"), "address": f"{address['local']}/{address['prefixlen']}"}
                try:
                    targets.extend(validate_targets([item]))
                except ValueError:
                    continue
    return targets[:8]


class WakeInfo:
    def __init__(self):
        self.lock = RLock()
        self.expires = 0
        self.targets = []

    def get(self):
        with self.lock:
            now = monotonic()
            if now >= self.expires:
                self.expires = now + 30
                try:
                    self.targets = local_targets()
                except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                    self.targets = []
            return list(self.targets)


def send(targets, interfaces):
    sent = set()
    for target in validate_targets(targets):
        peer = IPv4Interface(target["address"])
        for source in interfaces:
            if (source.network.prefixlen >= 31 or peer.ip not in source.network or peer.ip == source.ip
                    or peer.ip in (source.network.network_address, source.network.broadcast_address)):
                continue
            broadcast = str(source.network.broadcast_address)
            key = (target["mac"], str(source.ip), broadcast)
            if key in sent:
                continue
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
                connection.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                connection.bind((str(source.ip), 0))
                connection.sendto(magic_packet(target["mac"]), (broadcast, 9))
            sent.add(key)
    if not sent:
        raise ValueError("No hay una interfaz local compatible con la última red del equipo.")
    return len(sent)
