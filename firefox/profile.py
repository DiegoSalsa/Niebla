#!/usr/bin/python3
# SPDX-License-Identifier: MIT
"""Install CSS in the current profile without writing its browsing data."""
import argparse
from configparser import ConfigParser
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
HOME = Path.home()
MARK = "NIEBLA FIREFOX"
PREFS = {
    "toolkit.legacyUserProfileCustomizations.stylesheets": "true",
    "browser.tabs.inTitlebar": "1",
    "browser.newtabpage.activity-stream.feeds.section.topstories": "false",
    "browser.newtabpage.activity-stream.feeds.section.highlights": "false",
    "browser.newtabpage.activity-stream.showSponsored": "false",
    "browser.newtabpage.activity-stream.showSponsoredTopSites": "false",
    "browser.newtabpage.activity-stream.showWeather": "false",
    "browser.newtabpage.activity-stream.widgets.enabled": "false",
}

def active_profile():
    root = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "mozilla/firefox"
    if not (root / "profiles.ini").exists():
        root = HOME / ".mozilla/firefox"
    settings = ConfigParser()
    settings.read(root / "profiles.ini")
    def resolved(value):
        path = Path(value)
        return path if path.is_absolute() else root / path

    installation_defaults = {
        resolved(settings[name]["Default"]) for name in settings.sections()
        if name.startswith("Install") and settings[name].get("Default")
    }
    installs = ConfigParser()
    installs.read(root / "installs.ini")
    installation_defaults.update(
        resolved(installs[name]["Default"]) for name in installs.sections()
        if installs[name].get("Default")
    )
    profiles = []
    for name in settings.sections():
        if name.startswith("Profile"):
            block = settings[name]
            path = resolved(block["Path"])
            try:
                used = (path / "compatibility.ini").stat().st_mtime
            except OSError:
                used = 0
            profiles.append((profile_open(path), path in installation_defaults, used, block.get("Default") == "1", path))
    if not profiles:
        raise SystemExit("No se encontró perfil de Firefox.")
    return max(profiles, key=lambda row: row[:-1])[-1]


def profile_open(profile):
    link = profile / "lock"
    try:
        tail = os.readlink(link).rsplit("+", 1)[-1]
        return tail.isdecimal() and (Path("/proc") / tail / "comm").read_text().strip() == "firefox"
    except OSError:
        return False


def atomic_text(path, content):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(content)
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def register(path, statement, syntax):
    prior = path.read_text(encoding="utf-8") if path.is_file() else ""
    start, stop = ((f"/* BEGIN {MARK} */", f"/* END {MARK} */") if syntax == "css"
                   else (f"// BEGIN {MARK}", f"// END {MARK}"))
    remaining = re.sub(re.escape(start) + r".*?" + re.escape(stop) + r"\n*", "", prior, flags=re.S)
    if statement:
        block = f"{start}\n{statement}\n{stop}\n"
        if syntax == "css":
            encoding = re.match(r'\s*@charset\s+"[^"]+"\s*;', remaining)
            offset = encoding.end() if encoding else 0
            remaining = remaining[:offset] + ("\n" if offset else "") + block + remaining[offset:]
        else:
            remaining = remaining.rstrip() + ("\n" if remaining else "") + block
    if remaining.strip():
        atomic_text(path, remaining)
    elif path.is_file():
        path.unlink()

PREF_LINE = re.compile(r'^user_pref\("(' + "|".join(map(re.escape, PREFS)) + r')",\s*(.+)\);\s*$')


def preference_lines(path, managed_only=False):
    if not path.is_file():
        return {}
    content = path.read_text(encoding="utf-8")
    if managed_only:
        match = re.search(rf"// BEGIN {MARK}\n(.*?)// END {MARK}", content, re.S)
        content = match[1] if match else ""
    result = {}
    for line in content.splitlines():
        match = PREF_LINE.match(line)
        if match:
            result[match[1]] = line.rstrip()
    return result


def restore_preferences(path, original):
    if not path.is_file():
        return
    content = path.read_text(encoding="utf-8")
    lines = [line for line in content.splitlines() if not PREF_LINE.match(line)]
    lines.extend(value for value in original.values() if value is not None)
    atomic_text(path, "\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("install", "uninstall"))
    args = parser.parse_args()
    profile = active_profile()
    if args.action == "uninstall" and profile_open(profile):
        raise SystemExit("Cierra Firefox normalmente para restaurar sus preferencias.")
    chrome = profile / "chrome"
    targets = (Path("user.js"), Path("chrome/userChrome.css"), Path("chrome/userContent.css"),
               Path("chrome/niebla-chrome.css"), Path("chrome/niebla-content.css"))
    backup = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state")) / "niebla/firefox" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup.mkdir(mode=0o700, parents=True)
    identity = sha256(str(profile).encode()).hexdigest()[:20]
    origin = backup.parent / (identity + ".json")
    prefs = profile / "prefs.js"
    if args.action == "install":
        # Los respaldos antiguos solo guardaban las preferencias que existían.
        # Marca las ausentes al migrar para distinguirlas de las nuevas claves.
        original = json.loads(origin.read_text(encoding="utf-8")) if origin.is_file() else {}
        prior_managed = preference_lines(profile / "user.js", managed_only=True)
        current = preference_lines(prefs)
        for key in PREFS:
            if key not in original:
                original[key] = None if key in prior_managed else current.get(key)
        atomic_text(origin, json.dumps(original, indent=2) + "\n")
    for file in targets:
        source = profile / file
        if source.is_file():
            destination = backup / file
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    if args.action == "install":
        chrome.mkdir(mode=0o700, exist_ok=True)
        for name in ("chrome", "content"):
            shutil.copy2(HERE / (name + ".css"), chrome / ("niebla-" + name + ".css"))
        register(chrome / "userChrome.css", '@import url("niebla-chrome.css");', "css")
        register(chrome / "userContent.css", '@import url("niebla-content.css");', "css")
        register(profile / "user.js", "\n".join(f'user_pref("{key}", {value});' for key, value in PREFS.items()), "js")
    else:
        register(chrome / "userChrome.css", "", "css")
        register(chrome / "userContent.css", "", "css")
        register(profile / "user.js", "", "js")
        if origin.is_file():
            restore_preferences(prefs, json.loads(origin.read_text(encoding="utf-8")))
        for name in ("chrome", "content"):
            (chrome / ("niebla-" + name + ".css")).unlink(missing_ok=True)

if __name__ == "__main__":
    main()
