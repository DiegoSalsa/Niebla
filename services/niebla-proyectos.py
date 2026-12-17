#!/usr/bin/python3
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

HOME = Path.home()
DATA = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local/share")) / "niebla"
STATE = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state")) / "niebla" / "sesiones"
REGISTRY = DATA / "proyectos.json"


def dialog(*args):
    try:
        return subprocess.check_output(["kdialog", "--title", "Proyectos · Niebla", *args], text=True).strip()
    except subprocess.CalledProcessError:
        return ""


def write_json(path, content):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(content, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def event(title, detail, notify=False):
    if notify:
        subprocess.run(["notify-send", "-a", "Niebla", title, detail], check=False)
    subprocess.run(["busctl", "--user", "--timeout=2", "call", "org.niebla.Sistema", "/org/niebla/Sistema",
                    "org.niebla.Sistema", "Event", "ss", title, detail],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def tracked(command):
    if not command:
        return 2
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = STATE / f"{time.time_ns()}-{os.getpid()}.json"
    began = time.time()
    name = " ".join(command[:2])
    current = {"pid": os.getpid(), "proyecto": Path.cwd().name, "ruta": str(Path.cwd()),
               "tarea": name, "inicio": began}
    write_json(path, current)
    event("Proceso iniciado", f"{current['proyecto']} · {name}")
    try:
        try:
            status = subprocess.call(command)
        except FileNotFoundError:
            status = 127
    except KeyboardInterrupt:
        status = 130
    current.update(fin=time.time(), resultado=status)
    write_json(path, current)
    event("Proceso terminado" if status == 0 else "Proceso con incidencias",
          f"{current['proyecto']} · {name} · {int(time.time()-began)} s · código {status}", notify=True)
    return status


def projects():
    try:
        known = json.loads(REGISTRY.read_text())
    except (OSError, ValueError):
        known = []
    for parent in (HOME / "Proyectos", HOME / "Projects", HOME / "src"):
        if parent.is_dir():
            for child in parent.iterdir():
                if child.is_dir() and any((child / marker).exists() for marker in (".git", "package.json", "pyproject.toml", "Cargo.toml", "compose.yaml")):
                    known.append(str(child))
    return sorted({str(Path(item).expanduser().resolve()) for item in known if Path(item).expanduser().is_dir()})


def services(project):
    commands = []
    if (project / "package.json").is_file():
        try:
            definition = json.loads((project / "package.json").read_text())
            for key in ("dev", "build", "test"):
                if key in definition.get("scripts", {}):
                    manager = "pnpm" if (project / "pnpm-lock.yaml").is_file() else "npm"
                    commands.append((f"{manager} run {key}", [manager, "run", key]))
        except (OSError, ValueError, TypeError):
            pass
    if any((project / manifest).is_file() for manifest in ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml")):
        commands.append(("docker compose up", ["docker", "compose", "up"]))
    return commands


def start(argv):
    subprocess.Popen(argv, cwd=HOME, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def launch():
    known = projects()
    if len(sys.argv) > 2:
        path = str(Path(sys.argv[2]).resolve())
    else:
        menu = [value for item in known for value in (item, f"{Path(item).name} · {item}")]
        path = dialog("--menu", "Abre un proyecto registrado o añade una carpeta", *menu, "+", "Registrar carpeta")
    if path == "+":
        path = dialog("--getexistingdirectory", str(HOME / "Proyectos"))
        if path:
            DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
            write_json(REGISTRY, sorted(set(known + [path])))
    if not path or not Path(path).is_dir():
        return 0
    project = Path(path)
    candidates = services(project)
    options = ["editor", "Abrir VS Code", "sesion", "Abrir VS Code y Konsole", "historial", "Ver sesiones recientes"]
    for index, (label, _) in enumerate(candidates):
        options.extend([str(index), f"Ejecutar {label} en Konsole"])
    action = dialog("--menu", f"{project.name} · Git y terminal local", *options)
    if action in ("editor", "sesion"):
        start([str(HOME / ".local/bin/code"), "--new-window", path])
    if action == "sesion":
        start(["konsole", "--separate", "--profile", "Niebla · Crepúsculo", "--workdir", path])
    if action.isdigit() and int(action) < len(candidates):
        command = candidates[int(action)][1]
        if shutil.which(command[0]):
            start(["konsole", "--hold", "--separate", "--profile", "Niebla · Crepúsculo", "--workdir", path,
                   "-e", str(HOME / ".local/bin/niebla-run"), *command])
    if action == "historial":
        lines = []
        for file in sorted(STATE.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
            try:
                data = json.loads(file.read_text())
                matches = data.get("ruta") == str(project) if "ruta" in data else data["proyecto"] == project.name
                if matches:
                    lines.append(f"{data['tarea']}  ·  código {data.get('resultado', 'en curso')}")
                    if len(lines) == 15:
                        break
            except (OSError, KeyError, ValueError):
                continue
        dialog("--msgbox", "\n".join(lines) or "Aún no hay procesos registrados en este proyecto.")
    return 0


if __name__ == "__main__":
    sys.exit(tracked(sys.argv[2:]) if sys.argv[1:2] == ["run"] else launch())
