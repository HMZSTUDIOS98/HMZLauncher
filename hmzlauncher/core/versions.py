"""Minecraft version listing and mod loader utilities (Vanilla, Snapshot, Beta, Alpha, Fabric, Forge, NeoForge, Quilt, OptiFine)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import minecraft_launcher_lib as mll
import requests

from hmzlauncher.core.config import ensure_launcher_profiles, get_default_app_dir


OPTIFINE_LIST_URL = "https://bmclapi2.bangbang93.com/optifine/versionList"
OPTIFINE_DOWNLOAD_URL = "https://bmclapi2.bangbang93.com/optifine/{mcversion}/{otype}/{patch}"

MOD_LOADER_DISPLAY = {
    "optifine": "OptiFine",
    "fabric": "Fabric",
    "forge": "Forge",
    "neoforge": "NeoForge",
    "quilt": "Quilt",
}

_optifine_cache: list[dict[str, Any]] | None = None


@dataclass
class VersionEntry:
    """Unified representation of a Minecraft version."""

    id: str
    version_type: str  # release, snapshot, old_beta, old_alpha, modded
    release_time: str = ""
    installed: bool = False
    mod_loader: str = ""  # "", "optifine", "fabric", "forge", "neoforge", "quilt"

    @property
    def badge(self) -> str:
        if self.mod_loader:
            return MOD_LOADER_DISPLAY.get(self.mod_loader, self.mod_loader.upper())
        mapping = {
            "release": "Vanilla",
            "snapshot": "Snapshot",
            "old_beta": "Beta",
            "old_alpha": "Alpha",
            "modded": "Modlu",
        }
        return mapping.get(self.version_type, self.version_type)


def _detect_mod_loader_from_id(version_id: str) -> str:
    lower = version_id.lower()
    if "optifine" in lower:
        return "optifine"
    if "fabric" in lower:
        return "fabric"
    if "neoforge" in lower:
        return "neoforge"
    if "forge" in lower:
        return "forge"
    if "quilt" in lower:
        return "quilt"
    return ""


def get_installed_version_entries(game_dir: str) -> list[VersionEntry]:
    """Return locally installed versions (vanilla + modded + optifine)."""
    entries: list[VersionEntry] = []
    try:
        installed = mll.utils.get_installed_versions(game_dir)
    except Exception:
        return entries

    for item in installed:
        vid = item.get("id", "")
        vtype = item.get("type", "release")
        loader = _detect_mod_loader_from_id(vid)
        if loader:
            vtype = "modded"
        entries.append(
            VersionEntry(
                id=vid,
                version_type=vtype,
                release_time=str(item.get("releaseTime", "")),
                installed=True,
                mod_loader=loader,
            )
        )
    return entries


def get_all_versions(game_dir: str) -> list[VersionEntry]:
    """Fetch Mojang manifest versions merged with locally installed (including modded & OptiFine) versions."""
    installed_entries = get_installed_version_entries(game_dir)
    installed_map = {e.id: e for e in installed_entries}

    combined: list[VersionEntry] = []
    seen: set[str] = set()

    # Put installed modded / OptiFine versions at the top
    for entry in installed_entries:
        if entry.mod_loader or entry.version_type == "modded":
            combined.append(entry)
            seen.add(entry.id)

    # Fetch all Mojang versions (release, snapshot, old_beta, old_alpha)
    try:
        manifest = mll.utils.get_version_list()
        for item in manifest:
            vid = item.get("id", "")
            if not vid or vid in seen:
                continue
            vtype = item.get("type", "release")
            rtime = item.get("releaseTime")
            rtime_str = rtime.strftime("%Y-%m-%d") if hasattr(rtime, "strftime") else str(rtime or "")[:10]
            combined.append(
                VersionEntry(
                    id=vid,
                    version_type=vtype,
                    release_time=rtime_str,
                    installed=(vid in installed_map),
                )
            )
            seen.add(vid)
    except Exception:
        for entry in installed_entries:
            if entry.id not in seen:
                combined.append(entry)
                seen.add(entry.id)

    # Also include available OptiFine versions directly in the version list
    try:
        of_mc_versions = get_mod_loader_mc_versions("optifine", stable_only=True)
        installed_of_mc = {
            e.id.split("-")[0] for e in installed_entries if e.mod_loader == "optifine"
        }
        for mcv in of_mc_versions:
            if mcv in installed_of_mc:
                continue
            virtual_id = f"OptiFine {mcv}"
            if virtual_id not in seen:
                combined.append(
                    VersionEntry(
                        id=virtual_id,
                        version_type="optifine",
                        release_time="",
                        installed=False,
                        mod_loader="optifine",
                    )
                )
                seen.add(virtual_id)
    except Exception:
        pass

    return combined


def get_supported_mod_loaders() -> list[tuple[str, str]]:
    """Return list of (loader_id, display_name) including OptiFine."""
    loaders = ["optifine"] + [lid for lid in mll.mod_loader.list_mod_loader() if lid != "optifine"]
    return [(lid, MOD_LOADER_DISPLAY.get(lid, lid.title())) for lid in loaders]


def _fetch_optifine_catalog(force_refresh: bool = False) -> list[dict[str, Any]]:
    global _optifine_cache
    if _optifine_cache is not None and not force_refresh:
        return _optifine_cache
    resp = requests.get(OPTIFINE_LIST_URL, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, list):
        _optifine_cache = data
        return data
    return []


def _mc_version_sort_key(ver: str) -> tuple[int, ...]:
    parts: list[int] = []
    for token in ver.replace("-", ".").split("."):
        try:
            parts.append(int(token))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def get_mod_loader_mc_versions(loader_id: str, stable_only: bool = True) -> list[str]:
    """Return Minecraft versions supported by the chosen mod loader or OptiFine."""
    if loader_id == "optifine":
        catalog = _fetch_optifine_catalog()
        seen: set[str] = set()
        versions: list[str] = []
        for item in catalog:
            mcv = str(item.get("mcversion", "")).strip()
            if not mcv or mcv in seen:
                continue
            if stable_only and any(ch.isalpha() for ch in mcv):
                continue
            seen.add(mcv)
            versions.append(mcv)
        versions.sort(key=_mc_version_sort_key, reverse=True)
        return versions

    loader = mll.mod_loader.get_mod_loader(loader_id)
    return list(loader.get_minecraft_versions(stable_only))


def get_mod_loader_versions(loader_id: str, mc_version: str, stable_only: bool = False) -> list[str]:
    """Return available loader versions for a specific Minecraft version."""
    if loader_id == "optifine":
        catalog = _fetch_optifine_catalog()
        matches = [item for item in catalog if str(item.get("mcversion", "")) == mc_version]
        return [f"{m.get('type', '')}_{m.get('patch', '')}" for m in reversed(matches)]

    loader = mll.mod_loader.get_mod_loader(loader_id)
    return list(loader.get_loader_versions(mc_version, stable_only))


def install_vanilla_version(
    version_id: str,
    game_dir: str,
    set_status: Callable[[str], None] | None = None,
    set_progress: Callable[[int], None] | None = None,
    set_max: Callable[[int], None] | None = None,
) -> str:
    """Install a vanilla Minecraft version (release, snapshot, old_beta, old_alpha)."""
    callback: mll.types.CallbackDict = {}
    if set_status:
        callback["setStatus"] = set_status
    if set_progress:
        callback["setProgress"] = set_progress
    if set_max:
        callback["setMax"] = set_max

    mll.install.install_minecraft_version(version_id, game_dir, callback=callback)
    return version_id


def _sync_optifine_from_default_minecraft(game_dir: str, mc_version: str) -> str | None:
    """If the user installed OptiFine into %APPDATA%/.minecraft, copy its version & library into game_dir."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    default_mc = Path(appdata) / ".minecraft"
    target_mc = Path(game_dir)
    if default_mc.resolve() == target_mc.resolve() or not default_mc.exists():
        return None

    default_versions = default_mc / "versions"
    if not default_versions.exists():
        return None

    candidates = [
        d for d in default_versions.iterdir()
        if d.is_dir() and "optifine" in d.name.lower() and d.name.startswith(mc_version)
    ]
    if not candidates:
        return None

    candidates.sort(key=lambda d: d.stat().st_mtime, reverse=True)
    chosen = candidates[0]

    dst_ver = target_mc / "versions" / chosen.name
    dst_ver.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(chosen, dst_ver, dirs_exist_ok=True)

    src_lib = default_mc / "libraries" / "optifine"
    if src_lib.exists():
        dst_lib = target_mc / "libraries" / "optifine"
        dst_lib.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src_lib, dst_lib, dirs_exist_ok=True)

    return chosen.name


