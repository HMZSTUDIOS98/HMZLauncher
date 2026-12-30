"""Minecraft version listing and mod loader utilities (Vanilla, Snapshot, Beta, Alpha, Fabric, Forge, NeoForge, Quilt, OptiFine)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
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

LOADER_SOURCE_URLS = {
    "optifine": OPTIFINE_LIST_URL,
    "fabric": "https://meta.fabricmc.net/v2/versions/loader",
    "quilt": "https://meta.quiltmc.org/v3/versions/loader",
    "forge": "https://maven.minecraftforge.net/net/minecraftforge/forge/maven-metadata.xml",
    "neoforge": "https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge",
}

_MLL_EXCEPTIONS: tuple[type[BaseException], ...] = tuple(
    exc
    for exc in (getattr(mll.exceptions, name) for name in dir(mll.exceptions))
    if isinstance(exc, type) and issubclass(exc, BaseException)
)

_PRERELEASE_SUFFIX_RE = re.compile(
    r"^(.*?)[-_]((?:alpha|beta|rc|pre).*)$",
    re.IGNORECASE,
)

_optifine_cache: list[dict[str, Any]] | None = None


@dataclass
class ModUpdateCheckResult:
    """Result of checking a loader's official/default source for an update."""

    old_version_id: str
    loader_id: str
    current_mc_version: str
    target_mc_version: str
    current_loader_version: str
    latest_loader_version: str
    latest_version_id: str
    update_available: bool
    source: str
    reason: str = ""


@dataclass
class ModUpdateOutcome:
    """Outcome of performing (or skipping when up to date) a modded version update."""

    updated: bool
    version_id: str
    old_version_id: str
    removed_old: bool
    check: ModUpdateCheckResult
    message: str = ""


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


def _tokenize_version_segment(text: str) -> tuple[tuple[int, int, str], ...]:
    tokens: list[tuple[int, int, str]] = []
    for part in re.split(r"[._-]+", text.strip()):
        if not part:
            continue
        for chunk in re.findall(r"\d+|[a-zA-Z]+", part):
            if chunk.isdigit():
                tokens.append((0, int(chunk), ""))
            else:
                tokens.append((1, 0, chunk.lower()))
    return tuple(tokens)


def _loader_version_sort_key(
    ver: str,
) -> tuple[tuple[tuple[int, int, str], ...], int, tuple[tuple[int, int, str], ...]]:
    """Return a pure-Python sort key where final releases (1) outrank prereleases (0)."""
    clean = str(ver).strip()
    match = _PRERELEASE_SUFFIX_RE.match(clean)
    if match:
        base = match.group(1)
        pre = match.group(2)
        is_final = 0
    else:
        base = clean
        pre = ""
        is_final = 1
    return (
        _tokenize_version_segment(base),
        is_final,
        _tokenize_version_segment(pre) if pre else (),
    )


def _compare_loader_versions(a: str, b: str) -> int:
    """Compare two mod loader version strings (-1 if a < b, 0 if equal, 1 if a > b)."""
    ka = _loader_version_sort_key(a)
    kb = _loader_version_sort_key(b)
    if ka > kb:
        return 1
    if ka < kb:
        return -1
    return 0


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


