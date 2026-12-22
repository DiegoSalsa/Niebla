# SPDX-License-Identifier: MIT
"""Explicitly mapped projects, safe paths and non-destructive three-way synchronization."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import select
import shutil
import stat
import subprocess
import tempfile
from threading import BoundedSemaphore, RLock
from time import monotonic
import uuid

import niebla_core as core
from niebla_link_settings import decision
import niebla_link_sync_state as sync_state
import niebla_link_transport as net
from niebla_privacy import CREDENTIAL

MAX_FILES = 1000
MAX_TOTAL = 2 * 1024 ** 3
HARD_MAX_FILES = 5000
HARD_MAX_TOTAL = 8 * 1024 ** 3
MIN_TOTAL = 1024 ** 2
MAX_CANDIDATES = 20000
MAX_CANDIDATE_BYTES = 8 * 1024 ** 2
PROJECT_JSON_LIMIT = 4 * 1024 ** 2
DEFAULT_LIMITS = {"files": MAX_FILES, "totalBytes": MAX_TOTAL}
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


def validate_limits(value):
    if (not isinstance(value, dict) or value.keys() != DEFAULT_LIMITS.keys()
            or type(value["files"]) is not int or type(value["totalBytes"]) is not int
            or not 1 <= value["files"] <= HARD_MAX_FILES
            or not MIN_TOTAL <= value["totalBytes"] <= HARD_MAX_TOTAL):
        raise ValueError("Límites inválidos: 1–5000 archivos y 1–8192 MiB por proyecto.")
    return value.copy()


def negotiated_limits(local, remote=None):
    left = validate_limits(local)
    right = validate_limits(DEFAULT_LIMITS if remote is None else remote)
    return {key: min(left[key], right[key]) for key in DEFAULT_LIMITS}


def check_limits(count, size, limits):
    if count > limits["files"] or size > limits["totalBytes"]:
        raise net.Rejected(413, f"El proyecto supera el límite autorizado de {limits['files']} archivos o "
                                f"{limits['totalBytes'] // MIN_TOTAL} MiB.")


def check_inventory(files, limits):
    check_limits(len(files), sum(item["size"] for item in files.values()), limits)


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


def git_project(root):
    if not shutil.which("git"):
        return False
    probe = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
                           capture_output=True, timeout=5)
    return probe.returncode == 0 and probe.stdout.strip() == b"true"


def candidates(root, git=None):
    if git is None:
        git = git_project(root)
    if git:
        command = ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"]
        listing, count, deadline = bytearray(), 0, monotonic() + 15
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
            try:
                while True:
                    remaining = deadline - monotonic()
                    if remaining <= 0 or not select.select([process.stdout], [], [], remaining)[0]:
                        raise subprocess.TimeoutExpired(command, 15)
                    chunk = os.read(process.stdout.fileno(), CHUNK)
                    if not chunk:
                        break
                    count += chunk.count(b"\0")
                    if count > MAX_CANDIDATES or len(listing) + len(chunk) > MAX_CANDIDATE_BYTES:
                        raise net.Rejected(413, "El proyecto excede el límite de exploración.")
                    listing.extend(chunk)
                status = process.wait(timeout=max(0.01, deadline - monotonic()))
                if status:
                    raise subprocess.CalledProcessError(status, command)
            finally:
                if process.poll() is None:
                    process.kill()
        yield from sorted(set(os.fsdecode(item) for item in bytes(listing).split(b"\0") if item))
        return
    count = 0
    for directory, children, files in os.walk(root, followlinks=False):
        count += 1 + len(files)
        if count > MAX_CANDIDATES:
            raise net.Rejected(413, "El proyecto excede el límite de exploración.")
        children[:] = sorted(child for child in children if safe_part(child) and not (Path(directory) / child).is_symlink())
        for name in sorted(files):
            yield str((Path(directory) / name).relative_to(root))


def manifest(root, authorize, limits=DEFAULT_LIMITS):
    limits = validate_limits(limits)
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
        check_limits(len(files), total, limits)
    return {"files": files, "excluded": excluded, "limits": limits}


def validate_manifest(value, limits=DEFAULT_LIMITS):
    limits = validate_limits(limits)
    if not isinstance(value, dict) or not isinstance(value.get("files"), dict):
        raise ValueError("Inventario de proyecto inválido.")
    files = value["files"]
    check_limits(len(files), 0, limits)
    for name, item in files.items():
        relative_path(name)
        validate_entry(item)
    check_inventory(files, limits)
    return files


def stored_projects(records, peers, pending=False):
    result = {}
    for peer, mappings in records.items():
        if (not net.DEVICE.fullmatch(peer) or not isinstance(mappings, dict)
                or (peers is not None and peer not in peers)):
            continue
        for alias, files in mappings.items():
            try:
                alias_name(alias)
            except ValueError:
                continue
            if not isinstance(files, dict) or (peers is not None and alias not in peers[peer].get("projects", {})):
                continue
            for name, value in files.items():
                try:
                    relative_path(name)
                    if pending:
                        if not isinstance(value, dict) or value.keys() != {"local", "remote"}:
                            continue
                        value = {side: validate_entry(value[side]) if value[side] is not None else None
                                 for side in ("local", "remote")}
                    else:
                        value = validate_entry(value)
                except (ValueError, TypeError):
                    continue
                result.setdefault(peer, {}).setdefault(alias, {})[name] = value
    return result


def check_capacity(root, name, new, authorize, limits):
    """Check real working-tree usage before accepting direct file operations."""
    limits = validate_limits(limits)
    target = path_in(root, name)
    git = git_project(root)
    sizes = {}
    total = 0
    for index, candidate in enumerate(candidates(root, git)):
        if index % 64 == 0:
            authorize()
        try:
            path = root.joinpath(*relative_path(candidate).parts)
            if path.resolve(strict=False) != path:
                continue
            info = path.lstat()
        except (OSError, ValueError) as error:
            if isinstance(error, net.Rejected):
                raise
            continue
        if stat.S_ISREG(info.st_mode) and info.st_size <= net.MAX_FILE:
            sizes[candidate] = info.st_size
            total += info.st_size
            if len(sizes) > HARD_MAX_FILES or total > HARD_MAX_TOTAL:
                raise net.Rejected(413, "El proyecto supera los límites máximos de exploración.")
    authorize()
    current = sizes.get(name)
    if new is None:
        if current is None:
            raise net.Rejected(409, "El archivo no pertenece al inventario compartido.")
        check_limits(len(sizes), total, limits)
        return
    if current is None:
        if target.exists():
            raise net.Rejected(409, "El archivo existente está excluido del inventario compartido.")
        if git:
            ignored = subprocess.run(["git", "-C", str(root), "check-ignore", "-q", "--", name], timeout=5)
            if ignored.returncode == 0:
                raise net.Rejected(409, "El archivo está ignorado por Git en el equipo receptor.")
            if ignored.returncode != 1:
                raise net.Rejected(409, "No se pudo comprobar el archivo con Git.")
    check_limits(len(sizes) + (current is None), total - (current or 0) + new["size"], limits)


class Projects:
    def __init__(self, directory, peers=None):
        self.directory = directory
        self.path = directory / "project-baselines.json"
        self.lock = RLock()
        self.write_lock = RLock()
        self.slots = BoundedSemaphore(3)
        baselines, conflicts = sync_state.load(self.path)
        self.baselines = stored_projects(baselines, peers)
        self.conflicts = stored_projects(conflicts, peers, pending=True)
        if baselines != self.baselines or conflicts != self.conflicts:
            sync_state.save(self.path, self.baselines, self.conflicts)

    def store(self, baselines, conflicts):
        if baselines != self.baselines or conflicts != self.conflicts:
            sync_state.save(self.path, baselines, conflicts)
            self.baselines, self.conflicts = baselines, conflicts

    def replace_project(self, records, peer, alias, files):
        mappings = sync_state.replace(records.get(peer, {}), alias, files)
        return sync_state.replace(records, peer, mappings)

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

    def install(self, root, name, previous, new, writer, authorize, preserve=False, limits=DEFAULT_LIMITS):
        validate_entry(new)
        authorize()
        check_capacity(root, name, new, authorize, limits)
        # Do not create user project directories for an incomplete or abusive
        # transfer. Validate the private staged data and quota first.
        with self.transfer(), tempfile.TemporaryFile(dir=self.directory) as incoming:
            writer(incoming)
            incoming.flush()
            incoming.seek(0)
            contents = scan(incoming, authorize)
            if contents["size"] != new["size"] or contents["digest"] != new["digest"]:
                raise net.Rejected(409, "Los datos recibidos no coinciden con el archivo anunciado.")
            with self.write_lock:
                authorize()
                self.commit_file(root, name, previous, new, incoming, authorize, preserve, limits)

    def commit_file(self, root, name, previous, new, incoming, authorize, preserve, limits):
        with parent_directory(root, name, create=True) as (parent, filename):
            temporary = ".niebla-part-" + uuid.uuid4().hex
            descriptor = os.open(temporary, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
            with os.fdopen(descriptor, "w+b") as file:
                try:
                    incoming.seek(0)
                    while chunk := incoming.read(CHUNK):
                        authorize()
                        file.write(chunk)
                    file.flush()
                    check_capacity(root, name, new, authorize, limits)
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
            updated = self.replace_project(self.baselines, peer, alias, current | values)
            pending = {name: item for name, item in self.conflicts.get(peer, {}).get(alias, {}).items() if name not in values}
            self.store(updated, self.replace_project(self.conflicts, peer, alias, pending))

    def record_conflicts(self, peer, alias, values, missing, authorize):
        with self.lock:
            authorize()
            current = {name: item for name, item in self.baselines.get(peer, {}).get(alias, {}).items() if name not in missing}
            pending = {name: item for name, item in self.conflicts.get(peer, {}).get(alias, {}).items() if name not in missing}
            self.store(self.replace_project(self.baselines, peer, alias, current),
                       self.replace_project(self.conflicts, peer, alias, pending | values))

    def guard_conflict(self, peer, alias, name, previous, new, resolving):
        relative_path(name)
        with self.lock:
            if previous != new and not resolving and name in self.conflicts.get(peer, {}).get(alias, {}):
                raise net.Rejected(409, "El archivo tiene un conflicto pendiente de resolución.")

    def view(self):
        with self.lock:
            return {peer: {alias: dict(items) for alias, items in projects.items()}
                    for peer, projects in self.conflicts.items()}

    def forget(self, peer, alias=None):
        with self.lock:
            if alias is None:
                self.store(sync_state.replace(self.baselines, peer, {}), sync_state.replace(self.conflicts, peer, {}))
            else:
                self.store(self.replace_project(self.baselines, peer, alias, {}),
                           self.replace_project(self.conflicts, peer, alias, {}))

    def synchronize(self, peer, alias, root, request, download, upload, authorize, resolution=None, limits=DEFAULT_LIMITS):
        limits = validate_limits(limits)
        remote = request("/v1/projects/manifest", {"project": alias, "limits": limits})
        if not isinstance(remote, dict):
            raise ValueError("Inventario remoto inválido.")
        limits = negotiated_limits(limits, remote.get("limits"))
        there = validate_manifest(remote, limits)
        local = manifest(root, authorize, limits)
        here = local["files"]
        with self.lock:
            base = self.baselines.get(peer, {}).get(alias, {}).copy()
            old_conflicts = self.conflicts.get(peer, {}).get(alias, {}).copy()
        common, conflicts, missing, transfers = {}, {}, set(), []
        projected_here, projected_there = dict(here), dict(there)
        updated = 0
        for name in sorted(here.keys() | there.keys() | base.keys() | old_conflicts.keys()):
            if resolution and name != resolution["path"]:
                continue
            authorize()
            left, right, baseline = here.get(name), there.get(name), base.get(name)
            if left is None and right is None:
                missing.add(name)
                continue
            action = decision(left, right, baseline)
            if left != right:
                if (baseline is not None and (left is None or right is None)) or name in old_conflicts:
                    action = "conflict"
                if resolution:
                    current = {"local": left, "remote": right}
                    if current != old_conflicts.get(name) or current != {"local": resolution["local"], "remote": resolution["remote"]}:
                        action = "conflict"
                    elif resolution["choice"] == "local" and left is not None:
                        action = "push"
                    elif resolution["choice"] == "remote" and right is not None:
                        action = "pull"
                    else:
                        action = "conflict"  # Never propagate a deletion.
            if action == "same":
                if baseline != left or name in old_conflicts:
                    common[name] = left
            elif action == "push":
                projected_there[name] = left
                transfers.append((name, action, left, right))
            elif action == "pull":
                projected_here[name] = right
                transfers.append((name, action, left, right))
            else:
                conflicts[name] = {"local": left, "remote": right}
        # Save detected differences before any network transfer, even if the
        # planned synchronization subsequently fails or exceeds its limits.
        self.record_conflicts(peer, alias, conflicts, missing, authorize)
        # The union of two individually valid inventories can exceed the quota.
        # Reject the plan before sending anything and apply reductions first.
        check_inventory(projected_here, limits)
        check_inventory(projected_there, limits)

        def size_change(operation):
            _, action, left, right = operation
            delta = (left["size"] if left else 0) - (right["size"] if right else 0)
            return delta if action == "push" else -delta

        for name, action, left, right in sorted(transfers, key=size_change):
            authorize()
            try:
                if action == "push":
                    with self.stage(root, name, left, authorize) as staged:
                        upload(name, right, left, staged, bool(resolution), limits)
                    common[name] = left
                    updated += 1
                elif action == "pull":
                    def authorize_write():
                        authorize()
                        self.guard_conflict(peer, alias, name, left, right, bool(resolution))

                    self.install(root, name, left, right, lambda target: download(name, right, target, limits, left, bool(resolution)), authorize_write,
                                 preserve=bool(resolution), limits=limits)
                    common[name] = right
                    updated += 1
            except net.Rejected as error:
                if error.code != 409:
                    raise
                self.record_conflicts(peer, alias, {name: {"local": left, "remote": right}}, set(), authorize)
        if common:
            request("/v1/projects/ack", {"project": alias, "files": common, "limits": limits})
            self.remember(peer, alias, common, authorize)
        with self.lock:
            authorize()
            current = self.conflicts.get(peer, {}).get(alias, {})
        return updated, len(current), local["excluded"] + (remote.get("excluded", 0) if type(remote.get("excluded")) is int else 0)
