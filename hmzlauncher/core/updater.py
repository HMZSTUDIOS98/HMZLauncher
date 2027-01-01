"""GitHub Releases auto-updater for HMZLauncher (supports both Alpha pre-releases and stable releases)."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import requests

from hmzlauncher import APP_BUILD, APP_NAME, APP_VERSION
from hmzlauncher.core.config import get_default_app_dir


GITHUB_REPO = "HMZSTUDIOS98/HMZLauncher"
GITHUB_RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=20"
GITHUB_RELEASES_WEB = f"https://github.com/{GITHUB_REPO}/releases"
USER_AGENT = f"{APP_NAME}/{APP_VERSION}"

_CHANNEL_RANK = {"alpha": 1, "beta": 2, "rc": 3, "": 4}


@dataclass
class UpdateInfo:
    """Metadata describing an available HMZLauncher release."""

    version: str
    tag_name: str
    title: str
    notes: str
    html_url: str
    installer_url: str = ""
    installer_name: str = ""
    sha256_url: str = ""
    is_prerelease: bool = False


_PREFIX_RE = re.compile(
    r"^(?:HMZLauncher[\s\-_]*)?(?:NT[\s\-_]*)?(?:[vV](?=\d))?",
    re.IGNORECASE,
)
_VERSION_CORE_RE = re.compile(
    r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-.]?(alpha|beta|rc)(?:\.?(\d+))?)?",
    re.IGNORECASE,
)
_BUILD_RE = re.compile(r"\b(?:build[\s:\-_]+)?([A-Za-z])(\d+)\b", re.IGNORECASE)


def _extract_build_str(text: str) -> str:
    """Extract normalized build identifier like 'A114' from a tag, version, or release title."""
    s = str(text or "").strip()
    if not s:
        return ""
    clean = _PREFIX_RE.sub("", s)
    m = _VERSION_CORE_RE.match(clean)
    remainder = clean[m.end():] if m else clean
    bm = _BUILD_RE.search(remainder)
    if not bm:
        return ""
    return f"{bm.group(1).upper()}{bm.group(2)}"


def parse_version_tuple(version_str: str) -> tuple[int, int, int, int, int, int, int]:
    """Parse version like 'NT-v5.1-alpha-A114', 'NT v5.1-alpha (Build A114)', '6.1' into a 7-tuple."""
    s = str(version_str or "").strip()
    if not s:
        return (0, 0, 0, 0, 0, 0, 0)
    clean = _PREFIX_RE.sub("", s)
    m = _VERSION_CORE_RE.match(clean)
    if m:
        major = int(m.group(1) or 0)
        minor = int(m.group(2) or 0)
        patch = int(m.group(3) or 0)
        channel = (m.group(4) or "").lower()
        channel_num = int(m.group(5) or 0) if m.group(5) else 0
        core = (major, minor, patch, _CHANNEL_RANK.get(channel, 4), channel_num)
        remainder = clean[m.end():]
    else:
        core = (0, 0, 0, 0, 0)
        remainder = clean

    bm = _BUILD_RE.search(remainder)
    if bm:
        build_letter_ord = ord(bm.group(1).upper())
        build_num = int(bm.group(2))
    else:
        build_letter_ord = 0
        build_num = 0

    return (*core, build_letter_ord, build_num)


def is_newer_version(
    remote_version: str,
    current_version: str = APP_VERSION,
    current_build: str = APP_BUILD,
    remote_build: str = "",
) -> bool:
    """Return True if remote_version (with optional remote_build) is strictly newer than current_version/current_build."""
    remote_build_clean = str(remote_build or "").strip()
    current_build_clean = str(current_build or "").strip()

    effective_remote = (
        remote_version
        if _extract_build_str(remote_version) or not remote_build_clean
        else f"{remote_version} {remote_build_clean}"
    )
    effective_current = (
        current_version
        if _extract_build_str(current_version) or not current_build_clean
        else f"{current_version} {current_build_clean}"
    )
    return parse_version_tuple(effective_remote) > parse_version_tuple(effective_current)


def _format_current_label(current_version: str, current_build: str) -> str:
    build_clean = str(current_build or "").strip()
    if build_clean and not _extract_build_str(current_version):
        return f"{current_version} (Build {build_clean})"
    return current_version


def _release_version_and_build(release: dict[str, Any]) -> tuple[str, str, str]:
    tag = str(release.get("tag_name") or "").strip()
    rel_name = str(release.get("name") or "").strip()
    build = _extract_build_str(tag) or _extract_build_str(rel_name)
    ver_source = tag if parse_version_tuple(tag)[:5] != (0, 0, 0, 0, 0) else (rel_name or tag)
    return ver_source, build, tag


def _release_sort_key(release: dict[str, Any]) -> tuple[int, int, int, int, int, int, int]:
    ver_source, build, _ = _release_version_and_build(release)
    effective = (
        ver_source
        if _extract_build_str(ver_source) or not build
        else f"{ver_source} {build}"
    )
    return parse_version_tuple(effective)


def check_for_updates(
    current_version: str = APP_VERSION,
    current_build: str = APP_BUILD,
) -> tuple[UpdateInfo | None, str]:
    """Check GitHub Releases for a newer HMZLauncher version.

    Returns (UpdateInfo | None, status_message).
    """
    current_label = _format_current_label(current_version, current_build)

    try:
        resp = requests.get(
            GITHUB_RELEASES_API,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": USER_AGENT,
            },
            timeout=10,
        )
    except requests.RequestException as exc:
        return None, f"Güncelleme sunucusuna ulaşılamadı: {exc}"

    if resp.status_code == 404:
        return None, f"Güncel sürüm kullanıyorsunuz ({current_label} — henüz GitHub yayını yok)."
    if not resp.ok:
        return None, f"GitHub API yanıt hatası (HTTP {resp.status_code})."

    releases: list[dict[str, Any]] = resp.json()
    if not isinstance(releases, list) or not releases:
        return None, f"Güncel sürüm kullanıyorsunuz ({current_label})."

    # Find the newest non-draft release (including Alpha pre-releases)
    valid = [r for r in releases if not r.get("draft")]
    if not valid:
        return None, f"Güncel sürüm kullanıyorsunuz ({current_label})."

    valid.sort(key=_release_sort_key, reverse=True)
    latest = valid[0]
    ver_source, build, tag = _release_version_and_build(latest)
    rel_name = str(latest.get("name") or "").strip()

    if not is_newer_version(ver_source, current_version, current_build=current_build, remote_build=build):
        return None, f"HMZLauncher güncel ({current_label})."

    base_ver = (tag or rel_name).lstrip("vV")
    if build and not _extract_build_str(base_ver):
        clean_ver = f"{base_ver}-{build}"
    else:
        clean_ver = base_ver

    installer_url = ""
    installer_name = ""
    sha256_url = ""
    for asset in latest.get("assets", []):
        name = str(asset.get("name", ""))
        lower = name.lower()
        if lower.endswith(".exe") and ("setup" in lower or "hmzlauncher" in lower) and not installer_url:
            installer_url = str(asset.get("browser_download_url", ""))
            installer_name = name
        elif lower in ("sha256sums.txt", "sha256.txt") or lower.endswith(".sha256"):
            sha256_url = str(asset.get("browser_download_url", ""))

    info = UpdateInfo(
        version=clean_ver,
        tag_name=tag,
        title=str(rel_name or f"{APP_NAME} {tag}"),
        notes=str(latest.get("body") or "Yeni sürüm yayınlandı.").strip(),
        html_url=str(latest.get("html_url") or GITHUB_RELEASES_WEB),
        installer_url=installer_url,
        installer_name=installer_name,
        sha256_url=sha256_url,
        is_prerelease=bool(latest.get("prerelease", False)),
    )
    return info, f"Yeni sürüm bulundu: v{clean_ver}"


def download_update_installer(
    info: UpdateInfo,
    progress_cb: Callable[[int, int], None] | None = None,
) -> Path:
    """Download the Windows Setup EXE strictly from the official HMZLauncher GitHub Releases URL."""
    allowed_prefix = f"https://github.com/{GITHUB_REPO}/releases/download/"
    if not info.installer_url or not info.installer_url.startswith(allowed_prefix):
        raise RuntimeError("Güncelleme dosyası yalnızca resmi HMZLauncher GitHub Releases üzerinden indirilebilir.")
    if not info.sha256_url or not info.sha256_url.startswith(allowed_prefix):
        raise RuntimeError("Güncelleme için SHA256SUMS.txt doğrulama dosyası bulunamadı (fail-closed).")

    updates_dir = (get_default_app_dir() / "cache" / "updates").resolve()
    updates_dir.mkdir(parents=True, exist_ok=True)
    raw_name = info.installer_name or f"HMZLauncher-Setup-{info.version}.exe"
    filename = Path(raw_name).name
    if not filename.lower().endswith(".exe"):
        filename = f"HMZLauncher-Setup-{info.version}.exe"
    target = (updates_dir / filename).resolve()
    if target.parent != updates_dir:
        raise RuntimeError("Geçersiz güncelleme dosya adı.")
    tmp = target.with_suffix(".tmp")

    hasher = hashlib.sha256()
    try:
        with requests.get(info.installer_url, headers={"User-Agent": USER_AGENT}, stream=True, timeout=60) as r:
            r.raise_for_status()
            final_url = getattr(r, "url", None)
            if isinstance(final_url, str) and final_url and not final_url.startswith("https://"):
                raise RuntimeError("Güncelleme indirme yönlendirmesi güvenli (HTTPS) değil.")
            headers = getattr(r, "headers", None)
            raw_total: Any = headers.get("content-length", 0) if hasattr(headers, "get") else 0
            total = 0
            if isinstance(raw_total, (str, int)) and not isinstance(raw_total, bool):
                try:
                    total = int(raw_total)
                except ValueError:
                    total = 0
            downloaded = 0
            with tmp.open("wb") as fh:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        hasher.update(chunk)
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if progress_cb and total > 0:
                            progress_cb(downloaded, total)

        # Fail-closed SHA-256 verification against official SHA256SUMS.txt
        sha_resp = requests.get(info.sha256_url, headers={"User-Agent": USER_AGENT}, timeout=15)
        sha_resp.raise_for_status()
        sha_final_url = getattr(sha_resp, "url", None)
        if isinstance(sha_final_url, str) and sha_final_url and not sha_final_url.startswith("https://"):
            raise RuntimeError("SHA256SUMS.txt yönlendirmesi güvenli (HTTPS) değil.")

        expected = ""
        for line in sha_resp.text.splitlines():
            parts = line.strip().split()
            if len(parts) < 2:
                continue
            cand_hash = parts[0].lower()
            cand_name = parts[-1].lstrip("*")
            if (cand_name == filename or Path(cand_name).name == filename) and re.fullmatch(
                r"[0-9a-f]{64}", cand_hash
            ):
                expected = cand_hash
                break

        if not expected:
            raise RuntimeError(f"SHA256SUMS.txt içinde '{filename}' için doğrulama özeti bulunamadı.")
        if hasher.hexdigest().lower() != expected:
            raise RuntimeError("Güncelleme dosyasının SHA-256 bütünlük doğrulaması başarısız oldu!")

        tmp.replace(target)
        return target
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def launch_installer_and_prepare_exit(installer_path: Path) -> None:
    """Start the downloaded Inno Setup EXE in unattended auto-update mode so the launcher updates itself cleanly."""
    silent_args = "/SILENT /CLOSEAPPLICATIONS /NORESTART"
    if os.name == "nt":
        try:
            import ctypes

            rc = ctypes.windll.shell32.ShellExecuteW(
                None,
                "open",
                str(installer_path),
                silent_args,
                str(installer_path.parent),
                1,
            )
            if rc > 32:
                return
        except Exception:
            pass
        subprocess.Popen(
            [str(installer_path), "/SILENT", "/CLOSEAPPLICATIONS", "/NORESTART"],
            close_fds=True,
        )
    else:
        subprocess.Popen([str(installer_path)])
