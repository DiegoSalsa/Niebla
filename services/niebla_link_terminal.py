# SPDX-License-Identifier: MIT
"""Bounded, revocable interactive PTY sessions for authenticated Link peers."""
import base64
import ctypes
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
from time import monotonic, sleep
import uuid

import niebla_core as core
import niebla_link_transport as net

MAX_INPUT = 16 * 1024
MAX_OUTPUT = 64 * 1024
IDLE_TIMEOUT = 30
ACTIONS = {"open", "exchange", "close"}
PR_SET_CHILD_SUBREAPER = 36


def dimensions(data):
    rows, columns = data.get("rows"), data.get("columns")
    if type(rows) is not int or type(columns) is not int or not (1 <= rows <= 500 and 1 <= columns <= 500):
        raise ValueError("Dimensiones de terminal inválidas.")
    return rows, columns


def resize(fd, size):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", *size, 0, 0))


def prctl(option, value):
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(option, ctypes.c_ulong(value), ctypes.c_ulong(0), ctypes.c_ulong(0), ctypes.c_ulong(0)) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def reap_children(shell):
    while True:
        try:
            pid, status = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return False
        if pid == 0:
            return True
        if pid == shell.pid:
            shell.returncode = os.waitstatus_to_exitcode(status)


def supervise(parent, shell_path):
    """Own the shell's descendants even when they detach from its process group."""
    stopping = False

    def stop(*_args):
        nonlocal stopping
        stopping = True

    for signum in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, stop)
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    # Linux reparents daemonized grandchildren here instead of to init.
    prctl(PR_SET_CHILD_SUBREAPER, 1)
    children_path = f"/proc/self/task/{os.getpid()}/children"
    if stopping or os.getppid() != parent:
        return 0
    # Ensure we can enumerate our direct children before starting the shell.
    with open(children_path, encoding="ascii") as children:
        children.read()
    shell = subprocess.Popen([sys.executable, __file__, "--shell", shell_path], start_new_session=True)
    try:
        while not stopping and os.getppid() == parent and reap_children(shell) and shell.returncode is None:
            sleep(0.05)
    finally:
        # Only signal unreaped direct children. Their PIDs cannot be reused until
        # we reap them; descendants orphaned by a killed child return here.
        # Repeat until there are no children, including detached sessions.
        while reap_children(shell):
            with open(children_path, encoding="ascii") as children:
                pids = [int(value) for value in children.read().split()]
            for pid in pids:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            sleep(0.02)
    return 0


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
            self.process = subprocess.Popen([sys.executable, __file__, "--supervise", str(os.getpid()), shell], cwd=core.HOME,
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
                    self.process.terminate()
                    self.process.wait(timeout=2)
                except ProcessLookupError:
                    pass
                except subprocess.TimeoutExpired:
                    # Keep the subreaper alive if a child is still in an
                    # uninterruptible kernel wait. It continues cleanup.
                    pass
            return self.process is None or self.process.poll() is not None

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
        self.closing = {}

    def handle(self, peer, action, data, ticket, authorize):
        if not isinstance(data, dict) or action not in ACTIONS:
            raise ValueError("Operación de terminal inválida.")
        if action == "open":
            with self.lock:
                authorize()
                self.reap_closing()
                occupied = tuple(self.sessions.values()) + tuple(self.closing.values())
                if len(occupied) >= 3 or any(item.peer == peer for item in occupied):
                    raise net.Rejected(409, "Ya existe una terminal para este equipo o se alcanzó el límite.")
                token = uuid.uuid4().hex
                session = Terminal(peer, ticket, dimensions(data))
                try:
                    authorize()
                except BaseException:
                    if not session.close():
                        self.closing[token] = session
                    raise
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
                self.closing[token] = session
        if session is not None:
            if session.close():
                with self.lock:
                    self.closing.pop(token, None)

    def reap_closing(self):
        with self.lock:
            self.closing = {token: session for token, session in self.closing.items()
                            if session.process is not None and session.process.poll() is None}

    def close_peer(self, peer=None):
        with self.lock:
            tokens = [token for token, session in self.sessions.items() if peer is None or session.peer == peer]
        for token in tokens:
            self.remove(token)

    def expire(self, now):
        self.reap_closing()
        with self.lock:
            tokens = [token for token, session in self.sessions.items() if now - session.last > IDLE_TIMEOUT]
        for token in tokens:
            self.remove(token)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--supervise":
        raise SystemExit(supervise(int(sys.argv[2]), sys.argv[3]))
    if len(sys.argv) == 3 and sys.argv[1] == "--shell":
        # The child runs after setsid(), avoiding preexec_fn in the threaded service.
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)
        os.execv(sys.argv[2], [sys.argv[2], "-l"])
