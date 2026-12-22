# SPDX-License-Identifier: MIT
"""Bounded, revocable interactive PTY sessions for authenticated Link peers."""
import base64
import fcntl
import os
import pty
import pwd
import select
import signal
import struct
import subprocess
import sys
import termios
from threading import RLock
from time import monotonic
import uuid

import niebla_core as core
import niebla_link_transport as net

MAX_INPUT = 16 * 1024
MAX_OUTPUT = 64 * 1024
IDLE_TIMEOUT = 30
ACTIONS = {"open", "exchange", "close"}


def dimensions(data):
    rows, columns = data.get("rows"), data.get("columns")
    if type(rows) is not int or type(columns) is not int or not (1 <= rows <= 500 and 1 <= columns <= 500):
        raise ValueError("Dimensiones de terminal inválidas.")
    return rows, columns


def resize(fd, size):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", *size, 0, 0))


class Terminal:
    def __init__(self, peer, ticket, size):
        self.peer, self.ticket = peer, ticket
        self.size = size
        self.lock = RLock()
        self.last = monotonic()
        self.master, slave = pty.openpty()
        self.process = None
        try:
            resize(slave, size)
            shell = pwd.getpwuid(os.getuid()).pw_shell or "/bin/sh"
            self.process = subprocess.Popen([sys.executable, __file__, "--shell", shell], cwd=core.HOME,
                                            stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
                                            env=os.environ | {"TERM": "xterm-256color"})
            os.set_blocking(self.master, False)
        except BaseException:
            self.close()
            raise
        finally:
            os.close(slave)

    def close(self):
        with self.lock:
            if self.master is not None:
                os.close(self.master)
                self.master = None
            if self.process is not None and self.process.poll() is None:
                try:
                    os.killpg(self.process.pid, signal.SIGHUP)
                    self.process.wait(timeout=0.3)
                except ProcessLookupError:
                    pass
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(self.process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    try:
                        self.process.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        pass

    def exchange(self, data, authorize):
        size = dimensions(data)
        encoded = data.get("input", "")
        if not isinstance(encoded, str) or len(encoded) > (MAX_INPUT + 2) // 3 * 4:
            raise ValueError("Entrada de terminal demasiado grande.")
        incoming = base64.b64decode(encoded, validate=True)
        if len(incoming) > MAX_INPUT:
            raise ValueError("Entrada de terminal demasiado grande.")
        with self.lock:
            authorize()
            if self.master is None:
                raise net.Rejected(410, "La terminal se cerró.")
            self.last = monotonic()
            if size != self.size:
                resize(self.master, size)
                self.size = size
            deadline = monotonic() + 0.15
            output = bytearray()
            ended = False
            while monotonic() < deadline and len(output) < MAX_OUTPUT:
                authorize()
                readable, writable, _ = select.select([self.master], [self.master] if incoming else [], [],
                                                     max(0, deadline - monotonic()))
                if writable:
                    try:
                        incoming = incoming[os.write(self.master, incoming):]
                    except BlockingIOError:
                        pass
                if readable:
                    try:
                        chunk = os.read(self.master, MAX_OUTPUT - len(output))
                    except BlockingIOError:
                        continue
                    except OSError:
                        ended = True
                        break
                    if not chunk:
                        ended = True
                        break
                    output.extend(chunk)
                if not incoming and output:
                    break
            if incoming and not ended:
                raise net.Rejected(503, "La terminal no pudo recibir toda la entrada.")
            authorize()
            return {"output": base64.b64encode(output).decode("ascii"), "closed": ended}


class Terminals:
    def __init__(self):
        self.lock = RLock()
        self.sessions = {}

    def handle(self, peer, action, data, ticket, authorize):
        if not isinstance(data, dict) or action not in ACTIONS:
            raise ValueError("Operación de terminal inválida.")
        if action == "open":
            with self.lock:
                authorize()
                if len(self.sessions) >= 3 or any(item.peer == peer for item in self.sessions.values()):
                    raise net.Rejected(409, "Ya existe una terminal para este equipo o se alcanzó el límite.")
                session = Terminal(peer, ticket, dimensions(data))
                try:
                    authorize()
                except BaseException:
                    session.close()
                    raise
                token = uuid.uuid4().hex
                self.sessions[token] = session
                return {"session": token}
        token = data.get("session")
        if not isinstance(token, str):
            raise ValueError("Sesión inválida.")
        with self.lock:
            session = self.sessions.get(token)
        if session is None or session.peer != peer or session.ticket != ticket:
            raise net.Rejected(410, "La terminal se cerró o no pertenece a este equipo.")
        if action == "close":
            self.remove(token)
            return {}
        try:
            result = session.exchange(data, authorize)
        except (OSError, ValueError):
            self.remove(token)
            raise
        if result["closed"]:
            self.remove(token)
        return result

    def remove(self, token):
        with self.lock:
            session = self.sessions.pop(token, None)
        if session is not None:
            session.close()

    def close_peer(self, peer=None):
        with self.lock:
            tokens = [token for token, session in self.sessions.items() if peer is None or session.peer == peer]
        for token in tokens:
            self.remove(token)

    def expire(self, now):
        with self.lock:
            tokens = [token for token, session in self.sessions.items() if now - session.last > IDLE_TIMEOUT]
        for token in tokens:
            self.remove(token)


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--shell":
    # The child runs after setsid(), avoiding preexec_fn in the threaded service.
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    os.execv(sys.argv[2], [sys.argv[2], "-l"])