def install_optifine_version(
    mc_version: str,
    game_dir: str,
    java_path: str | None = None,
    set_status: Callable[[str], None] | None = None,
    set_progress: Callable[[int], None] | None = None,
    set_max: Callable[[int], None] | None = None,
) -> str:
    """Install base Vanilla MC, download OptiFine installer, and install it into game_dir."""
    ensure_launcher_profiles(game_dir)
    if set_status:
        set_status(f"OptiFine için temel sürüm hazırlanıyor ({mc_version})...")

    installed_ids = {v["id"] for v in mll.utils.get_installed_versions(game_dir)}
    if mc_version not in installed_ids:
        install_vanilla_version(
            mc_version,
            game_dir,
            set_status=set_status,
            set_progress=set_progress,
            set_max=set_max,
        )

    catalog = _fetch_optifine_catalog()
    matches = [item for item in catalog if str(item.get("mcversion", "")) == mc_version]
    if not matches:
        raise RuntimeError(f"Minecraft {mc_version} için OptiFine sürümü bulunamadı.")

    # Prefer latest non-preview build if available
    stable_matches = [m for m in matches if "pre" not in str(m.get("patch", "")).lower()]
    chosen = stable_matches[-1] if stable_matches else matches[-1]
    otype = str(chosen["type"])
    patch = str(chosen["patch"])
    raw_filename = str(chosen.get("filename") or f"OptiFine_{mc_version}_{otype}_{patch}.jar")
    filename = Path(raw_filename).name
    if not filename or filename in (".", ".."):
        filename = f"OptiFine_{mc_version}_{otype}_{patch}.jar"

    cache_dir = get_default_app_dir() / "cache" / "optifine"
    cache_dir.mkdir(parents=True, exist_ok=True)
    jar_path = cache_dir / filename

    if not jar_path.exists() or jar_path.stat().st_size < 100_000:
        if set_status:
            set_status(f"OptiFine indiriliyor: {filename}")
        url = OPTIFINE_DOWNLOAD_URL.format(mcversion=mc_version, otype=otype, patch=patch)
        with requests.get(url, stream=True, timeout=60) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length", 0))
            if set_max and total > 0:
                set_max(total)
            downloaded = 0
            tmp = jar_path.with_suffix(".tmp")
            with tmp.open("wb") as fh:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if set_progress and total > 0:
                            set_progress(downloaded)
            tmp.replace(jar_path)

    java_exe = java_path or mll.utils.get_java_executable() or "java"
    before_ids = {v["id"] for v in mll.utils.get_installed_versions(game_dir)}

    if set_status:
        set_status(f"OptiFine kurulum penceresi açıldı — Klasör: {game_dir}")

    subprocess.run([java_exe, "-jar", str(jar_path)], check=False)

    after_ids = {v["id"] for v in mll.utils.get_installed_versions(game_dir)}
    new_optifine = [vid for vid in (after_ids - before_ids) if "optifine" in vid.lower()]
    if new_optifine:
        return new_optifine[0]

    # Check if user installed to default .minecraft and sync automatically
    synced = _sync_optifine_from_default_minecraft(game_dir, mc_version)
    if synced:
        return synced

    # Check if already existed in game_dir
    existing = [vid for vid in after_ids if "optifine" in vid.lower() and vid.startswith(mc_version)]
    if existing:
        return existing[0]

    raise RuntimeError(
        f"OptiFine kurulumu algılanamadı. Kurulum penceresinde klasör olarak '{game_dir}' seçip Install'a tıklayın."
    )


def install_modded_version(
    loader_id: str,
    mc_version: str,
    game_dir: str,
    loader_version: str | None = None,
    java_path: str | None = None,
    set_status: Callable[[str], None] | None = None,
    set_progress: Callable[[int], None] | None = None,
    set_max: Callable[[int], None] | None = None,
) -> str:
    """Install a modded Minecraft version (OptiFine, Fabric, Forge, NeoForge, Quilt) and return its installed version ID."""
    ensure_launcher_profiles(game_dir)
    if loader_id == "optifine":
        return install_optifine_version(
            mc_version,
            game_dir,
            java_path=java_path,
            set_status=set_status,
            set_progress=set_progress,
            set_max=set_max,
        )

    callback: mll.types.CallbackDict = {}
    if set_status:
        callback["setStatus"] = set_status
    if set_progress:
        callback["setProgress"] = set_progress
    if set_max:
        callback["setMax"] = set_max

    loader = mll.mod_loader.get_mod_loader(loader_id)
    installed_id = loader.install(
        mc_version,
        game_dir,
        loader_version=loader_version or None,
        callback=callback,
        java=java_path or None,
    )
    return installed_id


def get_installed_version_meta(game_dir: str, version_id: str) -> dict[str, str]:
    """Return loader_id and base Minecraft version (inheritsFrom) for an installed version."""
    loader_id = _detect_mod_loader_from_id(version_id)
    base_mc = ""
    json_path = Path(game_dir) / "versions" / version_id / f"{version_id}.json"
    if json_path.exists():
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
            base_mc = str(data.get("inheritsFrom", "")).strip()
        except Exception:
            pass
    if not base_mc:
        matches = re.findall(r"(\d+\.\d+(?:\.\d+)?)", version_id)
        if matches:
            mc_like = [m for m in matches if not m.startswith("0.")]
            base_mc = mc_like[-1] if mc_like else matches[-1]
    return {"id": version_id, "loader_id": loader_id, "mc_version": base_mc}