def get_latest_mod_loader_version(
    loader_id: str,
    mc_version: str,
    *,
    stable_only: bool = True,
    force_refresh: bool = True,
) -> tuple[str, str]:
    """Query loader's official/default source and return (latest_loader_version, expected_installed_version_id)."""
    clean_loader = (loader_id or "").strip().lower()
    clean_mc = (mc_version or "").strip()
    if not clean_loader:
        raise RuntimeError("Mod yükleyici kimliği belirtilmedi.")
    if not clean_mc:
        raise RuntimeError("Hedef Minecraft sürümü belirtilmedi.")

    display = MOD_LOADER_DISPLAY.get(clean_loader, clean_loader)

    if clean_loader == "optifine":
        try:
            catalog = _fetch_optifine_catalog(force_refresh=force_refresh)
            matches = [
                item for item in catalog if str(item.get("mcversion", "")).strip() == clean_mc
            ]
            if not matches:
                raise RuntimeError(f"Minecraft {clean_mc} için OptiFine sürümü bulunamadı.")

            if stable_only:
                stable_matches = [
                    m for m in matches if "pre" not in str(m.get("patch", "")).lower()
                ]
                pool = stable_matches if stable_matches else matches
            else:
                pool = matches

            chosen = max(
                pool,
                key=lambda m: _loader_version_sort_key(
                    f"{m.get('type', '')}_{m.get('patch', '')}"
                ),
            )
            otype = str(chosen.get("type", "")).strip()
            patch = str(chosen.get("patch", "")).strip()
            if not otype or not patch:
                raise RuntimeError(f"Minecraft {clean_mc} için geçersiz OptiFine sürüm verisi.")
            latest_loader_ver = f"{otype}_{patch}"
            expected_id = f"{clean_mc}-OptiFine_{otype}_{patch}"
            return latest_loader_ver, expected_id
        except RuntimeError:
            raise
        except (
            requests.RequestException,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OSError,
        ) as exc:
            raise RuntimeError(
                f"OptiFine sürüm listesi alınamadı ({clean_mc}): {exc}"
            ) from exc

    if force_refresh:
        cache = getattr(getattr(mll, "_helper", None), "_requests_response_cache", None)
        if cache is not None and callable(getattr(cache, "clear", None)):
            cache.clear()

    try:
        try:
            loader = mll.mod_loader.get_mod_loader(clean_loader)
        except Exception as exc:
            raise RuntimeError(f"Desteklenmeyen mod yükleyici: '{loader_id}' ({exc})") from exc

        is_supported_fn = getattr(loader, "is_minecraft_version_supported", None)
        if callable(is_supported_fn) and not is_supported_fn(clean_mc):
            raise RuntimeError(f"{display}, Minecraft {clean_mc} sürümünü desteklemiyor.")

        versions = list(loader.get_loader_versions(clean_mc, stable_only))
        if not versions and stable_only:
            versions = list(loader.get_loader_versions(clean_mc, False))

        if not versions:
            raise RuntimeError(f"Minecraft {clean_mc} için {display} sürümü bulunamadı.")

        latest_loader_ver = str(
            max(versions, key=lambda v: _loader_version_sort_key(str(v)))
        ).strip()
        if not latest_loader_ver:
            raise RuntimeError(f"Minecraft {clean_mc} için geçersiz {display} sürümü döndü.")

        expected_id = str(loader.get_installed_version(clean_mc, latest_loader_ver)).strip()
        return latest_loader_ver, expected_id
    except RuntimeError:
        raise
    except (
        requests.RequestException,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        *_MLL_EXCEPTIONS,
    ) as exc:
        raise RuntimeError(
            f"{display} sürüm bilgisi alınamadı ({clean_mc}): {exc}"
        ) from exc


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


def _version_dir_mtime(ver_dir: Path) -> float:
    mtime = ver_dir.stat().st_mtime
    ver_json = ver_dir / f"{ver_dir.name}.json"
    if ver_json.exists():
        try:
            mtime = max(mtime, ver_json.stat().st_mtime)
        except OSError:
            pass
    return mtime


def _sync_optifine_from_default_minecraft(
    game_dir: str,
    mc_version: str,
    expected_id: str | None = None,
    min_mtime: float | None = None,
) -> str | None:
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
    if expected_id:
        candidates = [d for d in candidates if d.name == expected_id]
    if min_mtime is not None:
        candidates = [d for d in candidates if _version_dir_mtime(d) >= min_mtime]
    if not candidates:
        return None

    candidates.sort(key=_version_dir_mtime, reverse=True)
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
    loader_version: str | None = None,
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

    if loader_version:
        target_lv = loader_version.strip()
        exact = [
            m
            for m in matches
            if f"{m.get('type', '')}_{m.get('patch', '')}" == target_lv
        ]
        if not exact:
            raise RuntimeError(
                f"Minecraft {mc_version} için OptiFine '{loader_version}' sürümü bulunamadı."
            )
        chosen = exact[0]
    else:
        # Prefer latest non-preview build if available
        stable_matches = [m for m in matches if "pre" not in str(m.get("patch", "")).lower()]
        pool = stable_matches if stable_matches else matches
        chosen = max(
            pool,
            key=lambda m: _loader_version_sort_key(
                f"{m.get('type', '')}_{m.get('patch', '')}"
            ),
        )

    otype = str(chosen["type"])
    patch = str(chosen["patch"])
    expected_id = f"{mc_version}-OptiFine_{otype}_{patch}"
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

    install_start = time.time()
    subprocess.run([java_exe, "-jar", str(jar_path)], check=False)

    after_ids = {v["id"] for v in mll.utils.get_installed_versions(game_dir)}
    new_optifine = [vid for vid in (after_ids - before_ids) if "optifine" in vid.lower()]
    if loader_version:
        if expected_id in new_optifine:
            return expected_id
    elif new_optifine:
        matching_new = [vid for vid in new_optifine if vid.startswith(mc_version)]
        return matching_new[0] if matching_new else new_optifine[0]

    # Check if re-installed/updated into an existing OptiFine folder name
    if loader_version:
        existing_candidates = [expected_id] if expected_id in after_ids else []
    else:
        existing_candidates = [
            vid for vid in after_ids if "optifine" in vid.lower() and vid.startswith(mc_version)
        ]
    for vid in existing_candidates:
        ver_json = Path(game_dir) / "versions" / vid / f"{vid}.json"
        if ver_json.exists():
            try:
                if ver_json.stat().st_mtime >= install_start:
                    return vid
            except OSError:
                pass

    # Check if user installed to default .minecraft and sync automatically (only fresh/matching builds)
    synced = _sync_optifine_from_default_minecraft(
        game_dir,
        mc_version,
        expected_id=expected_id,
        min_mtime=install_start,
    )
    if synced:
        return synced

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
            loader_version=loader_version,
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


