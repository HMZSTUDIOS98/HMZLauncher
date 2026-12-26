"""Account models and local persistence for HMZLauncher (with Windows DPAPI token encryption)."""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from hmzlauncher.core.config import get_default_app_dir


ACCOUNT_TYPE_LABELS = {
    "elyby": "Ely.by",
    "microsoft": "Microsoft",
    "offline": "Bedava (Şifresiz)",
}

_DPAPI_PREFIX = "dpapi:"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _protect_secret(plaintext: str) -> str:
    """Encrypt a token string using Windows DPAPI (current user scope)."""
    if not plaintext or plaintext == "0" or os.name != "nt":
        return plaintext
    if plaintext.startswith(_DPAPI_PREFIX):
        return plaintext
    try:
        raw = plaintext.encode("utf-8")
        in_blob = _DATA_BLOB(len(raw), ctypes.create_string_buffer(raw, len(raw)))
        out_blob = _DATA_BLOB()
        ok = ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "HMZLauncherToken",
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob),
        )
        if not ok:
            return plaintext
        try:
            encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return _DPAPI_PREFIX + base64.b64encode(encrypted).decode("ascii")
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return plaintext


def _unprotect_secret(value: str) -> str:
    """Decrypt a DPAPI-protected token string (transparently returns plaintext for legacy entries)."""
    if not value or not value.startswith(_DPAPI_PREFIX) or os.name != "nt":
        return value
    try:
        encrypted = base64.b64decode(value[len(_DPAPI_PREFIX) :])
        in_blob = _DATA_BLOB(len(encrypted), ctypes.create_string_buffer(encrypted, len(encrypted)))
        out_blob = _DATA_BLOB()
        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob),
        )
        if not ok:
            return ""
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData).decode("utf-8")
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return ""


@dataclass
class Account:
    """Represents a user Minecraft account."""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    account_type: str = "offline"  # "offline" | "elyby" | "microsoft"
    username: str = "Player"
    uuid: str = ""
    access_token: str = "0"
    refresh_token: str = ""
    client_token: str = ""
    email: str = ""

    @property
    def type_label(self) -> str:
        return ACCOUNT_TYPE_LABELS.get(self.account_type, self.account_type)


class AccountManager:
    """Loads, saves, and manages multiple launcher accounts with encrypted token storage."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (get_default_app_dir() / "accounts.json")
        self.accounts: list[Account] = []
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self.accounts = []
            return
        try:
            raw: list[dict[str, Any]] = json.loads(self.path.read_text(encoding="utf-8"))
            valid_fields = {f.name for f in Account.__dataclass_fields__.values()}
            loaded: list[Account] = []
            needs_migration = False
            for item in raw:
                if not isinstance(item, dict):
                    continue
                filtered = {k: v for k, v in item.items() if k in valid_fields}
                for secret_key in ("access_token", "refresh_token"):
                    val = str(filtered.get(secret_key, ""))
                    if val and val != "0" and not val.startswith(_DPAPI_PREFIX) and os.name == "nt":
                        needs_migration = True
                    filtered[secret_key] = _unprotect_secret(val)
                loaded.append(Account(**filtered))
            self.accounts = loaded
            if needs_migration:
                self.save()
        except Exception:
            self.accounts = []

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload: list[dict[str, Any]] = []
        for acc in self.accounts:
            row = asdict(acc)
            row["access_token"] = _protect_secret(str(row.get("access_token", "")))
            row["refresh_token"] = _protect_secret(str(row.get("refresh_token", "")))
            payload.append(row)
        self.path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def add_or_update(self, account: Account) -> Account:
        for idx, existing in enumerate(self.accounts):
            if (
                existing.account_type == account.account_type
                and existing.username.lower() == account.username.lower()
            ):
                account.id = existing.id
                self.accounts[idx] = account
                self.save()
                return account
        self.accounts.append(account)
        self.save()
        return account

    def remove(self, account_id: str) -> None:
        self.accounts = [a for a in self.accounts if a.id != account_id]
        self.save()

    def get(self, account_id: str) -> Account | None:
        for acc in self.accounts:
            if acc.id == account_id:
                return acc
        return None
