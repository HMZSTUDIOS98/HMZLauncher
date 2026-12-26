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

from hmzlauncher import APP_NAME, APP_VERSION
from hmzlauncher.core.config import get_default_app_dir


GITHUB_REPO = "HMZSTUDIOS98/HMZLauncher"
GITHUB_RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=5"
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


def parse_version_tuple(version_str: str) -> tuple[int, int, int, int, int]:
    """Parse version like 'NT v5.1-alpha', 'v5.1-alpha', '6.1', '1.0.0' into a comparable tuple."""
    clean = re.sub(r"^(?:NT[\s\-_]*)?[vV]?", "", version_str.strip(), flags=re.IGNORECASE)
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-.]?(alpha|beta|rc)\.?(\d*))?", clean, re.IGNORECASE)
    if not m:
        return (0, 0, 0, 0, 0)
    major = int(m.group(1) or 0)
    minor = int(m.group(2) or 0)
    patch = int(m.group(3) or 0)
    channel = (m.group(4) or "").lower()
    channel_num = int(m.group(5) or 0) if m.group(5) else 0
    return (major, minor, patch, _CHANNEL_RANK.get(channel, 4), channel_num)


def is_newer_version(remote_version: str, current_version: str = APP_VERSION) -> bool:
    """Return True if remote_version is strictly newer than current_version."""
    return parse_version_tuple(remote_version) > parse_version_tuple(current_version)


def check_for_updates(current_version: str = APP_VERSION) -> tuple[UpdateInfo | None, str]:
    """Check GitHub Releases for a newer HMZLauncher version.

    Returns (UpdateInfo | None, status_message).
    """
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
        return None, f"Güncel sürüm kullanıyorsunuz ({current_version} — henüz GitHub yayını yok)."
    if not resp.ok:
        return None, f"GitHub API yanıt hatası (HTTP {resp.status_code})."

    releases: list[dict[str, Any]] = resp.json()
    if not isinstance(releases, list) or not releases:
        return None, f"Güncel sürüm kullanıyorsunuz ({current_version})."

    # Find the newest non-draft release (including Alpha pre-releases)
    valid = [r for r in releases if not r.get("draft")]
    if not valid:
        return None, f"Güncel sürüm kullanıyorsunuz ({current_version})."

    valid.sort(key=lambda r: parse_version_tuple(str(r.get("tag_name", ""))), reverse=True)
    latest = valid[0]
    tag = str(latest.get("tag_name", "")).strip()
    clean_ver = tag.lstrip("vV")

    if not is_newer_version(clean_ver, current_version):
        return None, f"HMZLauncher güncel ({current_version})."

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
        title=str(latest.get("name") or f"{APP_NAME} {tag}"),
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
    with requests.get(info.installer_url, headers={"User-Agent": USER_AGENT}, stream=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        downloaded = 0
        with tmp.open("wb") as fh:
            for chunk in r.iter_content(chunk_size=65536):
                if chunk:
                    hasher.update(chunk)
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb and total > 0:
                        progress_cb(downloaded, total)

    # Verify SHA-256 against SHA256SUMS.txt if published alongside the release
    if info.sha256_url and info.sha256_url.startswith(allowed_prefix):
        sha_resp = requests.get(info.sha256_url, headers={"User-Agent": USER_AGENT}, timeout=15)
        sha_resp.raise_for_status()
        expected = ""
        for line in sha_resp.text.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[-1].lstrip("*") == filename:
                expected = parts[0].lower()
                break
        if expected and hasher.hexdigest().lower() != expected:
            tmp.unlink(missing_ok=True)
            raise RuntimeError("Güncelleme dosyasının SHA-256 bütünlük doğrulaması başarısız oldu!")

    tmp.replace(target)
    return target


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
