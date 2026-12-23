# SPDX-License-Identifier: MIT
"""LAN discovery stays in Avahi. OpenSSL authenticates the HTTPS connections."""
from base64 import b32encode
from contextlib import contextmanager, suppress
from hashlib import sha256
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
from ipaddress import IPv4Address, IPv4Interface
import json
from pathlib import Path
import re
import socket
from socketserver import TCPServer, ThreadingMixIn
import ssl
import subprocess
import tempfile
from threading import BoundedSemaphore, Timer
from time import monotonic

PORT = 42771
SERVICE = "_niebla-link._tcp"
TIMEOUT = 6
MAX_TEXT = 64 * 1024
MAX_JSON = 6 * MAX_TEXT + 32
MAX_FILE = 512 * 1024 * 1024
LIVE_PATHS = {"/v1/live/input": "input", "/v1/live/audio": "audio"}
LIVE_SLOTS = 8
DEVICE = re.compile(r"[A-Z2-7]{52}")
PEM_END = "-----END CERTIFICATE-----"


def device_id(certificate):
    return b32encode(sha256(certificate).digest()).decode().rstrip("=")


def identity(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            key, cert = (Path(folder) / name for name in ("key.pem", "cert.pem"))
            subprocess.run(
                ["openssl", "req", "-new", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                 "-noenc", "-days", "3650", "-subj", "/CN=Niebla Link",
                 "-addext", "basicConstraints=critical,CA:FALSE",
                 "-addext", "keyUsage=critical,digitalSignature",
                 "-addext", "extendedKeyUsage=serverAuth,clientAuth",
                 "-keyout", key, "-out", cert],
                check=True, capture_output=True, timeout=15,
            )
            combined = cert.with_name("identity.pem")
            combined.write_bytes(cert.read_bytes() + key.read_bytes())
            combined.chmod(0o600)
            combined.replace(path)
    pem = path.read_text(encoding="ascii").partition(PEM_END)[0] + PEM_END + "\n"
    return device_id(ssl.PEM_cert_to_DER_cert(pem))


def tls(path=None, *, server=False, certificates=None):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.check_hostname = False
    if path is not None:
        context.load_cert_chain(path)
    if certificates is None:
        # Used only to show or present the public certificate during pairing.
        context.verify_mode = ssl.CERT_NONE
    else:
        context.verify_mode = ssl.CERT_REQUIRED
        context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN | ssl.VERIFY_X509_STRICT
        for certificate in certificates:
            context.load_verify_locations(cadata=certificate)
    return context


class DeadlineExpired(ValueError):
    def __init__(self):
        super().__init__("La solicitud agotó el tiempo disponible.")


def time_remaining(deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise DeadlineExpired()
    return remaining


def shutdown(connection):
    with suppress(OSError):
        # Wake the pending I/O without changing the TLS state from this thread.
        socket.socket.shutdown(connection, socket.SHUT_RDWR)


@contextmanager
def client_socket(address, port, context, deadline, *, server_hostname=None):
    try:
        with socket.create_connection((address, port), min(TIMEOUT, time_remaining(deadline))) as connection:
            with context.wrap_socket(connection, server_hostname=server_hostname, do_handshake_on_connect=False) as secured:
                # Keep the TLS socket even if HTTP hands it off to the response stream.
                timer = Timer(time_remaining(deadline), shutdown, args=(secured,))
                timer.daemon = True
                timer.start()
                try:
                    secured.settimeout(min(TIMEOUT, time_remaining(deadline)))
                    secured.do_handshake()
                    yield secured
                    time_remaining(deadline)
                finally:
                    timer.cancel()
                    timer.join()
    except (OSError, http.client.HTTPException):
        time_remaining(deadline)
        raise


def public_certificate(address, port, expected, deadline):
    with client_socket(address, port, tls(), deadline) as secured:
        certificate = secured.getpeercert(binary_form=True)
        if device_id(certificate) != expected:
            raise ValueError("La identidad anunciada no coincide con el certificado.")
        return ssl.DER_cert_to_PEM_cert(certificate)


@contextmanager
def peer_connection(address, port, path, certificate, expected, deadline):
    context = tls(path, certificates=[certificate])
    with client_socket(address, port, context, deadline, server_hostname=address) as secured:
        if device_id(secured.getpeercert(binary_form=True)) != expected:
            raise ValueError("Cambió el certificado del equipo.")
        connection = http.client.HTTPSConnection(address, port, timeout=TIMEOUT, context=context)
        connection.sock = secured
        try:
            yield connection
        finally:
            connection.close()


def lan_interfaces():
    result = subprocess.run(["ip", "-j", "-4", "address", "show", "up"], check=True,
                            capture_output=True, timeout=2)
    return tuple(
        IPv4Interface(f"{entry['local']}/{entry['prefixlen']}")
        for link in json.loads(result.stdout)
        if {"LOWER_UP", "MULTICAST", "BROADCAST"} <= set(link["flags"])
        for entry in link["addr_info"] if entry["scope"] in {"global", "link"}
    )


def on_link(interfaces, remote, local=None):
    address = IPv4Address(remote)
    return any((local is None or str(interface.ip) == local)
               and address in interface.network and not address.is_multicast
               and (interface.network.prefixlen >= 31 or address not in
                    (interface.network.network_address, interface.network.broadcast_address))
               for interface in interfaces)


def browse_event(line):
    fields = line.rstrip("\n").split(";", 9)
    if len(fields) < 6 or fields[2] != "IPv4" or not DEVICE.fullmatch(fields[3]):
        return None
    identity, interface = fields[3], fields[1]
    if fields[0] == "-":
        return identity, interface, None
    if fields[0] != "=" or len(fields) < 9:
        return None
    try:
        address, port = str(IPv4Address(fields[7])), int(fields[8])
    except ValueError:
        return None
    if not 1 <= port < 65535:
        return None
    return identity, interface, (address, port, fields[6].removesuffix(".local")[:100])


class Server(ThreadingMixIn, HTTPServer):
    """Filter LAN sockets before TLS and bound both handshakes and workers."""

    daemon_threads = True
    request_queue_size = 16

    def __init__(self, address, port, link, public=False):
        self.link = link
        self.public = public
        self.slots = BoundedSemaphore(4 if public else 12 + LIVE_SLOTS)
        self.normal_slots = BoundedSemaphore(12)
        self.live_slots = BoundedSemaphore(LIVE_SLOTS)
        super().__init__((address, port), Request, bind_and_activate=True)

    def server_bind(self):
        # HTTPServer's reverse lookup is unnecessary for an IPv4 listener.
        TCPServer.server_bind(self)

    def verify_request(self, request, client_address):
        return on_link(self.link.interfaces, client_address[0], request.getsockname()[0])

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(TIMEOUT)
            context = self.link.public_tls if self.public else self.link.server_tls
            with context.wrap_socket(request, server_side=True) as secured:
                if not self.public:
                    self.finish_request(secured, client_address)
        except (OSError, ValueError):
            pass
        finally:
            self.shutdown_request(request)
            self.slots.release()


class FileResponse:
    """A staged file whose lifetime and authorization follow one HTTPS operation."""
    def __init__(self, source, size, authorize, release):
        self.source, self.size = source, size
        self.authorize, self.release = authorize, release

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        try:
            self.source.close()
        finally:
            self.release()

    def chunks(self, deadline):
        while chunk := self.source.read(65536):
            self.authorize()
            time_remaining(deadline)
            yield chunk


class Request(BaseHTTPRequestHandler):
    # One operation per connection, including authorization.
    protocol_version = "HTTP/1.0"

    def log_message(self, *_args):
        pass

    def handle_one_request(self):
        # Bound the header phase even when a client keeps the connection active.
        self.header_deadline = Timer(2 * TIMEOUT, self.abort)
        self.header_deadline.daemon = True
        self.header_deadline.start()
        try:
            super().handle_one_request()
        finally:
            self.header_deadline.cancel()

    def abort(self):
        shutdown(self.connection)

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def dispatch(self, method):
        self.header_deadline.cancel()
        self.body_started = False
        peer = device_id(self.connection.getpeercert(binary_form=True))
        if getattr(self.server, "remote_only", False) and not self.path.startswith("/v1/remote/"):
            if method == "POST":
                self.discard_small_body()
            self.respond(404, {"error": "Operación desconocida."})
            return
        live = LIVE_PATHS.get(self.path) if method == "POST" else None
        gate = self.server.live_slots if live else self.server.normal_slots
        if not gate.acquire(blocking=False):
            if method == "POST":
                self.discard_small_body()
            self.respond(503, {"error": "Hay demasiadas operaciones en curso."})
            return
        try:
            if live:
                self.length(0)
                self.server.link.desktop.accept(self, peer, live)
                return
            response = self.server.link.remote(self, peer, method)
            self.respond(200, response)
        except Rejected as error:
            if method == "POST" and not self.body_started:
                self.discard_small_body()
            self.respond(error.code, {"error": str(error)})
        except (OSError, ValueError, TypeError):
            self.respond(400, {"error": "Operación incompleta o datos inválidos."})
        finally:
            gate.release()

    def length(self, limit):
        values = self.headers.get_all("Content-Length", [])
        if (len(values) != 1 or self.headers.get("Transfer-Encoding") or
                not re.fullmatch(r"[0-9]{1,10}", values[0])):
            raise Rejected(400, "Longitud inválida.")
        size = int(values[0])
        if size > limit:
            raise Rejected(413, "El contenido supera el límite.")
        self.body_started = True
        return size

    def discard_small_body(self):
        # A short rejected POST may already be in flight. Consume only bounded
        # JSON-sized bodies before closing TLS so the caller receives the error.
        try:
            size = self.length(MAX_JSON)
        except Rejected:
            return
        deadline = Timer(1, self.abort)
        deadline.daemon = True
        deadline.start()
        try:
            self.rfile.read(size)
        except OSError:
            pass
        finally:
            deadline.cancel()

    def json_body(self, limit=MAX_JSON):
        size = self.length(limit)
        deadline = Timer(2 * TIMEOUT, self.abort)
        deadline.daemon = True
        deadline.start()
        try:
            data = self.rfile.read(size)
            if len(data) != size:
                raise ValueError("Mensaje incompleto.")
            return json.loads(data)
        finally:
            deadline.cancel()

    def respond(self, code, value):
        if isinstance(value, FileResponse):
            with value:
                value.authorize()
                self.send_response_only(code)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(value.size))
                self.end_headers()
                try:
                    for chunk in value.chunks(monotonic() + 300):
                        self.wfile.write(chunk)
                except (OSError, ValueError):
                    pass
            return
        raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        self.send_response_only(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Rejected(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
