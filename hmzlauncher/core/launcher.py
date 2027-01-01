"""Minecraft launch orchestration for HMZLauncher."""

from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path
from typing import Callable

import minecraft_launcher_lib as mll

from hmzlauncher import APP_NAME, APP_VERSION
from hmzlauncher.core.accounts import Account, AccountManager
from hmzlauncher.core.auth import (
    ensure_authlib_injector,
    refresh_elyby_account,
    refresh_microsoft_account,
)
from hmzlauncher.core.config import LauncherConfig
from hmzlauncher.core.versions import install_optifine_version


def build_launch_options(
    account: Account,
    config: LauncherConfig,
    log_cb: Callable[[str], None] | None = None,
) -> mll.types.MinecraftOptions:
    """Build minecraft_launcher_lib options dict for the given account and settings."""
    jvm_args: list[str] = [
        f"-Xmx{config.ram_mb}M",
        f"-Xms{min(1024, config.ram_mb)}M",
    ]

    if config.jvm_arguments.strip():
        try:
            jvm_args.extend(shlex.split(config.jvm_arguments.strip()))
        except ValueError:
            jvm_args.extend(config.jvm_arguments.strip().split())

    if account.account_type == "elyby":
        try:
            if log_cb:
                log_cb("[HMZLauncher] Ely.by kostüm sistemi için authlib-injector hazırlanıyor...")
            injector_jar = ensure_authlib_injector()
            jvm_args.append(f"-javaagent:{injector_jar}=ely.by")
        except Exception as exc:
            if log_cb:
                log_cb(f"[HMZLauncher] Uyarı: authlib-injector indirilemedi ({exc}). Kostümler görünmeyebilir.")

    options: mll.types.MinecraftOptions = {
        "username": account.username,
        "uuid": account.uuid,
        "token": account.access_token or "0",
        "jvmArguments": jvm_args,
        "launcherName": APP_NAME,
        "launcherVersion": APP_VERSION,
    }

    if config.java_path.strip() and Path(config.java_path.strip()).exists():
        options["executablePath"] = config.java_path.strip()

    if config.fullscreen:
        options["fullscreen"] = True
    else:
        options["customResolution"] = True
        options["resolutionWidth"] = str(config.resolution_width)
        options["resolutionHeight"] = str(config.resolution_height)

    return options


_SENSITIVE_FLAGS = {
    "--accesstoken",
    "--clientid",
    "--xuid",
    "--token",
    "--refreshtoken",
    "--session",
}
_SENSITIVE_JVM_PROP_RE = re.compile(r"^-D([^=]+)=(.*)$", re.IGNORECASE)
_BEARER_INLINE_RE = re.compile(r"(?i)\bBearer\s+\S+")


def redact_command_for_log(command: list[str]) -> str:
    """Format launch command for Developer Console while redacting sensitive tokens."""
    redacted: list[str] = []
    hide_next = False
    for arg in command:
        if hide_next:
            redacted.append("***")
            hide_next = False
            continue
        lower = arg.lower()
        if lower == "bearer":
            redacted.append("Bearer")
            hide_next = True
            continue
        if lower in _SENSITIVE_FLAGS:
            redacted.append(arg)
            hide_next = True
            continue
        if arg.startswith("--") and "=" in arg:
            flag_part, _, _ = arg.partition("=")
            if flag_part.lower() in _SENSITIVE_FLAGS:
                redacted.append(f"{flag_part}=***")
                continue
        jvm_match = _SENSITIVE_JVM_PROP_RE.match(arg)
        if jvm_match:
            prop_name = jvm_match.group(1)
            prop_lower = prop_name.lower()
            if any(k in prop_lower for k in ("password", "token", "secret", "apikey", "api_key")):
                redacted.append(f"-D{prop_name}=***")
                continue
        redacted.append(_BEARER_INLINE_RE.sub("Bearer ***", arg))
    return " ".join(redacted)


