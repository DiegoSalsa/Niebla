# SPDX-License-Identifier: MIT
"""Read active Codex turns from local session records."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import time
import unicodedata

IDLE_LIMIT = 15 * 60
READ_LIMIT = 2 * 1024 * 1024


def panel_text(text, limit):
    if not isinstance(text, str):
        return ""
    clean = "".join(char for char in text if char.isspace() or unicodedata.category(char)[0] != "C")
    clean = " ".join(clean.split())
    return clean if len(clean) <= limit else clean[:limit - 1].rstrip() + "…"


@dataclass
class Session:
    identity: tuple
    stamp: tuple = ()
    offset: int = 0
    turn: str = ""
    project: str = ""
    detail: str = ""

    def event(self, record):
        if not isinstance(record, dict) or not isinstance(record.get("payload"), dict):
            return
        payload = record["payload"]
        turn = payload.get("turn_id")
        if record.get("type") == "turn_context":
            cwd = payload.get("cwd")
            if self.turn and turn == self.turn and isinstance(cwd, str):
                self.project = panel_text(Path(cwd).name, 42)
            return
        if record.get("type") != "event_msg":
            return
        kind = payload.get("type")
        if kind in ("task_started", "turn_started") and turn:
            self.turn = turn if payload.get("root_turn_id") in (None, turn) else ""
            self.project = self.detail = ""
        elif self.turn and turn == self.turn:
            if kind in ("task_complete", "turn_complete", "turn_completed", "turn_aborted", "turn_cancelled"):
                self.turn = ""
            elif kind == "item_completed":
                item = payload.get("item")
                if not isinstance(item, dict) or item.get("type") != "AgentMessage" or item.get("phase") != "commentary":
                    return
                parts = item.get("content")
                if not isinstance(parts, list):
                    return
                for part in parts:
                    text = panel_text(part.get("text"), 160) if isinstance(part, dict) else ""
                    if text and not text.startswith("::"):
                        self.detail = text
                        break

    def update(self, path, stamp):
        if stamp == self.stamp:
            return
        with path.open("rb") as stream:
            start = max(self.offset, stamp[0] - READ_LIMIT)
            if start > self.offset:
                stream.seek(start - 1)
                if stream.read(1) != b"\n":
                    stream.readline(READ_LIMIT)
            else:
                stream.seek(start)
            start = stream.tell()
            complete, newline, _partial = stream.read(READ_LIMIT).rpartition(b"\n")
        if newline:
            self.offset = start + len(complete) + 1
            for line in complete.split(b"\n"):
                if b'"event_msg"' not in line and b'"turn_context"' not in line:
                    continue
                try:
                    record = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                self.event(record)
        self.stamp = stamp


class CodexActivity:
    def __init__(self, directory=None):
        self.directory = directory if directory is not None else Path(
            os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
        self.sessions = {}

    def read(self):
        expire = time.time() - IDLE_LIMIT
        current = {}
        active = []
        for path in self.directory.glob("*/*/*/rollout-*.jsonl"):
            try:
                status = path.stat()
                if status.st_mtime < expire or not path.is_file():
                    continue
                identity = (status.st_dev, status.st_ino)
                session = self.sessions.get(path)
                if not session or session.identity != identity or status.st_size < session.offset:
                    session = Session(identity)
                session.update(path, (status.st_size, status.st_mtime_ns))
            except OSError:
                continue
            current[path] = session
            if session.turn:
                active.append((status.st_mtime_ns, path.name, {"project": session.project, "detail": session.detail}))
        self.sessions = current
        active.sort(reverse=True, key=lambda entry: entry[:2])
        return {"items": [entry[2] for entry in active]}
