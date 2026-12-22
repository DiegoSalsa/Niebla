# SPDX-License-Identifier: MIT
"""IPv4 LAN discovery when multicast answers fail to reach Avahi."""
import secrets
import socket
import struct
from time import monotonic

import niebla_link_transport as net

SERVICE = (b'_niebla-link', b'_tcp', b'local')
WIRE_NAME = b''.join(bytes([len(label)]) + label for label in SERVICE) + b'\0'
GROUP = ('224.0.0.251', 5353)
BEACON = b'NIEBLA-LINK/1 '
BEACON_INTERVAL = 3
BEACON_LEASE = 15


def beacon(identity, name):
    return BEACON + identity.encode('ascii') + b' ' + name[:100].encode('ascii', 'replace')


def parse_beacon(packet):
    if not packet.startswith(BEACON) or len(packet) > len(BEACON) + 153:
        return None
    identity, separator, name = packet[len(BEACON):].partition(b' ')
    try:
        identity, name = identity.decode('ascii'), name.decode('ascii')
    except UnicodeError:
        return None
    if separator and net.DEVICE.fullmatch(identity) and name and name.isprintable():
        return identity, name
    return None


def broadcast(interfaces, port, packet):
    for interface in interfaces:
        if interface.network.prefixlen >= 31:
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
                connection.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                connection.bind((str(interface.ip), 0))
                connection.sendto(packet, (str(interface.network.broadcast_address), port))
        except OSError:
            continue


def read_name(packet, offset):
    labels = []
    next_offset = None
    visited = set()
    while True:
        if offset in visited or offset >= len(packet):
            raise ValueError('Nombre DNS inválido')
        visited.add(offset)
        size = packet[offset]
        offset += 1
        if size == 0:
            return tuple(labels), next_offset or offset
        if size & 0xc0 == 0xc0:
            if offset >= len(packet):
                raise ValueError('Puntero DNS truncado')
            next_offset = next_offset or offset + 1
            offset = ((size & 0x3f) << 8) | packet[offset]
            continue
        if size > 63 or offset + size > len(packet):
            raise ValueError('Etiqueta DNS inválida')
        labels.append(packet[offset:offset + size].lower())
        offset += size


def parse_reply(packet, transaction, address):
    ident, flags, questions, answers, authority, additional = struct.unpack_from('!6H', packet)
    if ident != transaction or flags & 0xf80f != 0x8000 or questions + answers + authority + additional > 100:
        return []
    offset = 12
    for _ in range(questions):
        _, offset = read_name(packet, offset)
        offset += 4
    pointers, servers, addresses = set(), {}, set()
    for _ in range(answers + authority + additional):
        name, offset = read_name(packet, offset)
        kind, cls, ttl, size = struct.unpack_from('!HHIH', packet, offset)
        offset += 10
        end = offset + size
        if end > len(packet):
            raise ValueError('Registro DNS truncado')
        if cls & 0x7fff == 1 and ttl:
            if kind == 12 and name == SERVICE:
                target, finish = read_name(packet, offset)
                if finish == end and target[1:] == SERVICE:
                    pointers.add(target)
            elif kind == 33 and size >= 7:
                _, _, port = struct.unpack_from('!HHH', packet, offset)
                host, finish = read_name(packet, offset + 6)
                if finish == end and 0 < port < 65535:
                    servers[name] = (host, port)
            elif kind == 1 and size == 4 and socket.inet_ntoa(packet[offset:end]) == address:
                addresses.add(name)
        offset = end
    results = []
    for instance in pointers & servers.keys():
        fingerprint = instance[0].decode('ascii').upper()
        host, port = servers[instance]
        if not net.DEVICE.fullmatch(fingerprint) or not host or host not in addresses:
            continue
        hostname = b'.'.join(host).decode('ascii')
        if hostname.endswith('.local') and all(c.isalnum() or c in '.-_' for c in hostname):
            results.append((fingerprint, hostname, address, port))
    return results


def query(interface):
    transaction = secrets.randbits(16)
    packet = struct.pack('!6H', transaction, 0, 1, 0, 0, 0) + WIRE_NAME + struct.pack('!HH', 12, 1)
    own_address = str(interface.ip)
    # A query from an ephemeral port asks mDNS responders for a legacy unicast reply.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
        connection.bind((own_address, 0))
        connection.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(own_address))
        connection.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        connection.sendto(packet, GROUP)
        deadline = monotonic() + 1.2
        while monotonic() < deadline:
            connection.settimeout(max(0.01, deadline - monotonic()))
            try:
                reply, (address, port) = connection.recvfrom(4096)
            except TimeoutError:
                break
            if port != 5353 or address == own_address or not net.on_link((interface,), address):
                continue
            try:
                yield from parse_reply(reply, transaction, address)
            except (ValueError, UnicodeError, struct.error):
                continue
