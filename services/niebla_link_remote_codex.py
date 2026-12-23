# SPDX-License-Identifier: MIT
"""A constrained client of the official Codex App Server JSON-RPC protocol."""
from collections import deque
import json
from pathlib import Path
import re
import shutil
import subprocess
from threading import Condition, RLock, Thread
from time import monotonic

import niebla_link_transport as net
from niebla_codex import CodexActivity

READ = "remoteCodex"
CONTROL = "remoteCodexControl"
APPROVAL = "remoteCodexApproval"
CAPS = {READ, CONTROL, APPROVAL}
MAX_MESSAGE = 4 * 1024 * 1024
APPROVALS = {"item/commandExecution/requestApproval", "item/fileChange/requestApproval",
             "item/permissions/requestApproval"}
EVENTS = {"turn/started", "turn/completed", "turn/diff/updated", "turn/plan/updated",
          "item/started", "item/completed", "item/agentMessage/delta", "serverRequest/resolved",
          "thread/status/changed"}


class AppServer:
    def __init__(self):
        codex = shutil.which("codex") or str(Path.home() / ".local/bin/codex")
        self.process = subprocess.Popen([codex, "app-server", "--listen", "stdio://"],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, start_new_session=True)
        self.lock = RLock()
        self.operation = RLock()
        self.condition = Condition(self.lock)
        self.serial = 0
        self.replies = {}
        self.events = deque(maxlen=128)
        self.pending = {}
        self.items = {}
        self.selected = None
        self.loaded = None
        self.closed = False
        self.worker = Thread(target=self.read, daemon=True, name="niebla-codex-rpc")
        self.worker.start()
        try:
            self.call("initialize", {"clientInfo": {"name": "niebla_remote", "title": "Niebla Remote", "version": "0.1"}})
            self.send({"method": "initialized"})
        except BaseException:
            self.close()
            raise

    def send(self, message):
        with self.lock:
            if self.closed:
                raise net.Rejected(503, "La conexión con Codex se cerró.")
            self.process.stdin.write(json.dumps(message).encode() + b"\n")
            self.process.stdin.flush()

    def read(self):
        try:
            while line := self.process.stdout.readline(MAX_MESSAGE + 1):
                if len(line) > MAX_MESSAGE:
                    break
                message = json.loads(line)
                if not isinstance(message, dict):
                    break
                with self.condition:
                    method, ident = message.get("method"), message.get("id")
                    if method and "id" in message:
                        if method in APPROVALS and len(self.pending) < 16:
                            self.pending[str(ident)] = message
                        else:
                            self.send({"id": ident, "error": {"code": -32601, "message": "Unsupported request"}})
                    elif method in EVENTS:
                        if method == "item/started":
                            item = message.get("params", {}).get("item", {})
                            if item.get("type") in ("fileChange", "commandExecution") and len(self.items) < 64:
                                self.items[item.get("id")] = item
                        if method == "item/completed":
                            self.items.pop(message.get("params", {}).get("item", {}).get("id"), None)
                        if method == "serverRequest/resolved":
                            self.pending.pop(str(message.get("params", {}).get("requestId")), None)
                        self.events.append(message)
                    elif type(ident) is int and ident == self.serial:
                        self.replies[ident] = message
                    self.condition.notify_all()
        except (OSError, ValueError, TypeError):
            pass
        finally:
            with self.condition:
                self.closed = True
                self.condition.notify_all()

    def call(self, method, params):
        with self.condition:
            self.serial += 1
            ident = self.serial
            self.send({"id": ident, "method": method, "params": params})
            deadline = monotonic() + 30
            while ident not in self.replies and not self.closed and monotonic() < deadline:
                self.condition.wait(max(0, deadline - monotonic()))
            reply = self.replies.pop(ident, None)
            if reply is None:
                raise net.Rejected(503, "Codex no respondió.")
            if "error" in reply:
                error = reply["error"]
                raise net.Rejected(409, str(error.get("message", "Codex rechazó la solicitud."))[:500])
            return reply["result"]

    def close(self):
        with self.condition:
            self.closed = True
            self.pending.clear()
            self.items.clear()
            self.events.clear()
            self.condition.notify_all()
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()

    def state(self):
        with self.lock:
            events = list(self.events)
            self.events.clear()
            # Keep RPC responses within the mobile transport limit.
            while events and len(json.dumps(events, ensure_ascii=False).encode()) > 2 * 1024 * 1024:
                events.pop(0)
            return {"events": events, "approvals": [
                {"id": key, "method": value["method"], "params": value.get("params", {}),
                 "item": self.items.get(value.get("params", {}).get("itemId"), {})}
                for key, value in self.pending.items()]}

    def decision(self, ident, decision):
        if not isinstance(ident, str) or decision not in ("accept", "decline", "cancel"):
            raise net.Rejected(400, "Decisión inválida.")
        with self.lock:
            request = self.pending.get(ident)
            if request is None:
                raise net.Rejected(404, "La autorización ya no está pendiente.")
            choices = request.get("params", {}).get("availableDecisions")
            if isinstance(choices, list) and decision not in choices:
                raise net.Rejected(400, "Codex no ofrece esta decisión.")
            result = {"decision": decision}
            if request["method"] == "item/permissions/requestApproval":
                # Grant exactly the permissions presented to the user, for this turn only.
                permissions = request.get("params", {}).get("permissions", {})
                result = {"permissions": permissions if decision == "accept" else {}, "scope": "turn"}
            self.send({"id": request["id"], "result": result})
            self.pending.pop(ident, None)


