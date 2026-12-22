# SPDX-License-Identifier: MIT
"""Explicitly mapped projects, safe paths and non-destructive three-way synchronization."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
from threading import BoundedSemaphore, RLock
from time import monotonic
import uuid

import niebla_core as core
from niebla_link_settings import decision, fingerprint
import niebla_link_transport as net
from niebla_privacy import CREDENTIAL

MAX_FILES = 1000
MAX_TOTAL = 2 * 1024 ** 3
CHUNK = 65536
PRIVATE = {".git", ".ssh", ".gnupg", ".aws", ".docker", ".kube", ".pki", ".config", "keyrings",
           "node_modules", "__pycache__", "build", "dist", "target", "vendor", "venv", "credentials",
           "credentials.json", "secrets", "secrets.json", "authorized_keys", "known_hosts", "id_rsa", "id_ed25519"}
HIDDEN = {".gitignore", ".gitattributes", ".gitmodules", ".editorconfig", ".github"}
KEY_EXTENSIONS = (".pem", ".key", ".p12", ".pfx", ".kdbx", ".ovpn", ".nmconnection")
DIGEST = re.compile(r"[0-9a-f]{64}")


def alias_name(value):
    if (not isinstance(value, str) or not value.strip() or not 0 < len(value.encode()) <= 100 or value in (".", "..")
            or not all(char.isprintable() and char not in "/\\" for char in value)):
        raise ValueError("Nombre de proyecto inválido.")
    return value


def safe_part(part):
    name = part.casefold()
    return (bool(part) and part not in (".", "..") and all(char.isprintable() and char not in "/\\" for char in part)
            and name not in PRIVATE and not name.startswith((".env", "id_"))
            and not name.endswith(KEY_EXTENSIONS) and (not name.startswith(".") or name in HIDDEN))


def relative_path(value):
    if (not isinstance(value, str) or not 0 < len(value.encode()) <= 240
            or not all(safe_part(part) for part in value.split("/"))):
        raise ValueError("Ruta de proyecto excluida o inválida.")
    route = PurePosixPath(value)
    if route.is_absolute() or str(route) != value:
        raise ValueError("Ruta de proyecto inválida.")
    return route


def project_root(value):
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError("Selecciona una carpeta de proyecto local.")
    root = Path(value).resolve(strict=True)
    if (not root.is_dir() or root in (core.HOME, Path("/")) or any(part.casefold() in PRIVATE for part in root.parts)
            or root.is_relative_to(core.NIEBLA) or root.is_relative_to(core.STATE)):
        raise ValueError("Carpeta privada o no apta para compartir.")
    return root


def path_in(root, name):
    root = Path(root)
    if root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError("La carpeta compartida cambió de ubicación.")
    route = relative_path(name)
    target = root.joinpath(*route.parts)
    if target.resolve(strict=False) != target or not target.is_relative_to(root):
        raise ValueError("No se permiten enlaces simbólicos ni rutas fuera del proyecto.")
    return target


@contextmanager
def parent_directory(root, name, create=False):
    """Walk the directory tree with no-follow descriptors to confine file I/O."""
    path_in(root, name)
    route = relative_path(name)
    descriptor = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        for part in Path(root).parts[1:]:
            child = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        for part in route.parts[:-1]:
            try:
                child = os.open(part, flags, dir_fd=descriptor)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(part, mode=0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
                child = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        yield descriptor, route.name
    finally:
        os.close(descriptor)


def register(root):
    path = core.DATA / "niebla/proyectos.json"
    known = core.read_json(path, [])
    if not isinstance(known, list):
        raise ValueError("Registro de proyectos inválido.")
    if str(root) not in known:
        core.write_json(path, known + [str(root)])


def validate_entry(value):
    if (not isinstance(value, dict) or value.keys() != {"digest", "size", "executable"}
            or not isinstance(value["digest"], str) or not DIGEST.fullmatch(value["digest"])
            or type(value["size"]) is not int or not 0 <= value["size"] <= net.MAX_FILE
            or type(value["executable"]) is not bool):
        raise ValueError("Metadatos de archivo inválidos.")
    return value


def scan(file, authorize, target=None):
    info = os.fstat(file.fileno())
    if not stat.S_ISREG(info.st_mode) or info.st_size > net.MAX_FILE:
        raise ValueError("Archivo excluido por tamaño o tipo.")
    digest, tail, total = sha256(), "", 0
    while chunk := file.read(CHUNK):
        authorize()
        total += len(chunk)
        if total > net.MAX_FILE:
            raise ValueError("El archivo excede el tamaño permitido.")
        candidate = tail + chunk.decode("utf-8", errors="replace")
        if CREDENTIAL.search(candidate):
            raise ValueError("Archivo excluido por posibles credenciales.")
        tail = candidate[-1024:]
        digest.update(chunk)
        if target is not None:
            target.write(chunk)
    if total != info.st_size:
        raise ValueError("El archivo cambió mientras se leía.")
    return {"digest": digest.hexdigest(), "size": total, "executable": bool(info.st_mode & stat.S_IXUSR)}


def open_regular(parent, name):
    return os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent), "rb")


def entry(root, name, authorize):
    try:
        with parent_directory(root, name) as (parent, filename):
            with open_regular(parent, filename) as source:
                return scan(source, authorize)
    except FileNotFoundError:
        return None


def candidates(root):
    if shutil.which("git"):
        probe = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
                               capture_output=True, timeout=5)
        if probe.returncode == 0 and probe.stdout.strip() == b"true":
            listing = subprocess.run(["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                                     capture_output=True, check=True, timeout=15)
            yield from sorted(set(os.fsdecode(item) for item in listing.stdout.split(b"\0") if item))
            return
    for directory, children, files in os.walk(root, followlinks=False):
        children[:] = sorted(child for child in children if safe_part(child) and not (Path(directory) / child).is_symlink())
        for name in sorted(files):
            yield str((Path(directory) / name).relative_to(root))


def manifest(root, authorize):
    files, excluded, total = {}, 0, 0
    for name in candidates(root):
        authorize()
        try:
            item = entry(root, name, authorize)
        except (OSError, ValueError) as error:
            if isinstance(error, net.Rejected):
                raise
            excluded += 1
            continue
        if item is None:
            continue
        files[name] = item
        total += item["size"]
        if len(files) > MAX_FILES or total > MAX_TOTAL:
            raise net.Rejected(413, "El proyecto supera el límite de 1000 archivos o 2 GiB.")
    return {"files": files, "excluded": excluded}


def validate_manifest(value):
    if not isinstance(value, dict) or not isinstance(value.get("files"), dict) or len(value["files"]) > MAX_FILES:
        raise ValueError("Inventario de proyecto inválido.")
    files = value["files"]
    for name, item in files.items():
        relative_path(name)
        validate_entry(item)
    if sum(item["size"] for item in files.values()) > MAX_TOTAL:
        raise ValueError("El proyecto remoto excede el tamaño permitido.")
    return files


class Projects:
    def __init__(self, directory):
        self.directory = directory
        self.path = directory / "project-baselines.json"
        self.baselines = core.read_json(self.path, {})
        self.conflicts = {}
        self.lock = RLock()
        self.write_lock = RLock()
        self.slots = BoundedSemaphore(3)

    @contextmanager
    def transfer(self):
        if not self.slots.acquire(blocking=False):
            raise net.Rejected(503, "Hay otras transferencias de proyectos en curso.")
        try:
            yield
        finally:
            self.slots.release()

    def stage(self, root, name, expected, authorize):
        validate_entry(expected)
        if not self.slots.acquire(blocking=False):
            raise net.Rejected(503, "Hay otras transferencias de proyectos en curso.")
        temporary = None
        try:
            temporary = tempfile.TemporaryFile(dir=self.directory)
            with parent_directory(root, name) as (parent, filename):
                with open_regular(parent, filename) as source:
                    actual = scan(source, authorize, temporary)
            if actual != expected:
                raise net.Rejected(409, "El archivo de origen cambió durante la sincronización.")
            temporary.seek(0)
            return net.FileResponse(temporary, actual["size"], authorize, self.slots.release)
        except BaseException:
            if temporary is not None:
                temporary.close()
            self.slots.release()
            raise

    def install(self, root, name, previous, new, writer, authorize, preserve=False):
        validate_entry(new)
        authorize()
        with self.transfer(), parent_directory(root, name, create=True) as (parent, filename):
            temporary = ".niebla-part-" + uuid.uuid4().hex
            descriptor = os.open(temporary, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
            with os.fdopen(descriptor, "w+b") as file:
                try:
                    writer(file)
                    file.flush()
                    file.seek(0)
                    contents = scan(file, authorize)
                    if contents["size"] != new["size"] or contents["digest"] != new["digest"]:
                        raise net.Rejected(409, "Los datos recibidos no coinciden con el archivo anunciado.")
                    with self.write_lock:
                        authorize()
                        with parent_directory(root, name) as (current, _):
                            first, second = os.fstat(parent), os.fstat(current)
                            if (first.st_dev, first.st_ino) != (second.st_dev, second.st_ino):
                                raise net.Rejected(409, "La carpeta de destino cambió durante la transferencia.")
                        try:
                            with open_regular(parent, filename) as source:
                                actual = scan(source, authorize)
                                mode = stat.S_IMODE(os.fstat(source.fileno()).st_mode) & 0o666
                        except FileNotFoundError:
                            actual, mode = None, 0o600
                        if actual != previous:
                            raise net.Rejected(409, "El archivo de destino cambió; se conserva el original.")
                        if actual is not None and preserve:
                            saved = self.directory / "project-conflicts"
                            saved.mkdir(mode=0o700, exist_ok=True)
                            backup = saved / f"{uuid.uuid4().hex}-{filename[:60]}"
                            with open_regular(parent, filename) as source, backup.open("xb") as output:
                                if scan(source, authorize, output) != previous:
                                    raise net.Rejected(409, "El archivo cambió al guardar su copia previa.")
                                backup.chmod(0o600)
                        os.fchmod(file.fileno(), mode | (0o100 if new["executable"] else 0))
                        authorize()
                        if previous is None:
                            # A new file must never replace one created concurrently.
                            try:
                                os.link(temporary, filename, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
                            except FileExistsError as error:
                                raise net.Rejected(409, "Se creó un archivo de destino durante la transferencia.") from error
                        else:
                            # Revalidate after staging and any conflict backup; replacements are atomic.
                            with open_regular(parent, filename) as source:
                                if scan(source, authorize) != previous:
                                    raise net.Rejected(409, "El archivo de destino volvió a cambiar.")
                            os.replace(temporary, filename, src_dir_fd=parent, dst_dir_fd=parent)
                finally:
                    try:
                        os.unlink(temporary, dir_fd=parent)
                    except FileNotFoundError:
                        pass

    def remember(self, peer, alias, values, authorize):
        with self.lock:
            authorize()
            current = self.baselines.get(peer, {}).get(alias, {})
            updated = self.baselines | {peer: self.baselines.get(peer, {}) | {alias: current | values}}
            core.write_json(self.path, updated)
            self.baselines = updated
            conflicts = self.conflicts.get(peer, {}).get(alias, {})
            for name in values:
                conflicts.pop(name, None)

    def view(self):
        with self.lock:
            return {peer: {alias: dict(items) for alias, items in projects.items()}
                    for peer, projects in self.conflicts.items()}

    def forget(self, peer, alias=None):
        with self.lock:
            if alias is None:
                self.conflicts.pop(peer, None)
                updated = {key: value for key, value in self.baselines.items() if key != peer}
            else:
                self.conflicts.get(peer, {}).pop(alias, None)
                updated = self.baselines | {peer: {key: value for key, value in self.baselines.get(peer, {}).items() if key != alias}}
            core.write_json(self.path, updated)
            self.baselines = updated

    def synchronize(self, peer, alias, root, request, download, upload, authorize, resolution=None):
        local = manifest(root, authorize)
        remote = request("/v1/projects/manifest", {"project": alias})
        there = validate_manifest(remote)
        here = local["files"]
        with self.lock:
            base = self.baselines.get(peer, {}).get(alias, {}).copy()
            old_conflicts = self.conflicts.get(peer, {}).get(alias, {}).copy()
        common, conflicts = {}, {}
        updated = 0
        for name in sorted(here.keys() | there.keys() | base.keys()):
            if resolution and name != resolution["path"]:
                continue
            authorize()
            left, right, baseline = here.get(name), there.get(name), base.get(name)
            if left is None and right is None:
                continue
            action = decision(left, right, baseline)
            if baseline is not None and (left is None or right is None):
                action = "conflict"  # Never propagate a deletion.
            if resolution:
                current = {"local": left, "remote": right}
                if current != old_conflicts.get(name) or current != {"local": resolution["local"], "remote": resolution["remote"]}:
                    action = "conflict"
                elif resolution["choice"] == "local" and left is not None:
                    action = "push"
                elif resolution["choice"] == "remote" and right is not None:
                    action = "pull"
            try:
                if action == "same":
                    if baseline != left:
                        common[name] = left
                elif action == "push":
                    with self.stage(root, name, left, authorize) as staged:
                        upload(name, right, left, staged, bool(resolution))
                    common[name] = left
                    updated += 1
                elif action == "pull":
                    self.install(root, name, left, right, lambda target: download(name, right, target), authorize,
                                 preserve=bool(resolution))
                    common[name] = right
                    updated += 1
                else:
                    conflicts[name] = {"local": left, "remote": right}
            except net.Rejected as error:
                if error.code != 409:
                    raise
                conflicts[name] = {"local": left, "remote": right}
        if common:
            request("/v1/projects/ack", {"project": alias, "files": common})
            self.remember(peer, alias, common, authorize)
        with self.lock:
            authorize()
            current = self.conflicts.setdefault(peer, {}).setdefault(alias, {})
            if resolution:
                current.pop(resolution["path"], None)
            else:
                current.clear()
            current.update(conflicts)
        return updated, len(current), local["excluded"] + (remote.get("excluded", 0) if type(remote.get("excluded")) is int else 0)
