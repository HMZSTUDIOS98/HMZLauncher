"""Mod search, download, dependency resolution, and local mods/ manager (Modrinth + CurseForge)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import requests

from hmzlauncher import APP_NAME, APP_VERSION


MODRINTH_API_BASE = "https://api.modrinth.com/v2"
CURSEFORGE_API_BASE = "https://api.curseforge.com/v1"
CURSEFORGE_PROXY_BASE = "https://hmzlauncher-cf-proxy.gemicibasihamza.workers.dev/v1"
CURSEFORGE_MINECRAFT_GAME_ID = 432
CURSEFORGE_MODS_CLASS_ID = 6

# CurseForge modLoaderType integer mapping
CURSEFORGE_LOADER_IDS: dict[str, int] = {
    "forge": 1,
    "cauldron": 2,
    "liteloader": 3,
    "fabric": 4,
    "quilt": 5,
    "neoforge": 6,
}

USER_AGENT = f"HMZSTUDIOS98/{APP_NAME}/{APP_VERSION} (https://github.com/HMZSTUDIOS98/HMZLauncher)"
MAX_MOD_BYTES = 256 * 1024 * 1024

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._\-+() ]+")


class ModManagerError(RuntimeError):
    """Raised when a mod search, download, or verification operation fails."""


class CurseForgeDownloadBlockedError(ModManagerError):
    """Raised when a CurseForge mod author disables 3rd-party direct downloads."""

    def __init__(self, message: str, page_url: str = "") -> None:
        super().__init__(message)
        self.page_url = page_url


@dataclass
class ModSearchResult:
    """Normalized mod search result across Modrinth and CurseForge."""

    source: str  # "modrinth" | "curseforge"
    project_id: str
    title: str
    author: str
    description: str
    downloads: int
    page_url: str
    icon_url: str = ""
    loaders: list[str] = field(default_factory=list)
    game_versions: list[str] = field(default_factory=list)
    allow_direct_download: bool = True


@dataclass
class ModSearchPage:
    """Paginated search response from Modrinth or CurseForge."""

    results: list[ModSearchResult]
    total_hits: int
    offset: int
    limit: int


@dataclass
class InstalledMod:
    """Represents a .jar (or disabled .jar.disabled) file inside <game_dir>/mods."""

    filename: str
    path: Path
    enabled: bool
    size_bytes: int


def get_mods_dir(game_dir: str | Path) -> Path:
    """Return <game_dir>/mods, creating it if needed."""
    mods_dir = Path(game_dir).resolve() / "mods"
    mods_dir.mkdir(parents=True, exist_ok=True)
    return mods_dir


def _sanitize_jar_filename(raw_name: str) -> str:
    name = Path(raw_name).name.strip()
    if not name or name in (".", ".."):
        raise ModManagerError("Geçersiz mod dosya adı.")
    name = _SAFE_FILENAME_RE.sub("_", name)
    if not name.lower().endswith(".jar"):
        name += ".jar"
    return name


def _safe_target_in_mods(mods_dir: Path, filename: str) -> Path:
    resolved_mods = mods_dir.resolve()
    target = (resolved_mods / _sanitize_jar_filename(filename)).resolve()
    if target.parent != resolved_mods:
        raise ModManagerError("Güvenlik engeli: geçersiz hedef mod yolu.")
    return target


def _verify_file_hashes(path: Path, hashes: dict[str, str]) -> bool:
    """Verify file integrity against sha512, sha1, or md5 when provided."""
    for algo in ("sha512", "sha1", "md5"):
        expected = str(hashes.get(algo, "")).strip().lower()
        if not expected:
            continue
        h = hashlib.new(algo)
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        if h.hexdigest().lower() != expected:
            return False
    return True


def _download_verified_jar(
    url: str,
    mods_dir: Path,
    filename: str,
    hashes: dict[str, str] | None = None,
    timeout: int = 45,
) -> Path:
    if not url.startswith("https://"):
        raise ModManagerError("Mod indirme bağlantısı yalnızca HTTPS olabilir.")

    target = _safe_target_in_mods(mods_dir, filename)
    tmp = target.with_suffix(target.suffix + ".tmp")

    try:
        with requests.get(url, headers={"User-Agent": USER_AGENT}, stream=True, timeout=timeout) as resp:
            if not resp.ok:
                raise ModManagerError(f"Mod indirilemedi (HTTP {resp.status_code}).")

            final_url = getattr(resp, "url", None)
            if isinstance(final_url, str) and final_url and not final_url.startswith("https://"):
                raise ModManagerError("Mod indirme yönlendirmesi güvenli (HTTPS) değil.")

            headers = getattr(resp, "headers", None)
            raw_len: Any = None
            if isinstance(headers, dict):
                for hdr_key, hdr_val in headers.items():
                    if isinstance(hdr_key, str) and hdr_key.lower() == "content-length":
                        raw_len = hdr_val
                        break
            elif hasattr(headers, "get"):
                raw_len = headers.get("Content-Length")
                if raw_len is None:
                    raw_len = headers.get("content-length")
            if isinstance(raw_len, (str, int)) and not isinstance(raw_len, bool):
                try:
                    if int(raw_len) > MAX_MOD_BYTES:
                        raise ModManagerError(
                            f"Mod dosyası izin verilen maksimum boyutu ({MAX_MOD_BYTES // (1024 * 1024)} MB) aşıyor."
                        )
                except ValueError:
                    pass

            downloaded = 0
            with tmp.open("wb") as fh:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        downloaded += len(chunk)
                        if downloaded > MAX_MOD_BYTES:
                            raise ModManagerError(
                                f"Mod dosyası izin verilen maksimum boyutu ({MAX_MOD_BYTES // (1024 * 1024)} MB) aşıyor."
                            )
                        fh.write(chunk)

        if hashes and not _verify_file_hashes(tmp, hashes):
            tmp.unlink(missing_ok=True)
            raise ModManagerError(f"Mod dosyası bütünlük doğrulamasından geçemedi: {target.name}")

        tmp.replace(target)
        return target
    except ModManagerError:
        tmp.unlink(missing_ok=True)
        raise
    except requests.RequestException as exc:
        tmp.unlink(missing_ok=True)
        raise ModManagerError(f"İndirme bağlantı hatası: {exc}") from exc


# ---------------------------------------------------------------------------
# Modrinth v2 API (No API key required)
# ---------------------------------------------------------------------------
def search_modrinth_page(
    query: str,
    game_version: str = "",
    loader: str = "",
    limit: int = 20,
    offset: int = 0,
    timeout: int = 15,
) -> ModSearchPage:
    """Search mods on Modrinth v2 API with pagination (offset + total_hits)."""
    facets: list[list[str]] = [["project_type:mod"]]
    gv = game_version.strip()
    ld = loader.strip().lower()
    if gv:
        facets.append([f"versions:{gv}"])
    if ld and ld != "all":
        facets.append([f"categories:{ld}"])

    safe_limit = max(1, min(int(limit), 100))
    safe_offset = max(0, int(offset))
    params = {
        "query": query.strip(),
        "limit": safe_limit,
        "offset": safe_offset,
        "facets": json.dumps(facets),
    }

    try:
        resp = requests.get(
            f"{MODRINTH_API_BASE}/search",
            params=params,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise ModManagerError(f"Modrinth sunucusuna ulaşılamadı: {exc}") from exc

    if not resp.ok:
        raise ModManagerError(f"Modrinth arama hatası (HTTP {resp.status_code}).")

    data = resp.json()
    hits = data.get("hits", []) if isinstance(data, dict) else []
    total_hits = int(data.get("total_hits", len(hits))) if isinstance(data, dict) else len(hits)
    results: list[ModSearchResult] = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        project_id = str(hit.get("project_id") or hit.get("slug") or "").strip()
        slug = str(hit.get("slug") or project_id).strip()
        if not project_id:
            continue
        cats = [str(c) for c in hit.get("categories", [])]
        known_loaders = [c for c in cats if c in ("fabric", "forge", "neoforge", "quilt")]
        results.append(
            ModSearchResult(
                source="modrinth",
                project_id=project_id,
                title=str(hit.get("title") or slug),
                author=str(hit.get("author") or "Bilinmiyor"),
                description=str(hit.get("description") or "").strip(),
                downloads=int(hit.get("downloads") or 0),
                page_url=f"https://modrinth.com/mod/{slug}",
                icon_url=str(hit.get("icon_url") or ""),
                loaders=known_loaders,
                game_versions=[str(v) for v in hit.get("versions", [])],
                allow_direct_download=True,
            )
        )
    return ModSearchPage(
        results=results,
        total_hits=total_hits,
        offset=safe_offset,
        limit=safe_limit,
    )


def search_modrinth(
    query: str,
    game_version: str = "",
    loader: str = "",
    limit: int = 20,
    timeout: int = 15,
) -> list[ModSearchResult]:
    """Search mods on Modrinth v2 API with optional Minecraft version and loader filters."""
    return search_modrinth_page(
        query,
        game_version=game_version,
        loader=loader,
        limit=limit,
        offset=0,
        timeout=timeout,
    ).results


def _pick_modrinth_version(
    versions: list[dict[str, Any]],
    game_version: str = "",
    loader: str = "",
) -> dict[str, Any] | None:
    if not versions:
        return None
    gv = game_version.strip()
    ld = loader.strip().lower()

    def _matches(v: dict[str, Any]) -> bool:
        gvs = [str(x) for x in v.get("game_versions", [])]
        lds = [str(x).lower() for x in v.get("loaders", [])]
        if gv and gv not in gvs:
            return False
        if ld and ld != "all" and ld not in lds:
            return False
        return True

    candidates = [v for v in versions if _matches(v)]
    if not candidates:
        return None
    # Prefer stable releases over beta/alpha
    rank = {"release": 3, "beta": 2, "alpha": 1}
    candidates.sort(
        key=lambda v: (
            rank.get(str(v.get("version_type", "")).lower(), 0),
            str(v.get("date_published", "")),
        ),
        reverse=True,
    )
    return candidates[0]


def install_modrinth_mod(
    project_id: str,
    game_dir: str | Path,
    game_version: str = "",
    loader: str = "",
    include_dependencies: bool = True,
    status_cb: Callable[[str], None] | None = None,
    _visited: set[str] | None = None,
    timeout: int = 20,
) -> list[Path]:
    """Download and install a Modrinth mod (and optionally its required dependencies) into <game_dir>/mods."""
    visited = _visited if _visited is not None else set()
    pid = project_id.strip()
    if not pid or pid in visited:
        return []
    visited.add(pid)

    params: dict[str, str] = {}
    if game_version.strip():
        params["game_versions"] = json.dumps([game_version.strip()])
    if loader.strip() and loader.strip().lower() != "all":
        params["loaders"] = json.dumps([loader.strip().lower()])

    try:
        resp = requests.get(
            f"{MODRINTH_API_BASE}/project/{pid}/version",
            params=params,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise ModManagerError(f"Modrinth sürüm bilgisi alınamadı ({pid}): {exc}") from exc

    if not resp.ok:
        raise ModManagerError(f"Modrinth sürüm sorgusu başarısız ({pid}, HTTP {resp.status_code}).")

    versions = resp.json()
    if not isinstance(versions, list):
        raise ModManagerError(f"Modrinth geçersiz sürüm yanıtı döndürdü ({pid}).")

    chosen = _pick_modrinth_version(versions, game_version=game_version, loader=loader)
    if not chosen:
        ctx = " / ".join(x for x in (game_version.strip(), loader.strip()) if x and x.lower() != "all")
        suffix = f" ({ctx})" if ctx else ""
        raise ModManagerError(f"Bu mod için uyumlu sürüm bulunamadı{suffix}.")

    files = list(chosen.get("files", []))
    primary = next((f for f in files if f.get("primary")), files[0] if files else None)
    if not primary:
        raise ModManagerError("Mod sürümünde indirilebilir dosya bulunamadı.")

    url = str(primary.get("url") or "")
    filename = str(primary.get("filename") or f"{pid}.jar")
    hashes = primary.get("hashes") if isinstance(primary.get("hashes"), dict) else {}

    mods_dir = get_mods_dir(game_dir)
    if status_cb:
        status_cb(f"İndiriliyor: {filename}")
    installed_path = _download_verified_jar(url, mods_dir, filename, hashes=hashes)
    installed = [installed_path]

    if include_dependencies:
        for dep in chosen.get("dependencies", []):
            if not isinstance(dep, dict):
                continue
            if str(dep.get("dependency_type", "")).lower() != "required":
                continue
            dep_pid = str(dep.get("project_id") or "").strip()
            if not dep_pid or dep_pid in visited:
                continue
            if status_cb:
                status_cb(f"Gerekli bağımlılık kontrol ediliyor: {dep_pid}")
            try:
                dep_paths = install_modrinth_mod(
                    dep_pid,
                    game_dir=game_dir,
                    game_version=game_version,
                    loader=loader,
                    include_dependencies=True,
                    status_cb=status_cb,
                    _visited=visited,
                    timeout=timeout,
                )
                installed.extend(dep_paths)
            except ModManagerError as exc:
                msg = str(exc)
                if not msg.startswith("Gerekli bağımlılık"):
                    msg = f"Gerekli bağımlılık kurulamadı ({dep_pid}): {msg}"
                raise ModManagerError(msg) from exc

    return installed


# ---------------------------------------------------------------------------
# CurseForge v1 API (Requires user-supplied API key from console.curseforge.com)
# ---------------------------------------------------------------------------
def _curseforge_endpoint(path: str, api_key: str) -> tuple[str, dict[str, str]]:
    """Use direct CurseForge API when api_key is supplied, otherwise our keyless Cloudflare Worker proxy."""
    key = api_key.strip()
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if key:
        headers["x-api-key"] = key
        return f"{CURSEFORGE_API_BASE}{path}", headers
    return f"{CURSEFORGE_PROXY_BASE}{path}", headers


def search_curseforge_page(
    query: str,
    api_key: str = "",
    game_version: str = "",
    loader: str = "",
    limit: int = 20,
    offset: int = 0,
    timeout: int = 15,
) -> ModSearchPage:
    """Search mods on CurseForge v1 API with pagination (index + pagination.totalCount)."""
    url, headers = _curseforge_endpoint("/mods/search", api_key)

    safe_limit = max(1, min(int(limit), 50))
    # CurseForge API enforces index + pageSize <= 10000
    max_offset = max(0, 10000 - safe_limit)
    safe_offset = max(0, min(int(offset), max_offset))

    params: dict[str, Any] = {
        "gameId": CURSEFORGE_MINECRAFT_GAME_ID,
        "classId": CURSEFORGE_MODS_CLASS_ID,
        "searchFilter": query.strip(),
        "pageSize": safe_limit,
        "index": safe_offset,
        "sortField": 2,  # Popularity
        "sortOrder": "desc",
    }
    if game_version.strip():
        params["gameVersion"] = game_version.strip()
    ld = loader.strip().lower()
    if ld in CURSEFORGE_LOADER_IDS:
        params["modLoaderType"] = CURSEFORGE_LOADER_IDS[ld]

    try:
        resp = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise ModManagerError(f"CurseForge sunucusuna ulaşılamadı: {exc}") from exc

    if resp.status_code in (401, 403):
        raise ModManagerError("CurseForge API anahtarı geçersiz veya yetkisiz (HTTP " + str(resp.status_code) + ").")
    if not resp.ok:
        raise ModManagerError(f"CurseForge arama hatası (HTTP {resp.status_code}).")

    payload = resp.json()
    items = payload.get("data", []) if isinstance(payload, dict) else []
    pagination = payload.get("pagination", {}) if isinstance(payload, dict) else {}
    total_count = int(pagination.get("totalCount", len(items))) if isinstance(pagination, dict) else len(items)
    # Cap reachable total to CurseForge's 10,000 result window
    total_hits = min(total_count, 10000)

    results: list[ModSearchResult] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        mod_id = str(item.get("id") or "").strip()
        if not mod_id:
            continue
        authors = [str(a.get("name", "")) for a in item.get("authors", []) if isinstance(a, dict)]
        links = item.get("links") if isinstance(item.get("links"), dict) else {}
        logo = item.get("logo") if isinstance(item.get("logo"), dict) else {}
        page_url = str(links.get("websiteUrl") or f"https://www.curseforge.com/minecraft/mc-mods/{item.get('slug', '')}")
        allow_dl = bool(item.get("allowModDistribution", True))
        latest_indexes = item.get("latestFilesIndexes", [])
        gvs: list[str] = []
        lds: list[str] = []
        rev_loader = {v: k for k, v in CURSEFORGE_LOADER_IDS.items()}
        for idx in latest_indexes if isinstance(latest_indexes, list) else []:
            if not isinstance(idx, dict):
                continue
            gv_val = str(idx.get("gameVersion") or "").strip()
            if gv_val and gv_val not in gvs:
                gvs.append(gv_val)
            ld_val = rev_loader.get(int(idx.get("modLoader") or 0), "")
            if ld_val and ld_val not in lds:
                lds.append(ld_val)
        results.append(
            ModSearchResult(
                source="curseforge",
                project_id=mod_id,
                title=str(item.get("name") or mod_id),
                author=", ".join(a for a in authors if a) or "Bilinmiyor",
                description=str(item.get("summary") or "").strip(),
                downloads=int(item.get("downloadCount") or 0),
                page_url=page_url,
                icon_url=str(logo.get("thumbnailUrl") or logo.get("url") or ""),
                loaders=lds,
                game_versions=gvs,
                allow_direct_download=allow_dl,
            )
        )
    return ModSearchPage(
        results=results,
        total_hits=total_hits,
        offset=safe_offset,
        limit=safe_limit,
    )


def search_curseforge(
    query: str,
    api_key: str = "",
    game_version: str = "",
    loader: str = "",
    limit: int = 20,
    timeout: int = 15,
) -> list[ModSearchResult]:
    """Search mods on CurseForge v1 API (uses user api_key if set, otherwise HMZLauncher proxy)."""
    return search_curseforge_page(
        query,
        api_key=api_key,
        game_version=game_version,
        loader=loader,
        limit=limit,
        offset=0,
        timeout=timeout,
    ).results


def install_curseforge_mod(
    mod_id: str,
    api_key: str = "",
    game_dir: str | Path = "",
    game_version: str = "",
    loader: str = "",
    page_url: str = "",
    status_cb: Callable[[str], None] | None = None,
    timeout: int = 20,
) -> Path:
    """Download and install a CurseForge mod if the author allows 3rd-party distribution."""
    url, headers = _curseforge_endpoint(f"/mods/{mod_id.strip()}/files", api_key)

    params: dict[str, Any] = {"pageSize": 20}
    if game_version.strip():
        params["gameVersion"] = game_version.strip()
    ld = loader.strip().lower()
    if ld in CURSEFORGE_LOADER_IDS:
        params["modLoaderType"] = CURSEFORGE_LOADER_IDS[ld]

    try:
        resp = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise ModManagerError(f"CurseForge dosya listesi alınamadı: {exc}") from exc

    if resp.status_code in (401, 403):
        raise ModManagerError(f"CurseForge API anahtarı geçersiz veya yetkisiz (HTTP {resp.status_code}).")
    if not resp.ok:
        raise ModManagerError(f"CurseForge dosya sorgusu başarısız (HTTP {resp.status_code}).")

    files = resp.json().get("data", [])
    if not isinstance(files, list) or not files:
        raise ModManagerError("Bu mod için seçili sürümde uyumlu dosya bulunamadı.")

    # Prefer releaseType == 1 (Release) then newest fileDate
    files.sort(
        key=lambda f: (
            1 if int(f.get("releaseType") or 0) == 1 else 0,
            str(f.get("fileDate") or ""),
        ),
        reverse=True,
    )
    chosen = files[0]
    dl_url = str(chosen.get("downloadUrl") or "").strip()
    filename = str(chosen.get("fileName") or f"cf-{mod_id}.jar")

    if not dl_url:
        raise CurseForgeDownloadBlockedError(
            "Bu modun yapımcısı 3. parti başlatıcı indirmesini kapatmış. Tarayıcıdan indirebilirsiniz.",
            page_url=page_url or f"https://www.curseforge.com/minecraft/mc-mods/",
        )

    hashes: dict[str, str] = {}
    for h in chosen.get("hashes", []) if isinstance(chosen.get("hashes"), list) else []:
        if not isinstance(h, dict):
            continue
        algo_id = int(h.get("algo") or 0)
        val = str(h.get("value") or "").strip().lower()
        if algo_id == 1 and val:
            hashes["sha1"] = val
        elif algo_id == 2 and val:
            hashes["md5"] = val

    mods_dir = get_mods_dir(game_dir)
    if status_cb:
        status_cb(f"İndiriliyor: {filename}")
    return _download_verified_jar(dl_url, mods_dir, filename, hashes=hashes)


# ---------------------------------------------------------------------------
# Local mods/ folder manager (.jar <-> .jar.disabled)
# ---------------------------------------------------------------------------
def list_installed_mods(game_dir: str | Path) -> list[InstalledMod]:
    """List installed .jar and disabled .jar.disabled mods in <game_dir>/mods."""
    mods_dir = get_mods_dir(game_dir)
    items: list[InstalledMod] = []
    for entry in mods_dir.iterdir():
        if not entry.is_file():
            continue
        lower = entry.name.lower()
        if lower.endswith(".jar"):
            items.append(
                InstalledMod(
                    filename=entry.name,
                    path=entry,
                    enabled=True,
                    size_bytes=entry.stat().st_size,
                )
            )
        elif lower.endswith(".jar.disabled"):
            items.append(
                InstalledMod(
                    filename=entry.name,
                    path=entry,
                    enabled=False,
                    size_bytes=entry.stat().st_size,
                )
            )
    items.sort(key=lambda m: m.filename.lower())
    return items


def toggle_installed_mod(mod_path: str | Path, game_dir: str | Path) -> Path:
    """Toggle a local mod between enabled (.jar) and disabled (.jar.disabled)."""
    mods_dir = get_mods_dir(game_dir).resolve()
    src = Path(mod_path).resolve()
    if src.parent != mods_dir or not src.is_file():
        raise ModManagerError("Geçersiz mod dosyası yolu.")

    if src.name.lower().endswith(".jar.disabled"):
        dst_name = src.name[: -len(".disabled")]
    elif src.name.lower().endswith(".jar"):
        dst_name = src.name + ".disabled"
    else:
        raise ModManagerError("Yalnızca .jar veya .jar.disabled dosyaları değiştirilebilir.")

    dst = (mods_dir / dst_name).resolve()
    if dst.parent != mods_dir:
        raise ModManagerError("Güvenlik engeli: geçersiz hedef dosya yolu.")
    src.replace(dst)
    return dst


def remove_installed_mod(mod_path: str | Path, game_dir: str | Path) -> None:
    """Safely delete a mod file inside <game_dir>/mods."""
    mods_dir = get_mods_dir(game_dir).resolve()
    target = Path(mod_path).resolve()
    if target.parent != mods_dir or not target.is_file():
        raise ModManagerError("Geçersiz mod dosyası yolu.")
    lower = target.name.lower()
    if not (lower.endswith(".jar") or lower.endswith(".jar.disabled")):
        raise ModManagerError("Yalnızca .jar veya .jar.disabled dosyaları silinebilir.")
    target.unlink()
