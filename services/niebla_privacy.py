# SPDX-License-Identifier: MIT
"""Privacy checks shared by the local and linked clipboards."""
import re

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


def deny_text(value):
    clean = value.strip()
    return (not clean or bool(CREDENTIAL.search(value)) or bool(PASSWORD_SHAPE.fullmatch(clean))
            or bool(TOKEN_SHAPE.fullmatch(clean)) or bool(re.fullmatch(r"\d{4,8}", clean)))


def sensitive_formats(formats):
    markers = ("passwordmanagerhint", "sensitive", "secret", "concealed", "transient")
    return any(any(marker in name.casefold() for marker in markers) for name in formats)
