#!/usr/bin/python3
# SPDX-License-Identifier: MIT
"""Self-hosted TLS rendezvous and opaque TCP relay for Remote's inner mTLS."""
import argparse
from contextlib import suppress
import re
import socket
from socketserver import ThreadingTCPServer, BaseRequestHandler
import ssl
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic

CHANNEL = re.compile(r"[0-9a-f]{64}")
LIMIT = 128


def line(connection, limit=200):
    data = bytearray()
    while len(data) < limit:
        char = connection.recv(1)
        if char == b"\n":
            return data.decode("ascii")
        if not char:
            break
        data.extend(char)
    raise ValueError("Mensaje de señalización inválido.")


def close(connection):
    with suppress(OSError):
        connection.shutdown(socket.SHUT_RDWR)
    with suppress(OSError):
        connection.close()


def bridge(left, right, timeout=30):
    """Forward encrypted bytes in both directions; neither endpoint is decrypted here."""
    stopped = Event()
    last = monotonic()
    left.settimeout(1)
    right.settimeout(1)

    def copy(source, destination):
        nonlocal last
        try:
            while not stopped.is_set():
                try:
                    data = source.recv(65536)
                except (TimeoutError, ssl.SSLWantReadError):
                    if monotonic() - last > timeout:
                        break
                    continue
                if not data:
                    break
                destination.sendall(data)
                last = monotonic()
        except OSError:
            stopped.set()
        finally:
            # Let the opposite direction drain before closing the whole tunnel.
            with suppress(OSError):
                destination.shutdown(socket.SHUT_WR)

    worker = Thread(target=copy, args=(left, right), daemon=True)
    worker.start()
    try:
        copy(right, left)
        worker.join(timeout=2)
    finally:
        stopped.set()
        close(left)
        close(right)
        worker.join(timeout=2)


class Waiting:
    def __init__(self, socket):
        self.socket = socket
        self.claimed = Event()
        self.done = Event()


class RelayServer(ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, context):
        self.context = context
        self.lock = Lock()
        self.waiting = {}
        self.slots = BoundedSemaphore(LIMIT)
        super().__init__(address, RelayRequest)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            close(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def handle_error(self, *_):
        pass


class RelayRequest(BaseRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        with self.server.context.wrap_socket(self.request, server_side=True) as secured:
            role, channel = line(secured).split(" ", 1)
            if role not in ("listen", "connect") or not CHANNEL.fullmatch(channel):
                return
            if role == "listen":
                self.listen(secured, channel)
            else:
                self.connect(secured, channel)

    def listen(self, secured, channel):
        waiting = Waiting(secured)
        with self.server.lock:
            queue = self.server.waiting.setdefault(channel, [])
            if len(queue) >= 4:
                return
            queue.append(waiting)
        waiting.claimed.wait(45)
        with self.server.lock:
            queue = self.server.waiting.get(channel, [])
            if waiting in queue:
                queue.remove(waiting)
            if not queue:
                self.server.waiting.pop(channel, None)
        if waiting.claimed.is_set():
            waiting.done.wait(40)

    def connect(self, secured, channel):
        with self.server.lock:
            queue = self.server.waiting.get(channel, [])
            waiting = queue.pop(0) if queue else None
            if not queue:
                self.server.waiting.pop(channel, None)
            if waiting:
                waiting.claimed.set()
        if not waiting:
            secured.sendall(b"UNAVAILABLE\n")
            return
        try:
            waiting.socket.sendall(b"OK\n")
            secured.sendall(b"OK\n")
            bridge(secured, waiting.socket)
        finally:
            waiting.done.set()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=4433)
    parser.add_argument("--certificate", required=True)
    parser.add_argument("--key", required=True)
    args = parser.parse_args()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(args.certificate, args.key)
    with RelayServer((args.bind, args.port), context) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
