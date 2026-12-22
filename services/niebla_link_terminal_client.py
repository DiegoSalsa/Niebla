#!/usr/bin/python3
# SPDX-License-Identifier: MIT
"""A native Konsole session using the local Niebla Link D-Bus service."""
import base64
import json
import os
import select
import signal
import sys
import termios
import tty

from gi.repository import Gio, GLib


def main(peer):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)

    def call(action, value):
        reply = bus.call_sync("org.niebla.Link", "/org/niebla/Link", "org.niebla.Link", "Terminal",
                              GLib.Variant("(sss)", (peer, action, json.dumps(value))), GLib.VariantType.new("(s)"),
                              Gio.DBusCallFlags.NONE, 8000, None)
        return json.loads(reply.unpack()[0])

    def size():
        terminal = os.get_terminal_size(0)
        return {"rows": terminal.lines, "columns": terminal.columns}

    saved = termios.tcgetattr(0)
    session = None
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    signal.signal(signal.SIGHUP, lambda *_: sys.exit(0))
    try:
        session = call("open", size())["session"]
        tty.setraw(0)
        while True:
            readable, _, _ = select.select([0], [], [], 0)
            incoming = os.read(0, 16384) if readable else b""
            if readable and not incoming:
                break
            result = call("exchange", {"session": session, "input": base64.b64encode(incoming).decode("ascii"), **size()})
            output = memoryview(base64.b64decode(result["output"], validate=True))
            while output:
                output = output[os.write(1, output):]
            if result["closed"]:
                session = None
                break
    except (GLib.Error, OSError, ValueError, KeyError) as error:
        sys.stderr.write(f"\r\nNiebla Link: {error}\r\n")
        return 1
    finally:
        termios.tcsetattr(0, termios.TCSADRAIN, saved)
        if session is not None:
            try:
                call("close", {"session": session})
            except (GLib.Error, OSError, ValueError):
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]) if len(sys.argv) == 2 else 2)
