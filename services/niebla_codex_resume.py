# SPDX-License-Identifier: MIT
"""Find project chats through the installed Puro Accounts integration."""
import os
from pathlib import Path
import subprocess
import sys


def project_roots(project):
    project = project.resolve()
    try:
        worktrees = subprocess.run(
            ["git", "-C", str(project), "worktree", "list", "--porcelain", "-z"],
            capture_output=True, check=True, timeout=3,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {project}
    roots = {Path(os.fsdecode(entry.removeprefix(b"worktree "))).resolve()
             for entry in worktrees.split(b"\0") if entry.startswith(b"worktree ")}
    containing = [root for root in roots if project.is_relative_to(root)]
    if not containing:
        return {project}
    base = max(containing, key=lambda root: len(root.parts))
    relative = project.relative_to(base)
    return {root / relative for root in roots}


def project_chats(project, sessions):
    roots = project_roots(project)
    matches = []
    for chat in sessions:
        cwd = Path(chat["cwd"])
        if cwd.is_absolute():
            cwd = cwd.resolve()
            if any(cwd.is_relative_to(root) for root in roots):
                matches.append(chat)
    return matches


class ThreadDates:
    """Keep timestamps from the same replies Puro Accounts uses for its list."""

    def __init__(self, server):
        self.server = server
        self.dates = {}

    def request(self, method, params):
        result = self.server.request(method, params)
        threads = result.get("data")
        if method == "thread/list" and isinstance(threads, list):
            for thread in threads:
                if not isinstance(thread, dict) or not isinstance(thread.get("id"), str):
                    continue
                created = thread.get("createdAt")
                updated = thread.get("updatedAt")
                created = created if type(created) is int else 0
                updated = updated if type(updated) is int else created
                self.dates[thread["id"]] = updated, created
        return result

    def recency(self, chat):
        return self.dates.get(chat["id"], (0, 0))


def resume(project, dialog, start):
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    installation = data / "puro-accounts-app" / "current"
    launcher = Path.home() / ".local/bin/puro-accounts"
    if not launcher.is_file() or not (installation / "puro_accounts").is_dir():
        dialog("--msgbox", "Instala Puro Accounts para retomar los chats de Codex.")
        return
    sys.path.insert(0, str(installation))
    try:
        from puro_accounts.codex import codex_executable, connect, sessions, verified_account
        from puro_accounts.history import setting
        from puro_accounts.profiles import Problem, Profiles
    except ImportError:
        dialog("--msgbox", "La instalación de Puro Accounts no ofrece el acceso al historial compartido.")
        return
    finally:
        sys.path.pop(0)
    try:
        store = Profiles()
        if not setting(store):
            dialog("--msgbox", "Activa primero Chats locales compartidos en Puro Accounts.")
            return
        accounts = {row["id"]: row for row in store.list()}
        if not accounts:
            dialog("--msgbox", "Vincula una cuenta de Codex en Puro Accounts.")
            return
        profile = next(iter(accounts))
        if len(accounts) > 1:
            options = [field for key, value in accounts.items() for field in (key, value["alias"])]
            profile = dialog("--menu", "Cuenta para retomar en Codex", *options)
        if profile not in accounts:
            return

        with connect(codex_executable(), store, profile) as (server, account, _home):
            if verified_account(server, store, account) is None:
                raise Problem("Vincula de nuevo la cuenta seleccionada en Puro Accounts.")
            history = ThreadDates(server)
            chats = project_chats(project, sessions(history, shared=True))
            chats.sort(key=history.recency, reverse=True)
        if not chats:
            dialog("--msgbox", f"No hay chats de Codex asociados a {project.name}.")
            return
        choices = {chat["id"]: chat for chat in chats}
        chosen = next(iter(choices))
        if len(choices) > 1:
            options = []
            for key, chat in choices.items():
                archived = " · Archivado" if chat["archived"] else ""
                options.extend([key, f'{chat["title"]} · {chat["cwd"]}{archived}'])
            chosen = dialog("--menu", f"Retomar en Codex · {project.name}", *options)
        if chosen in choices:
            start([str(launcher), "--desktop", profile, chosen])
    except (Problem, OSError) as error:
        dialog("--error", str(error))