def prepare_and_build_command(
    version_id: str,
    account: Account,
    config: LauncherConfig,
    set_status: Callable[[str], None] | None = None,
    set_progress: Callable[[int], None] | None = None,
    set_max: Callable[[int], None] | None = None,
    log_cb: Callable[[str], None] | None = None,
) -> list[str]:
    """Ensure the selected version is installed, refresh token if needed, and return the launch command."""
    game_dir = config.game_directory
    Path(game_dir).mkdir(parents=True, exist_ok=True)

    if log_cb:
        log_cb(f"[Ayar] Oyun klasörü: {game_dir}")
        log_cb(f"[Ayar] Bellek (RAM): {config.ram_mb} MB | Çözünürlük: {'Tam Ekran' if config.fullscreen else f'{config.resolution_width}x{config.resolution_height}'}")
        log_cb(f"[Ayar] Java: {config.java_path or 'Otomatik Algıla'}")
        if config.jvm_arguments.strip():
            log_cb(f"[Ayar] Ek JVM Argümanları: {config.jvm_arguments.strip()}")

    # Refresh Ely.by OAuth2 token if applicable
    if account.account_type == "elyby" and account.refresh_token:
        if set_status:
            set_status("Ely.by oturumu yenileniyor...")
        if log_cb:
            log_cb("[Auth] Ely.by OAuth2 oturumu yenileniyor...")
        refresh_elyby_account(account)
        try:
            AccountManager().add_or_update(account)
        except Exception:
            pass

    # Refresh Microsoft token if applicable
    if account.account_type == "microsoft" and account.refresh_token:
        if set_status:
            set_status("Microsoft oturumu yenileniyor...")
        if log_cb:
            log_cb("[Auth] Microsoft OAuth2 oturumu yenileniyor...")
        refresh_microsoft_account(account, config.ms_client_id)
        try:
            AccountManager().add_or_update(account)
        except Exception:
            pass

    def _wrapped_status(msg: str) -> None:
        if set_status:
            set_status(msg)
        if log_cb:
            log_cb(f"[Kurulum] {msg}")

    # If user picked a virtual 'OptiFine <mc_ver>' entry directly, install OptiFine first
    if version_id.startswith("OptiFine "):
        mc_ver = version_id.replace("OptiFine ", "", 1).strip()
        if log_cb:
            log_cb(f"[OptiFine] Sürüm kuruluyor: {mc_ver}")
        version_id = install_optifine_version(
            mc_ver,
            game_dir,
            java_path=config.java_path or None,
            set_status=_wrapped_status,
            set_progress=set_progress,
            set_max=set_max,
        )
        if log_cb:
            log_cb(f"[OptiFine] Kurulan sürüm ID: {version_id}")

    # Check if installed; if not, install vanilla version automatically
    installed_ids = {v["id"] for v in mll.utils.get_installed_versions(game_dir)}
    if version_id not in installed_ids:
        if log_cb:
            log_cb(f"[Kurulum] Sürüm yüklü değil, indiriliyor: {version_id}")
        callback: mll.types.CallbackDict = {"setStatus": _wrapped_status}
        if set_progress:
            callback["setProgress"] = set_progress
        if set_max:
            callback["setMax"] = set_max
        mll.install.install_minecraft_version(version_id, game_dir, callback=callback)
    elif log_cb:
        log_cb(f"[Sürüm] Kurulu sürüm doğrulandı: {version_id}")

    if set_status:
        set_status("Başlatma komutu hazırlanıyor...")

    options = build_launch_options(account, config, log_cb=log_cb)
    command = mll.command.get_minecraft_command(version_id, game_dir, options)
    if log_cb:
        log_cb(f"[Java] Çalıştırılacak ikili: {command[0]}")
        log_cb(f"[Komut] {redact_command_for_log(command)}")
    return command


def spawn_minecraft_process(command: list[str], cwd: str) -> subprocess.Popen[str]:
    """Spawn the Minecraft JVM process with piped stdout/stderr."""
    creationflags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        creationflags = subprocess.CREATE_NO_WINDOW
    return subprocess.Popen(
        command,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )
