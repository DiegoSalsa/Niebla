# SPDX-License-Identifier: MIT
"""Bounded, long-lived channels over Link's mutually authenticated LAN TLS."""
from collections import deque
from contextlib import contextmanager
import json
import select
import socket
import ssl
import struct
from threading import Event, RLock
from time import monotonic

import niebla_link_transport as net

HEADER = struct.Struct("!BI")
PING, CONTROL, AUDIO = 0, 1, 2
MAX_CONTROL = net.MAX_JSON + 512  # an input handover can include up to 64 KiB of escaped clipboard text
AUDIO_BYTES = 1920  # 480 samples, stereo, signed 16-bit little-endian
HEARTBEAT = 0.25
LEASE = 1.5
MAX_CONTROL_QUEUE = 48
MAX_AUDIO_QUEUE = 6


def encode(kind, data):
    if ((kind == PING and data) or (kind == CONTROL and not 0 < len(data) <= MAX_CONTROL)
            or (kind == AUDIO and len(data) != AUDIO_BYTES) or kind not in (PING, CONTROL, AUDIO)):
        raise ValueError("Trama de escritorio compartido inválida.")
    return HEADER.pack(kind, len(data)) + data


class Decoder:
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, data):
        self.buffer.extend(data)
        while len(self.buffer) >= HEADER.size:
            kind, size = HEADER.unpack_from(self.buffer)
            if ((kind == PING and size != 0) or (kind == CONTROL and not 0 < size <= MAX_CONTROL)
                    or (kind == AUDIO and size != AUDIO_BYTES) or kind not in (PING, CONTROL, AUDIO)):
                raise ValueError("Trama de escritorio compartido inválida.")
            end = HEADER.size + size
            if len(self.buffer) < end:
                return
            payload = bytes(self.buffer[HEADER.size:end])
            del self.buffer[:end]
            yield kind, payload


class Channel:
    """One I/O owner for TLS; producers enqueue bounded control or audio frames."""
    def __init__(self, connection, capability, authorize, receive, initial=b""):
        self.connection = connection
        self.capability = capability
        self.authorize = authorize
        self.receive = receive
        self.initial = initial
        self.closed = Event()
        self.lock = RLock()
        self.controls, self.audio = deque(), deque()
        self.dropped = 0
        self.wake_read, self.wake_write = socket.socketpair()
        self.wake_read.setblocking(False)
        self.wake_write.setblocking(False)

    def notify(self):
        try:
            self.wake_write.send(b"\0")
        except (BlockingIOError, OSError):
            pass

    def send(self, value):
        payload = json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        packet = encode(CONTROL, payload)
        with self.lock:
            if self.closed.is_set():
                return False
            if len(self.controls) >= MAX_CONTROL_QUEUE:
                self.close()
                return False
            self.controls.append(packet)
            self.notify()
        return True

    def send_audio(self, frame):
        if self.capability != "audio":
            raise ValueError("Canal de audio inválido.")
        packet = encode(AUDIO, frame)
        with self.lock:
            if self.closed.is_set():
                return False
            if len(self.audio) >= MAX_AUDIO_QUEUE:
                self.audio.popleft()
                self.dropped += 1
            self.audio.append(packet)
            self.notify()
        return True

    def next_packet(self):
        with self.lock:
            if self.controls:
                return self.controls.popleft()
            if self.audio:
                return self.audio.popleft()
        return None

    def close(self):
        self.closed.set()
        net.shutdown(self.connection)
        self.notify()

    def dispose(self):
        self.close()
        self.wake_read.close()
        self.wake_write.close()

    def run(self):
        self.connection.setblocking(False)
        decoder = Decoder()
        incoming_at = outgoing_at = monotonic()
        pending = memoryview(b"")
        read_wants_write = write_wants_read = False
        last_frame = incoming_at
        budget = {PING: 8.0, CONTROL: 256.0, AUDIO: 24.0}
        capacity = dict(budget)
        rate = {PING: 10, CONTROL: 1500, AUDIO: 120}

        def deliver(data):
            nonlocal incoming_at, last_frame
            for kind, payload in decoder.feed(data):
                self.authorize()
                incoming_at = monotonic()
                elapsed = incoming_at - last_frame
                last_frame = incoming_at
                for frame in budget:
                    budget[frame] = min(capacity[frame], budget[frame] + elapsed * rate[frame])
                if budget[kind] < 1:
                    raise ValueError("Frecuencia de tramas de escritorio compartido excesiva.")
                budget[kind] -= 1
                if kind == PING:
                    continue
                if kind == AUDIO:
                    if self.capability != "audio":
                        raise ValueError("Trama de audio en un canal incorrecto.")
                    self.receive(kind, payload)
                else:
                    message = json.loads(payload)
                    if not isinstance(message, dict):
                        raise ValueError("Mensaje de escritorio compartido inválido.")
                    self.receive(kind, message)

        try:
            if self.initial:
                deliver(self.initial)
            while not self.closed.is_set():
                self.authorize()
                now = monotonic()
                if now - incoming_at > LEASE or (pending and now - outgoing_at > LEASE):
                    raise TimeoutError("Se perdió la conexión de escritorio compartido.")
                if not pending:
                    packet = self.next_packet()
                    if packet is not None:
                        pending = memoryview(packet)
                    elif now - outgoing_at >= HEARTBEAT:
                        pending = memoryview(encode(PING, b""))
                buffered = self.connection.pending() if isinstance(self.connection, ssl.SSLSocket) else 0
                readable, writable, _ = select.select([self.connection, self.wake_read],
                    [self.connection] if (pending and not write_wants_read) or read_wants_write else [], [], 0 if buffered else HEARTBEAT)
                if self.wake_read in readable:
                    try:
                        self.wake_read.recv(4096)
                    except BlockingIOError:
                        pass
                if self.connection in readable or buffered or (read_wants_write and writable):
                    try:
                        chunk = self.connection.recv(65536)
                        read_wants_write = False
                        if not chunk:
                            break
                        deliver(chunk)
                    except (BlockingIOError, ssl.SSLWantReadError):
                        read_wants_write = False
                    except ssl.SSLWantWriteError:
                        read_wants_write = True
                if pending and (writable or (write_wants_read and self.connection in readable)):
                    try:
                        count = self.connection.send(pending)
                        if count == 0:
                            break
                        pending = pending[count:]
                        outgoing_at = monotonic()
                        write_wants_read = False
                    except (BlockingIOError, ssl.SSLWantWriteError):
                        write_wants_read = False
                    except ssl.SSLWantReadError:
                        write_wants_read = True
        except OSError:
            if not self.closed.is_set():
                raise
        finally:
            self.dispose()


@contextmanager
def connect(address, port, certificate, identity_path, peer, capability):
    """Perform the same pinned TLS 1.3 handshake, then negotiate a framed stream."""
    path = f"/v1/live/{capability}"
    if capability not in ("input", "audio"):
        raise ValueError("Canal desconocido.")
    deadline = monotonic() + net.TIMEOUT
    context = net.tls(identity_path, certificates=[certificate])
    with socket.create_connection((address, port), timeout=net.TIMEOUT) as raw:
        with context.wrap_socket(raw, server_hostname=address, do_handshake_on_connect=False) as secured:
            secured.settimeout(net.time_remaining(deadline))
            secured.do_handshake()
            if net.device_id(secured.getpeercert(binary_form=True)) != peer:
                raise ValueError("Cambió el certificado del equipo.")
            secured.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            secured.settimeout(net.time_remaining(deadline))
            secured.sendall(f"POST {path} HTTP/1.0\r\nHost: {address}\r\nContent-Length: 0\r\n\r\n".encode("ascii"))
            response = bytearray()
            while b"\r\n\r\n" not in response:
                secured.settimeout(net.time_remaining(deadline))
                chunk = secured.recv(4096)
                if not chunk or len(response) + len(chunk) > 16384:
                    raise ValueError("Respuesta de escritorio compartido inválida.")
                response.extend(chunk)
            headers, _, initial = response.partition(b"\r\n\r\n")
            status = headers.split(b"\r\n", 1)[0].split(b" ", 2)
            if len(status) != 3 or status[0] not in (b"HTTP/1.0", b"HTTP/1.1") or not status[1].isdigit():
                raise ValueError("Respuesta de escritorio compartido inválida.")
            if status[1] != b"200":
                raise net.Rejected(int(status[1]), "El equipo remoto no tiene disponible esta capacidad.")
            if b"content-type: application/x-niebla-live" not in headers.lower().split(b"\r\n"):
                raise ValueError("El equipo no admite escritorio compartido.")
            yield secured, bytes(initial)