def thread_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
        raise net.Rejected(400, "Sesión de Codex inválida.")
    return value


class CodexRemote:
    def __init__(self, link):
        self.link = link
        self.lock = RLock()
        self.peer = self.server = None
        self.deadline = 0

    def stop(self, peer=None):
        with self.lock:
            if peer is not None and peer != self.peer:
                return
            server, self.server, self.peer = self.server, None, None
        if server:
            server.close()

    def view(self):
        with self.lock:
            return {"peer": self.peer} if self.server else {}

    def tick(self, now):
        with self.lock:
            if self.server and now > self.deadline:
                peer = self.peer
            else:
                return
        self.stop(peer)

    def request(self, request, peer, method):
        if method != "POST":
            raise net.Rejected(404, "Operación desconocida.")
        action = request.path.removeprefix("/v1/remote/codex/")
        required = READ
        if action in ("resume", "send"):
            required = CONTROL
        elif action == "approve":
            required = APPROVAL
        with self.link.lock:
            self.link.require(peer, READ)
            self.link.require(peer, required)
            ticket = self.link.ticket(peer, required)
        value = request.json_body(32768)
        if not isinstance(value, dict):
            raise net.Rejected(400, "Solicitud inválida.")
        if action == "disconnect":
            self.stop(peer)
            return {}
        with self.lock:
            if self.peer not in (None, peer):
                raise net.Rejected(409, "Codex está conectado a otro dispositivo.")
            if self.server is None:
                self.server = AppServer()
                self.peer = peer
            server = self.server
            self.deadline = monotonic() + 60
        def authorize():
            with self.link.lock:
                self.link.require(peer, READ)
                self.link.require(peer, required, ticket)
        with server.operation:
            authorize()
            if action == "list":
                params = {"limit": 20, "sortKey": "updated_at",
                          "sourceKinds": ["cli", "vscode", "appServer", "exec", "unknown"]}
                cursor = value.get("cursor")
                if isinstance(cursor, str) and len(cursor) <= 4096:
                    params["cursor"] = cursor
                result = server.call("thread/list", params)
            elif action == "read":
                selected = thread_id(value.get("thread"))
                result = server.call("thread/read", {"threadId": selected})
                result["history"] = server.call("thread/turns/list", {"threadId": selected, "limit": 5, "itemsView": "summary"})
                server.selected = selected
            elif action == "resume":
                selected = thread_id(value.get("thread"))
                if server.loaded != selected:
                    activity = CodexActivity()
                    activity.read()
                    if any(path.name.endswith(f"-{selected}.jsonl") and state.turn
                           for path, state in activity.sessions.items()):
                        raise net.Rejected(409, "La sesión parece estar activa en otro cliente. Usa el escritorio remoto para continuarla.")
                result = server.call("thread/resume", {"threadId": selected, "excludeTurns": True})
                server.selected = server.loaded = selected
            elif action == "send":
                selected = thread_id(value.get("thread"))
                text = value.get("text")
                if not isinstance(text, str) or not 0 < len(text) <= 12000 or server.loaded != selected:
                    raise net.Rejected(400, "Reanuda la sesión e introduce una instrucción.")
                result = server.call("turn/start", {"threadId": selected, "input": [{"type": "text", "text": text}]})
            elif action == "poll":
                result = server.state()
            elif action == "approve":
                server.decision(value.get("id"), value.get("decision"))
                result = {}
            else:
                raise net.Rejected(404, "Operación desconocida.")
            authorize()
            if len(json.dumps(result, ensure_ascii=False).encode()) > 2 * 1024 * 1024:
                raise net.Rejected(413, "La respuesta de Codex supera el límite.")
            return result
