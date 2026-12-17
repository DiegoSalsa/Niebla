# SPDX-License-Identifier: MIT
"""An explicit-capture notebook. Klipper remains the clipboard transport."""
import base64
from hashlib import sha256
from pathlib import Path
import re
import time

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QObject, Signal, Slot
from PySide6.QtGui import QGuiApplication, QImage

import niebla_core as core

CREDENTIAL = re.compile(
    r"(?i)-----BEGIN [^-\r\n]*(?:PRIVATE KEY|PGP PRIVATE KEY)-----|"
    r"\b(?:password|passwd|contrase(?:ñ|n)a|client[_ -]?secret|api[_ -]?key|access[_ -]?token|refresh[_ -]?token|authorization)\b\s*[:=]\s*\S|"
    r"\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}|"
    r"\b(?:gh[pousr]_[a-z\d_]{10,}|github_pat_[a-z\d_]{10,}|AKIA[A-Z0-9]{16}|sk-[a-z\d_-]{14,}|xox[baprs]-[a-z\d-]{12,})\b|"
    r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b|"
    r"\b[a-z][a-z\d+.-]*://[^\s/:]+:[^\s/@]+@|[?&](?:key|token|secret|password|code)=[^&#\s]{5,}"
)
PASSWORD_SHAPE = re.compile(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^a-zA-Z\d])[^\s]{8,128}$")
TOKEN_SHAPE = re.compile(r"^\S{24,}$")
CODE = re.compile(r"(?m)^\s*(?:def |class |let |const |async |function |export |import |return |SELECT |\{)|\n\s*\S[^\n]+[;}](?:\n|$)")


def deny_text(value):
    clean = value.strip()
    return (not clean or bool(CREDENTIAL.search(value)) or bool(PASSWORD_SHAPE.fullmatch(clean))
            or bool(TOKEN_SHAPE.fullmatch(clean)) or bool(re.fullmatch(r"\d{4,8}", clean)))


class Clipboard(QObject):
    changed = Signal()
    notice = Signal(str)

    def __init__(self):
        super().__init__()
        self.settings = core.NIEBLA / "clipboard.json"
        self.session = core.XDG_RUNTIME / "niebla/clipboard.json"
        self.durable = core.STATE / "clipboard.json"
        self.options = core.read_json(self.settings, {"enabled": True, "persist": False})
        self.items = core.read_json(self.filename, []) if self.options["enabled"] else []

    @property
    def filename(self):
        return self.durable if self.options["persist"] else self.session

    def commit(self):
        if self.options["enabled"]:
            core.write_json(self.filename, self.items)
        self.changed.emit()

    @Slot(result="QVariantMap")
    def config(self):
        return self.options

    @Slot(str, bool)
    def option(self, key, value):
        if key not in self.options:
            return
        old_path = self.filename
        self.options[key] = value
        core.write_json(self.settings, self.options)
        if not self.options["enabled"]:
            self.items = []
            for path in (self.session, self.durable):
                path.unlink(missing_ok=True)
        elif old_path != self.filename:
            self.commit()
            old_path.unlink(missing_ok=True)
        self.changed.emit()

    @Slot(str, bool, result="QVariantList")
    def search(self, query, only_starred):
        keyword = query.casefold().strip()
        return [
            {"id": item["id"], "kind": item["kind"], "snippet": item.get("text", "")[:1600],
             "image": "data:image/png;base64," + item["thumbnail"] if item["kind"] == "image" else "",
             "star": item.get("star", False), "label": item.get("label", "")}
            for item in self.items if (not only_starred or item.get("star", False))
            and keyword in (item.get("text", "") + " " + item.get("label", "")).casefold()
        ]

    @Slot()
    def capture(self):
        if not self.options["enabled"]:
            return
        mime = QGuiApplication.clipboard().mimeData()
        if not mime:
            return
        markers = ("passwordmanagerhint", "sensitive", "secret", "concealed", "transient")
        if any(any(marker in name.casefold() for marker in markers) for name in mime.formats()):
            self.notice.emit("El origen marcó el contenido como sensible.")
            return
        item = {}
        if mime.hasImage():
            image = QImage(mime.imageData())
            if image.isNull() or image.width() * image.height() > 16000000:
                self.notice.emit("La imagen supera el límite de 16 megapíxeles.")
                return
            raw = self.png(image)
            if len(raw) > 3200000:
                self.notice.emit("La imagen supera el límite de 3,2 MB.")
                return
            thumbnail = self.png(image.scaledToWidth(min(image.width(), 280)))
            item = {"kind": "image", "image": base64.b64encode(raw).decode(),
                    "thumbnail": base64.b64encode(thumbnail).decode(), "label": f"Imagen · {image.width()} × {image.height()}"}
        elif mime.hasText():
            value = mime.text()
            if len(value) > 64000 or deny_text(value):
                self.notice.emit("Contenido excluido por el filtro de privacidad o el límite de tamaño.")
                return
            raw = value.encode()
            is_code = bool(CODE.search(value))
            item = {"kind": "code" if is_code else "text", "text": value, "label": "Código" if is_code else "Texto"}
        if not item:
            self.notice.emit("Copia un texto o una imagen primero.")
            return
        identity = sha256(raw).hexdigest()[:24]
        prior = next((other for other in self.items if other["id"] == identity), {})
        item.update(id=identity, star=prior.get("star", False), date=int(time.time()))
        self.items = [item] + [other for other in self.items if other["id"] != identity]
        while len(self.items) > 60 or sum(len(other.get("image", "")) for other in self.items) > 12000000:
            discard = next((i for i in range(len(self.items) - 1, 0, -1) if not self.items[i].get("star")), None)
            if discard is None:
                self.items.pop(0)
                self.notice.emit("El espacio está ocupado por elementos favoritos.")
                self.commit()
                return
            self.items.pop(discard)
        self.commit()
        self.notice.emit("Guardado")

    @staticmethod
    def png(image):
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        return bytes(buffer.data())

    @Slot(str)
    def copy(self, identity):
        item = next((entry for entry in self.items if entry["id"] == identity), None)
        if item:
            clipboard = QGuiApplication.clipboard()
            if item["kind"] == "image":
                clipboard.setImage(QImage.fromData(base64.b64decode(item["image"]), "PNG"))
            else:
                clipboard.setText(item["text"])
            self.notice.emit("Copiado")

    @Slot(str)
    def star(self, identity):
        for item in self.items:
            if item["id"] == identity:
                item["star"] = not item.get("star", False)
                self.commit()
                return

    @Slot(str)
    def remove(self, identity):
        self.items = [item for item in self.items if item["id"] != identity]
        self.commit()

    @Slot()
    def clear(self):
        self.items = []
        self.commit()
