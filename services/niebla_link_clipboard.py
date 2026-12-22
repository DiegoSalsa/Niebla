# SPDX-License-Identifier: MIT
"""Access the Wayland clipboard without giving the Link service a window."""
import os
import select
import shutil
import subprocess
from time import monotonic

from niebla_link_transport import MAX_TEXT
from niebla_privacy import deny_text, sensitive_formats

TIMEOUT = 0.15


def available():
    return bool(shutil.which("wl-paste") and shutil.which("wl-copy"))


def safe_text(text):
    try:
        return (isinstance(text, str) and "\x00" not in text and len(text.encode()) <= MAX_TEXT
                and not deny_text(text))
    except UnicodeError:
        return False


def read_command(arguments, limit):
    """A local clipboard owner can be slow or offer an arbitrarily large selection."""
    deadline = monotonic() + TIMEOUT
    try:
        with subprocess.Popen(["wl-paste", *arguments], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as process:
            try:
                result = bytearray()
                while len(result) <= limit:
                    remaining = deadline - monotonic()
                    if remaining <= 0 or not select.select([process.stdout], [], [], remaining)[0]:
                        return None
                    chunk = os.read(process.stdout.fileno(), min(8192, limit + 1 - len(result)))
                    if not chunk:
                        return bytes(result) if process.wait(timeout=max(0, deadline - monotonic())) == 0 else None
                    result.extend(chunk)
            finally:
                if process.poll() is None:
                    process.kill()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def read():
    formats = read_command(["--list-types"], 8192)
    if not formats:
        return None
    try:
        names = formats.decode().splitlines()
        if sensitive_formats(names):
            return None
        mime = next((name for preferred in ("text/plain;charset=utf-8", "utf8_string", "text/plain")
                     for name in names if name.casefold() == preferred), None)
        if not mime:
            return None
        data = read_command(["--no-newline", "--type", mime], MAX_TEXT)
        if data is None:
            return None
        current_formats = read_command(["--list-types"], 8192)
        if not current_formats or set(current_formats.decode().splitlines()) != set(names):
            return None
        text = data.decode()
        return text if safe_text(text) else None
    except UnicodeError:
        return None


def write(text):
    if not safe_text(text):
        return False
    try:
        # wl-copy owns the selection after the command returns. No temporary
        # file or command-line argument contains the copied text.
        subprocess.run(["wl-copy", "--type", "text/plain;charset=utf-8"], input=text.encode(),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=TIMEOUT, check=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
