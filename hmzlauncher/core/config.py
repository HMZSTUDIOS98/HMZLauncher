"""Configuration management for HMZLauncher (stores Minecraft & data inside the launcher install folder)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import minecraft_launcher_lib as mll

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


def get_launcher_root_dir() -> Path:
    """Return the directory where HMZLauncher is installed (exe dir when frozen, project root otherwise)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def _is_writable_dir(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".hmz_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def get_default_app_dir() -> Path:
    """Return HMZLauncher data directory (<install_dir>/data, with %APPDATA% fallback if read-only)."""
    local_data = get_launcher_root_dir() / "data"
    if _is_writable_dir(local_data):
        return local_data

    appdata = os.environ.get("APPDATA")
    base = (Path(appdata) / ".hmzlauncher") if appdata else (Path.home() / ".hmzlauncher")
    base.mkdir(parents=True, exist_ok=True)
    return base


def ensure_launcher_profiles(game_dir: str | Path) -> Path:
    """Ensure launcher_profiles.json exists in game_dir (required by OptiFine/Forge installers)."""
    mc_dir = Path(game_dir)
    mc_dir.mkdir(parents=True, exist_ok=True)
    profiles_path = mc_dir / "launcher_profiles.json"
    if not profiles_path.exists():
        profiles_path.write_text(
            json.dumps({"profiles": {}, "version": 3}, indent=2),
            encoding="utf-8",
        )
    return profiles_path


def get_default_curseforge_api_key() -> str:
    """Return CurseForge API key from HMZ_CURSEFORGE_API_KEY environment variable."""
    return os.environ.get("HMZ_CURSEFORGE_API_KEY", "").strip()


def get_default_game_dir() -> Path:
    """Return the default Minecraft game directory inside the launcher install folder (<install_dir>/minecraft)."""
    local_mc = get_launcher_root_dir() / "minecraft"
    if _is_writable_dir(local_mc):
        ensure_launcher_profiles(local_mc)
        return local_mc

    mc_dir = get_default_app_dir() / "minecraft"
    mc_dir.mkdir(parents=True, exist_ok=True)
    ensure_launcher_profiles(mc_dir)
    return mc_dir


@dataclass
class LauncherConfig:
    """Persistent user settings for HMZLauncher."""

    game_directory: str = field(default_factory=lambda: str(get_default_game_dir()))
    java_path: str = ""  # Empty means auto-detect
    ram_mb: int = 4096
    resolution_width: int = 1280
    resolution_height: int = 720
    fullscreen: bool = False
    jvm_arguments: str = ""
    show_releases: bool = True
    show_snapshots: bool = True
    show_old_beta: bool = True
    show_old_alpha: bool = True
    show_optifine: bool = True
    config_version: int = 3
    selected_version: str = ""
    selected_account_id: str = ""
    close_on_launch: bool = False
    ms_client_id: str = ""
    curseforge_api_key: str = ""
    background_mode: str = "legacy"  # "legacy" | "obsidian" | custom file path
    show_notices: bool = True
    auto_check_updates: bool = True

    def get_effective_curseforge_api_key(self) -> str:
        """Return user-configured CurseForge API key, or HMZ_CURSEFORGE_API_KEY from environment."""
        return self.curseforge_api_key.strip() or get_default_curseforge_api_key()

    @classmethod
    def load(cls, config_path: Path | None = None) -> "LauncherConfig":
        from hmzlauncher.core.accounts import _DPAPI_PREFIX, _unprotect_secret

        path = config_path or (get_default_app_dir() / "config.json")
        with _get_path_lock(path):
            if not path.exists():
                cfg = cls()
                cfg.save(path)
                return cfg

            needs_migration = False
            ver = 3
            try:
                data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8-sig"))
                if not isinstance(data, dict):
                    raise ValueError("config.json must contain a JSON object")
                valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
                filtered = {k: v for k, v in data.items() if k in valid_fields}
                raw_key = data.get("curseforge_api_key")
                raw_key_str = str(raw_key) if raw_key is not None else ""
                if raw_key_str and not raw_key_str.startswith(_DPAPI_PREFIX) and os.name == "nt":
                    needs_migration = True
                filtered["curseforge_api_key"] = _unprotect_secret(raw_key_str)
                cfg = cls(**filtered)
                ver = int(data.get("config_version", 1))
                if ver < 2:
                    cfg.show_releases = True
                    cfg.show_snapshots = True
                    cfg.show_old_beta = True
                    cfg.show_old_alpha = True
                    cfg.show_optifine = True
                if ver < 3:
                    cfg.game_directory = str(get_default_game_dir())
                    cfg.config_version = 3
            except Exception:
                return cls()

            if ver < 3 or needs_migration:
                cfg.save(path)
            ensure_launcher_profiles(cfg.game_directory)
            return cfg

    def save(self, config_path: Path | None = None) -> None:
        from hmzlauncher.core.accounts import _protect_secret

        path = config_path or (get_default_app_dir() / "config.json")
        with _get_path_lock(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = asdict(self)
            key_val = str(self.curseforge_api_key or "").strip()
            env_key = get_default_curseforge_api_key()
            if env_key and key_val == env_key:
                key_val = ""
            payload["curseforge_api_key"] = _protect_secret(key_val) if key_val else ""

            serialized = json.dumps(payload, indent=2, ensure_ascii=False)
            tmp_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=path.parent,
                    prefix=f"{path.name}.{os.getpid()}.{threading.get_ident()}.",
                    suffix=".tmp",
                    delete=False,
                ) as tf:
                    tmp_path = Path(tf.name)
                    tf.write(serialized)
                    tf.flush()
                    os.fsync(tf.fileno())
                _replace_with_retry(tmp_path, path)
            except Exception:
                if tmp_path is not None:
                    tmp_path.unlink(missing_ok=True)
                raise


def detect_java_installations() -> list[dict[str, str]]:
    """Detect available Java installations on the system."""
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    try:
        infos = mll.java_utils.find_system_java_versions_information()
        for info in infos:
            exe = str(info.get("exec", "") or info.get("path", ""))
            if exe and exe.lower() not in seen:
                seen.add(exe.lower())
                ver = info.get("version", "Bilinmiyor")
                name = info.get("name", "Java")
                results.append({"path": exe, "version": str(ver), "label": f"{name} ({ver}) — {exe}"})
    except Exception:
        pass

    default_java = mll.utils.get_java_executable()
    if default_java and default_java.lower() not in seen:
        results.insert(0, {"path": default_java, "version": "Sistem Varsayılanı", "label": f"Sistem Varsayılanı — {default_java}"})

    return results