def _extract_loader_version(version_id: str, loader_id: str, mc_version: str) -> str:
    if not loader_id:
        return ""
    if loader_id in ("fabric", "quilt"):
        prefix = f"{loader_id}-loader-"
        if version_id.lower().startswith(prefix):
            rest = version_id[len(prefix):]
            suffix = f"-{mc_version}"
            if mc_version and rest.endswith(suffix):
                return rest[:-len(suffix)]
            return rest
    elif loader_id == "forge":
        m = re.search(r"forge[-_]?(.+)$", version_id, re.IGNORECASE)
        if m:
            lv = m.group(1)
            if mc_version and lv.startswith(f"{mc_version}-"):
                lv = lv[len(mc_version) + 1:]
            return lv
    elif loader_id == "neoforge":
        m = re.search(r"neoforge-(.+)$", version_id, re.IGNORECASE)
        if m:
            return m.group(1)
    elif loader_id == "optifine":
        m = re.search(r"optifine_(.+)$", version_id, re.IGNORECASE)
        if m:
            return m.group(1)
    return ""


def get_installed_version_meta(game_dir: str, version_id: str) -> dict[str, str]:
    """Return loader_id, base Minecraft version (inheritsFrom), and loader_version for an installed version."""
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
        if loader_id == "neoforge":
            has_1x_prefix = re.search(r"(?<!\d)(1\.\d+(?:\.\d+)?)(?!\d)", version_id)
            if has_1x_prefix:
                base_mc = has_1x_prefix.group(1)
            else:
                neo_m = re.search(r"neoforge-(\d+)\.(\d+)", version_id, re.IGNORECASE)
                if neo_m:
                    major = int(neo_m.group(1))
                    minor = int(neo_m.group(2))
                    if major >= 20:
                        base_mc = f"1.{major}" if minor == 0 else f"1.{major}.{minor}"
        if not base_mc:
            matches_1x = re.findall(r"(?<!\d)(1\.\d+(?:\.\d+)?)(?!\d)", version_id)
            if matches_1x:
                base_mc = matches_1x[0] if loader_id in ("forge", "optifine", "neoforge") else matches_1x[-1]
            else:
                matches = re.findall(r"(\d+\.\d+(?:\.\d+)?)", version_id)
                if matches:
                    mc_like = [m for m in matches if not m.startswith("0.")]
                    base_mc = mc_like[-1] if mc_like else matches[-1]
    loader_version = _extract_loader_version(version_id, loader_id, base_mc)
    return {
        "id": version_id,
        "loader_id": loader_id,
        "mc_version": base_mc,
        "loader_version": loader_version,
    }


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


