# SPDX-License-Identifier: MIT
"""Private Markdown shared by local agents."""
from pathlib import Path
import re
import shutil
import tempfile

import niebla_core as core


def location():
    return core.NIEBLA / "memory"


def copy_notes(source, destination):
    if source.is_symlink() or not source.is_dir():
        raise ValueError(f"Carpeta de memoria inválida: {source}")
    destination.mkdir(mode=0o700)
    for item in source.iterdir():
        target = destination / item.name
        if item.is_symlink():
            raise ValueError(f"La memoria contiene un enlace: {item}")
        if item.is_dir():
            copy_notes(item, target)
        elif item.is_file():
            with target.open("xb") as output:
                with item.open("rb") as content:
                    shutil.copyfileobj(content, output)
            target.chmod(0o600)
        else:
            raise ValueError(f"La memoria contiene un archivo especial: {item}")


def restore(source):
    destination = location()
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".memory-") as temporary:
        stage = Path(temporary) / "new"
        previous = Path(temporary) / "previous"
        copy_notes(source, stage)
        if destination.exists():
            destination.rename(previous)
        try:
            stage.rename(destination)
        except OSError:
            if previous.exists():
                previous.rename(destination)
            raise


def link(home, guidance):
    override = home / "AGENTS.override.md"
    instructions = override if override.is_file() and override.read_text().strip() else home / "AGENTS.md"
    if instructions.is_symlink():
        if instructions.resolve() != guidance.resolve():
            raise ValueError(f"Enlace de instrucciones existente: añade una referencia a {guidance} en {instructions}")
        return
    if not instructions.exists():
        instructions.symlink_to(guidance)
        return
    original = instructions.read_text(encoding="utf-8")
    reference = f"Lee y aplica las reglas personales vigentes en `{guidance}` al comenzar cada tarea."
    if reference in original:
        return
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=home, delete=False) as file:
        pending = Path(file.name)
        try:
            file.write(f"{original}\n\n{reference}\n" if original else reference + "\n")
            file.close()
            pending.replace(instructions)
        finally:
            pending.unlink(missing_ok=True)


def setup():
    folder = location()
    if folder.is_symlink():
        raise ValueError(f"Carpeta de memoria inválida: {folder}")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)
    guidance = folder / "AGENTS.md"
    if not guidance.exists() and not guidance.is_symlink():
        with guidance.open("x", encoding="utf-8") as file:
            file.write("# Preferencias personales\n\n# Reglas de trabajo\n")
    if guidance.is_symlink() or not guidance.is_file():
        raise ValueError(f"Archivo de memoria inválido: {guidance}")
    guidance.chmod(0o600)

    profiles = core.DATA / "puro-accounts" / "profiles"
    homes = []
    if profiles.is_dir():
        for profile in profiles.iterdir():
            home = profile / "codex"
            if re.fullmatch(r"[0-9a-f]{32}", profile.name) and not profile.is_symlink():
                if home.is_dir() and not home.is_symlink():
                    homes.append(home)
    for home in sorted(homes):
        link(home, guidance)
    print(f"Memoria disponible en {guidance} · Perfiles de Puro Accounts vinculados: {len(homes)}")