def remove_installed_version(game_dir: str, version_id: str) -> bool:
    """Safely remove an installed version folder strictly inside <game_dir>/versions/."""
    clean_id = version_id.strip()
    if not clean_id or "/" in clean_id or "\\" in clean_id or ".." in clean_id:
        raise ValueError(f"Geçersiz sürüm kimliği: {version_id}")

    versions_root = (Path(game_dir) / "versions").resolve()
    ver_dir = (versions_root / clean_id).resolve()
    if ver_dir.parent != versions_root:
        raise ValueError("Güvenlik ihlali: hedef klasör versions dizini dışında.")

    if ver_dir.exists() and ver_dir.is_dir():
        shutil.rmtree(ver_dir, ignore_errors=False)
        return True
    return False


def update_modded_version(
    old_version_id: str,
    target_mc_version: str,
    game_dir: str,
    java_path: str | None = None,
    set_status: Callable[[str], None] | None = None,
    set_progress: Callable[[int], None] | None = None,
    set_max: Callable[[int], None] | None = None,
) -> tuple[str, bool]:
    """Install the updated modded version first, then remove old_version_id if different."""
    meta = get_installed_version_meta(game_dir, old_version_id)
    loader_id = meta["loader_id"]
    if not loader_id:
        raise RuntimeError(f"'{old_version_id}' modlu bir sürüm olarak algılanamadı.")

    mc_ver = target_mc_version.strip() or meta["mc_version"]
    if not mc_ver:
        raise RuntimeError("Hedef Minecraft sürümü belirlenemedi.")

    if set_status:
        set_status(f"{MOD_LOADER_DISPLAY.get(loader_id, loader_id)} güncelleniyor ({mc_ver})...")

    new_version_id = install_modded_version(
        loader_id=loader_id,
        mc_version=mc_ver,
        game_dir=game_dir,
        java_path=java_path,
        set_status=set_status,
        set_progress=set_progress,
        set_max=set_max,
    )

    removed_old = False
    if new_version_id and new_version_id != old_version_id:
        if set_status:
            set_status(f"Eski sürüm kaldırılıyor: {old_version_id}")
        removed_old = remove_installed_version(game_dir, old_version_id)

    return new_version_id, removed_old