def check_modded_version_update(
    old_version_id: str,
    target_mc_version: str,
    game_dir: str,
    *,
    force_refresh: bool = True,
) -> ModUpdateCheckResult:
    """Query the loader's official/default source and check whether a newer modded version is available."""
    meta = get_installed_version_meta(game_dir, old_version_id)
    loader_id = meta.get("loader_id", "").strip()
    if not loader_id:
        raise RuntimeError(f"'{old_version_id}' modlu bir sürüm olarak algılanamadı.")

    current_mc_version = meta.get("mc_version", "").strip()
    current_loader_version = meta.get("loader_version", "").strip()
    mc_ver = (target_mc_version or "").strip() or current_mc_version
    if not mc_ver:
        raise RuntimeError("Hedef Minecraft sürümü belirlenemedi.")

    latest_loader_version, latest_version_id = get_latest_mod_loader_version(
        loader_id,
        mc_ver,
        stable_only=True,
        force_refresh=force_refresh,
    )

    try:
        installed_ids = {
            str(v.get("id", ""))
            for v in mll.utils.get_installed_versions(game_dir)
            if v.get("id")
        }
    except Exception:
        installed_ids = set()

    if mc_ver == current_mc_version:
        if latest_version_id == old_version_id:
            update_available = False
            reason = "already_up_to_date"
        elif (
            current_loader_version
            and _compare_loader_versions(latest_loader_version, current_loader_version) <= 0
        ):
            update_available = False
            reason = "already_up_to_date"
        elif latest_version_id in installed_ids:
            update_available = False
            reason = "latest_already_installed"
        else:
            update_available = True
            reason = "newer_loader_available"
    else:
        if latest_version_id == old_version_id or latest_version_id in installed_ids:
            update_available = False
            reason = "latest_already_installed"
        else:
            update_available = True
            reason = "target_mc_changed"

    source = LOADER_SOURCE_URLS.get(loader_id, f"mll:{loader_id}")
    return ModUpdateCheckResult(
        old_version_id=old_version_id,
        loader_id=loader_id,
        current_mc_version=current_mc_version,
        target_mc_version=mc_ver,
        current_loader_version=current_loader_version,
        latest_loader_version=latest_loader_version,
        latest_version_id=latest_version_id,
        update_available=update_available,
        source=source,
        reason=reason,
    )


def perform_modded_version_update(
    old_version_id: str,
    target_mc_version: str,
    game_dir: str,
    java_path: str | None = None,
    set_status: Callable[[str], None] | None = None,
    set_progress: Callable[[int], None] | None = None,
    set_max: Callable[[int], None] | None = None,
    *,
    force_refresh: bool = True,
) -> ModUpdateOutcome:
    """Check official/default source first; install and remove old version only if a newer version exists."""
    if set_status:
        set_status("Sürüm güncelliği denetleniyor...")

    check = check_modded_version_update(
        old_version_id=old_version_id,
        target_mc_version=target_mc_version,
        game_dir=game_dir,
        force_refresh=force_refresh,
    )
    display = MOD_LOADER_DISPLAY.get(check.loader_id, check.loader_id)

    if not check.update_available:
        msg = f"{display} zaten güncel ({check.latest_version_id})."
        if set_status:
            set_status(msg)
        return ModUpdateOutcome(
            updated=False,
            version_id=old_version_id,
            old_version_id=old_version_id,
            removed_old=False,
            check=check,
            message=msg,
        )

    if set_status:
        set_status(
            f"{display} güncelleniyor ({check.target_mc_version} -> {check.latest_loader_version})..."
        )

    new_version_id = install_modded_version(
        loader_id=check.loader_id,
        mc_version=check.target_mc_version,
        game_dir=game_dir,
        loader_version=check.latest_loader_version,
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

    msg = f"{display} güncellendi: {new_version_id}"
    return ModUpdateOutcome(
        updated=True,
        version_id=new_version_id,
        old_version_id=old_version_id,
        removed_old=removed_old,
        check=check,
        message=msg,
    )


def update_modded_version(
    old_version_id: str,
    target_mc_version: str,
    game_dir: str,
    java_path: str | None = None,
    set_status: Callable[[str], None] | None = None,
    set_progress: Callable[[int], None] | None = None,
    set_max: Callable[[int], None] | None = None,
) -> tuple[str, bool]:
    """Check official/default source first; install the updated modded version and remove old_version_id if different."""
    outcome = perform_modded_version_update(
        old_version_id=old_version_id,
        target_mc_version=target_mc_version,
        game_dir=game_dir,
        java_path=java_path,
        set_status=set_status,
        set_progress=set_progress,
        set_max=set_max,
    )
    return outcome.version_id, outcome.removed_old
