#!/usr/bin/python3
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from niebla_features import process_start, project_for_path, project_paths, read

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


def job(action, pid, label="", value=""):
    subprocess.run(["busctl", "--user", "--timeout=2", "call", "org.niebla.Sistema", "/org/niebla/Sistema",
                    "org.niebla.Sistema", "Job", "ssss", action, str(pid), label, value],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def report_progress(value):
    owner = os.environ.get("NIEBLA_JOB_PID", "")
    if not owner.isdecimal() or not value.isdecimal() or not 0 <= int(value) <= 100:
        return 2
    job("progress", owner, value=value)
    return 0


def tracked(command):
    if not command:
        return 2
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    pid = os.getpid()
    path = STATE / f"{time.time_ns()}-{pid}.json"
    began = time.time()
    name = Path(command[0]).name
    if len(command) > 1 and command[1] in {"run", "dev", "build", "test", "compose", "check", "start"}:
        name += " " + command[1]
    if len(command) > 2 and command[1] == "run" and command[2] in {"dev", "build", "test", "check", "start"}:
        name += " " + command[2]
    cwd = Path.cwd().resolve()
    project = project_for_path(cwd, set(project_paths())) or cwd
    current = {"pid": pid, "identidad": process_start(pid), "proyecto": project.name, "ruta": str(cwd),
               "tarea": name, "inicio": began}
    write_json(path, current)
    label = f"{current['proyecto']} · {name}"
    job("start", pid, label)
    status = 1
    try:
        status = subprocess.call(command, env=os.environ | {"NIEBLA_JOB_PID": str(pid)})
    except FileNotFoundError:
        status = 127
    except KeyboardInterrupt:
        status = 130
    finally:
        current.update(fin=time.time(), resultado=status)
        write_json(path, current)
        job("finish", pid)
    event("Proceso terminado" if status == 0 else "Proceso con incidencias",
          f"{label} · {int(time.time()-began)} s · código {status}", notify=True)
    return status


def projects():
    return [str(path) for path in project_paths()]


def directory_services(project):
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


def services(project):
    commands = [(label, command, project) for label, command in directory_services(project)]
    if not commands:
        try:
            children = sorted(project.iterdir())
        except OSError:
            return commands
        for child in children:
            if child.is_dir() and not child.name.startswith(".") and child.name != "node_modules":
                commands.extend((f"{child.name} · {label}", command, child)
                                for label, command in directory_services(child))
    return commands


def start(argv):
    subprocess.Popen(argv, cwd=HOME, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_editor(path):
    editor = HOME / ".local/bin/code"
    if editor.is_file() and os.access(editor, os.X_OK):
        start([str(editor), "--new-window", str(path)])
    elif shutil.which("code"):
        start(["code", "--new-window", str(path)])
    else:
        start(["dolphin", str(path)])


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
            registered = read(REGISTRY, [])
            registered = {value for value in registered if isinstance(value, str)} if isinstance(registered, list) else set()
            registered.add(str(Path(path).resolve()))
            write_json(REGISTRY, sorted(registered))
    if not path or not Path(path).is_dir():
        return 0
    project = Path(path).resolve()
    path = str(project)
    candidates = services(project)
    options = ["editor", "Abrir VS Code", "sesion", "Abrir VS Code y Konsole", "historial", "Ver sesiones recientes"]
    options.extend(["codex", "Retomar en Codex"])
    for index, (label, _, _) in enumerate(candidates):
        options.extend([str(index), f"Ejecutar {label} en Konsole"])
    action = dialog("--menu", f"{project.name} · Git y terminal local", *options)
    if action in ("editor", "sesion"):
        open_editor(path)
    if action == "sesion":
        start(["konsole", "--separate", "--profile", "Niebla · Crepúsculo", "--workdir", path])
    if action.isdigit() and int(action) < len(candidates):
        _, command, directory = candidates[int(action)]
        if shutil.which(command[0]):
            start(["konsole", "--hold", "--separate", "--profile", "Niebla · Crepúsculo", "--workdir", str(directory),
                   "-e", str(HOME / ".local/bin/niebla-run"), *command])
    if action == "codex":
        from niebla_codex_resume import resume
        resume(project, dialog, start)
    if action == "historial":
        lines = []
        roots = {Path(item) for item in known} | {project}
        for file in sorted(STATE.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
            try:
                data = json.loads(file.read_text())
                matches = (project_for_path(Path(data["ruta"]).resolve(), roots) == project
                           if "ruta" in data else data["proyecto"] == project.name)
                if matches:
                    lines.append(f"{data['tarea']}  ·  código {data.get('resultado', 'en curso')}")
                    if len(lines) == 15:
                        break
            except (OSError, KeyError, TypeError, ValueError):
                continue
        dialog("--msgbox", "\n".join(lines) or "Aún no hay procesos registrados en este proyecto.")
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--continuity"] and len(sys.argv) == 3:
        root = Path(sys.argv[2])
        if root.is_absolute() and root.is_dir():
            open_editor(root)
            sys.exit(0)
        sys.exit(2)
    if sys.argv[1:3] == ["run", "--report"]:
        sys.exit(report_progress(sys.argv[3]) if len(sys.argv) == 4 else 2)
    sys.exit(tracked(sys.argv[2:]) if sys.argv[1:2] == ["run"] else launch())
