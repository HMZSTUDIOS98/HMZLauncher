"""Account models and local persistence for HMZLauncher (with Windows DPAPI token encryption)."""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import json
import os
import tempfile
import threading
import time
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
_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.RLock] = {}


def _get_path_lock(path: Path) -> threading.RLock:
    """Return a per-resolved-path reentrant lock to serialize same-file I/O across threads."""
    key = os.path.normcase(str(path.resolve()))
    with _LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PATH_LOCKS[key] = lock
        return lock


def _replace_with_retry(src: Path, dst: Path, attempts: int = 8, delay_s: float = 0.015) -> None:
    """Atomically replace dst with src, retrying brief Windows PermissionError locks."""
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == attempts - 1:
                raise
            time.sleep(delay_s)


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _protect_secret(plaintext: str) -> str:
    """Encrypt a token string using Windows DPAPI (current user scope). Fail-closed on error."""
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
            raise RuntimeError("DPAPI şifreleme başarısız oldu; hesap anahtarı düz metin olarak kaydedilmedi.")
        try:
            encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return _DPAPI_PREFIX + base64.b64encode(encrypted).decode("ascii")
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError("DPAPI şifreleme başarısız oldu; hesap anahtarı düz metin olarak kaydedilmedi.") from exc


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


def _parse_accounts_file(path: Path) -> tuple[list[Account], bool]:
    """Read and parse accounts JSON file, returning (accounts, needs_migration)."""
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, list):
        raise ValueError("accounts.json must contain a JSON array")
    valid_fields = {f.name for f in Account.__dataclass_fields__.values()}
    loaded: list[Account] = []
    needs_migration = False
    for item in raw:
        if not isinstance(item, dict):
            continue
        filtered = {k: v for k, v in item.items() if k in valid_fields}
        for secret_key in ("access_token", "refresh_token"):
            raw_val = filtered.get(secret_key)
            val = "" if raw_val is None else str(raw_val)
            if val and val != "0" and not val.startswith(_DPAPI_PREFIX) and os.name == "nt":
                needs_migration = True
            filtered[secret_key] = _unprotect_secret(val)
        loaded.append(Account(**filtered))
    return loaded, needs_migration


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """Atomically write bytes to path using a thread-unique sibling temp file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f"{path.name}.{os.getpid()}.{threading.get_ident()}.",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_path = Path(tf.name)
            tf.write(data)
            tf.flush()
            os.fsync(tf.fileno())
        _replace_with_retry(tmp_path, path)
    except Exception:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


class AccountManager:
    """Loads, saves, and manages multiple launcher accounts with encrypted token storage."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (get_default_app_dir() / "accounts.json")
        self.accounts: list[Account] = []
        self.load()

    def load(self) -> None:
        with _get_path_lock(self.path):
            bak_path = self.path.with_suffix(self.path.suffix + ".bak")
            corrupt_path = self.path.with_suffix(self.path.suffix + ".corrupt")

            if self.path.exists():
                needs_migration = False
                primary_ok = False
                try:
                    loaded, needs_migration = _parse_accounts_file(self.path)
                    self.accounts = loaded
                    primary_ok = True
                except Exception:
                    primary_ok = False

                if primary_ok:
                    if needs_migration:
                        self.save()
                    return

                if bak_path.exists():
                    try:
                        loaded, _ = _parse_accounts_file(bak_path)
                        self.accounts = loaded
                        try:
                            _replace_with_retry(self.path, corrupt_path)
                        except Exception:
                            pass
                        self.save()
                        return
                    except Exception:
                        pass

                try:
                    _replace_with_retry(self.path, corrupt_path)
                except Exception:
                    pass
                self.accounts = []
                return

            if bak_path.exists():
                try:
                    loaded, _ = _parse_accounts_file(bak_path)
                    self.accounts = loaded
                    self.save()
                    return
                except Exception:
                    pass

            self.accounts = []

    def save(self) -> None:
        with _get_path_lock(self.path):
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload: list[dict[str, Any]] = []
            for acc in self.accounts:
                row = asdict(acc)
                row["access_token"] = _protect_secret(str(row.get("access_token", "")))
                row["refresh_token"] = _protect_secret(str(row.get("refresh_token", "")))
                payload.append(row)

            serialized = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
            bak_path = self.path.with_suffix(self.path.suffix + ".bak")
            if self.path.exists() and self.path.stat().st_size > 0:
                try:
                    _parse_accounts_file(self.path)
                    _atomic_write_bytes(bak_path, self.path.read_bytes())
                except Exception:
                    pass

            _atomic_write_bytes(self.path, serialized)

    def add_or_update(self, account: Account) -> Account:
        with _get_path_lock(self.path):
            if self.path.exists() or self.path.with_suffix(self.path.suffix + ".bak").exists():
                self.load()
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
        with _get_path_lock(self.path):
            if self.path.exists() or self.path.with_suffix(self.path.suffix + ".bak").exists():
                self.load()
            self.accounts = [a for a in self.accounts if a.id != account_id]
            self.save()

    def get(self, account_id: str) -> Account | None:
        for acc in self.accounts:
            if acc.id == account_id:
                return acc
        return None
