"""Background QThread workers for non-blocking launcher operations."""

from __future__ import annotations

import traceback

import minecraft_launcher_lib as mll
from PyQt6.QtCore import QThread, pyqtSignal

from hmzlauncher.core.accounts import Account
from hmzlauncher.core.auth import (
    AuthError,
    ElyByOAuthSession,
    MicrosoftLoginSession,
    TwoFactorRequiredError,
    authenticate_elyby,
)
from hmzlauncher.core.config import LauncherConfig
from hmzlauncher.core.launcher import prepare_and_build_command, spawn_minecraft_process
from hmzlauncher.core.patch_notes import (
    fetch_mojang_v2_patch_index,
    fetch_patch_note_detail,
)
from hmzlauncher.core.updater import (
    UpdateInfo,
    check_for_updates,
    download_update_installer,
)
from hmzlauncher.core.versions import (
    VersionEntry,
    get_all_versions,
    get_mod_loader_mc_versions,
    install_modded_version,
    install_vanilla_version,
    perform_modded_version_update,
)


class VersionListWorker(QThread):
    finished_versions = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, game_dir: str) -> None:
        super().__init__()
        self.game_dir = game_dir

    def run(self) -> None:
        try:
            versions: list[VersionEntry] = get_all_versions(self.game_dir)
            self.finished_versions.emit(versions)
        except Exception as exc:
            self.failed.emit(str(exc))


class MinecraftFeedWorker(QThread):
    """Fetches official Minecraft.net news and Mojang v2 Java Edition patch notes index."""

    loaded = pyqtSignal(list, dict)  # news_entries, v2_patch_index
    failed = pyqtSignal(str)

    def run(self) -> None:
        news_entries: list[dict] = []
        v2_index: dict[str, dict] = {}
        errors: list[str] = []
        try:
            news_data = mll.news.get_minecraft_news()
            news_entries = list(news_data.get("entries", []))[:20]
        except Exception as exc:
            errors.append(f"Haberler: {exc}")
        try:
            v2_index = fetch_mojang_v2_patch_index()
        except Exception as exc:
            errors.append(f"Sürüm notları: {exc}")

        if not news_entries and not v2_index and errors:
            self.failed.emit(" | ".join(errors))
        else:
            self.loaded.emit(news_entries, v2_index)


class PatchNoteDetailWorker(QThread):
    """Loads full HTML patch notes for any chosen Minecraft version (Mojang v2 or Wiki archive)."""

    loaded = pyqtSignal(str, str, str, str)  # version_id, title, subtitle, html
    failed = pyqtSignal(str, str)            # version_id, error

    def __init__(self, version_id: str, version_type: str, v2_index: dict[str, dict]) -> None:
        super().__init__()
        self.version_id = version_id
        self.version_type = version_type
        self.v2_index = v2_index

    def run(self) -> None:
        try:
            title, subtitle, html = fetch_patch_note_detail(
                self.version_id, self.version_type, self.v2_index
            )
            self.loaded.emit(self.version_id, title, subtitle, html)
        except Exception as exc:
            self.failed.emit(self.version_id, str(exc))


class CheckUpdateWorker(QThread):
    """Checks GitHub Releases for a newer HMZLauncher version."""

    checked = pyqtSignal(object, str, bool)  # UpdateInfo | None, status_msg, silent

    def __init__(self, silent: bool = False) -> None:
        super().__init__()
        self.silent = silent

    def run(self) -> None:
        info, msg = check_for_updates()
        self.checked.emit(info, msg, self.silent)


class DownloadUpdateWorker(QThread):
    """Downloads the Windows Setup EXE for a new HMZLauncher release."""

    progress_changed = pyqtSignal(int, int)
    finished_download = pyqtSignal(str)  # path
    failed = pyqtSignal(str)

    def __init__(self, info: UpdateInfo) -> None:
        super().__init__()
        self.info = info

    def run(self) -> None:
        try:
            path = download_update_installer(
                self.info,
                progress_cb=lambda cur, tot: self.progress_changed.emit(cur, tot),
            )
            self.finished_download.emit(str(path))
        except Exception as exc:
            self.failed.emit(str(exc))


class ModLoaderVersionsWorker(QThread):
    loaded = pyqtSignal(str, list)
    failed = pyqtSignal(str)

    def __init__(self, loader_id: str, stable_only: bool = True) -> None:
        super().__init__()
        self.loader_id = loader_id
        self.stable_only = stable_only

    def run(self) -> None:
        try:
            mc_versions = get_mod_loader_mc_versions(self.loader_id, stable_only=self.stable_only)
            self.loaded.emit(self.loader_id, mc_versions)
        except Exception as exc:
            self.failed.emit(str(exc))


class InstallVersionWorker(QThread):
    status_changed = pyqtSignal(str)
    progress_changed = pyqtSignal(int, int)  # current, maximum
    log_line = pyqtSignal(str)
    finished_install = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(
        self,
        game_dir: str,
        version_id: str,
        loader_id: str = "",
        java_path: str = "",
    ) -> None:
        super().__init__()
        self.game_dir = game_dir
        self.version_id = version_id
        self.loader_id = loader_id
        self.java_path = java_path
        self._max_val = 100
        self._last_pct = -1

    def _on_status(self, text: str) -> None:
        self.status_changed.emit(text)
        self.log_line.emit(f"[Kurulum] {text}")

    def _on_max(self, val: int) -> None:
        self._max_val = max(1, int(val))
        self._last_pct = -1
        self.progress_changed.emit(0, self._max_val)

    def _on_progress(self, val: int) -> None:
        cur = int(val)
        self.progress_changed.emit(cur, self._max_val)
        pct = int((cur / self._max_val) * 100)
        if pct >= self._last_pct + 20 or pct == 100:
            self._last_pct = pct
            self.log_line.emit(f"[İlerleme] %{min(100, pct)} ({cur}/{self._max_val})")

    def run(self) -> None:
        try:
            self.log_line.emit(
                f"[Kurulum] Başlatılıyor -> Yükleyici: {self.loader_id or 'Vanilla'} | Sürüm: {self.version_id} | Klasör: {self.game_dir}"
            )
            if self.loader_id:
                installed_id = install_modded_version(
                    self.loader_id,
                    self.version_id,
                    self.game_dir,
                    java_path=self.java_path or None,
                    set_status=self._on_status,
                    set_progress=self._on_progress,
                    set_max=self._on_max,
                )
            else:
                installed_id = install_vanilla_version(
                    self.version_id,
                    self.game_dir,
                    set_status=self._on_status,
                    set_progress=self._on_progress,
                    set_max=self._on_max,
                )
            self.log_line.emit(f"[Kurulum] Başarıyla tamamlandı -> Sürüm ID: {installed_id}")
            self.finished_install.emit(installed_id)
        except Exception as exc:
            self.log_line.emit(f"[HATA] Kurulum başarısız: {exc}")
            self.log_line.emit(traceback.format_exc().rstrip())
            self.failed.emit(str(exc))


class UpdateModdedWorker(QThread):
    status_changed = pyqtSignal(str)
    progress_changed = pyqtSignal(int, int)
    log_line = pyqtSignal(str)
    finished_update = pyqtSignal(str, str, bool)  # new_id, old_id, removed_old
    already_up_to_date = pyqtSignal(str, str)  # current_version_id, message
    failed = pyqtSignal(str)

    def __init__(
        self,
        game_dir: str,
        old_version_id: str,
        target_mc_version: str,
        java_path: str = "",
    ) -> None:
        super().__init__()
        self.game_dir = game_dir
        self.old_version_id = old_version_id
        self.target_mc_version = target_mc_version
        self.java_path = java_path
        self._max_val = 100
        self._last_pct = -1

    def _on_status(self, text: str) -> None:
        self.status_changed.emit(text)
        self.log_line.emit(f"[Güncelleme] {text}")

    def _on_max(self, val: int) -> None:
        self._max_val = max(1, int(val))
        self._last_pct = -1
        self.progress_changed.emit(0, self._max_val)

    def _on_progress(self, val: int) -> None:
        cur = int(val)
        self.progress_changed.emit(cur, self._max_val)
        pct = int((cur / self._max_val) * 100)
        if pct >= self._last_pct + 20 or pct == 100:
            self._last_pct = pct
            self.log_line.emit(f"[İlerleme] %{min(100, pct)} ({cur}/{self._max_val})")

    def run(self) -> None:
        try:
            self.log_line.emit(
                f"[Güncelleme] Başlatılıyor -> Eski: {self.old_version_id} | Hedef MC: {self.target_mc_version}"
            )
            outcome = perform_modded_version_update(
                old_version_id=self.old_version_id,
                target_mc_version=self.target_mc_version,
                game_dir=self.game_dir,
                java_path=self.java_path or None,
                set_status=self._on_status,
                set_progress=self._on_progress,
                set_max=self._on_max,
            )
            if outcome.updated:
                if outcome.removed_old:
                    self.log_line.emit(f"[Güncelleme] Eski sürüm kaldırıldı: {outcome.old_version_id}")
                self.log_line.emit(f"[Güncelleme] Yeni sürüm hazır: {outcome.version_id}")
                self.finished_update.emit(outcome.version_id, outcome.old_version_id, outcome.removed_old)
            else:
                self.log_line.emit(f"[Güncelleme] Zaten güncel: {outcome.version_id}")
                self.already_up_to_date.emit(outcome.version_id, outcome.message)
        except Exception as exc:
            self.log_line.emit(f"[HATA] Modlu sürüm güncellenemedi: {exc}")
            self.log_line.emit(traceback.format_exc().rstrip())
            self.failed.emit(str(exc))


class LaunchGameWorker(QThread):
    status_changed = pyqtSignal(str)
    progress_changed = pyqtSignal(int, int)
    log_line = pyqtSignal(str)
    game_started = pyqtSignal()
    game_exited = pyqtSignal(int)
    failed = pyqtSignal(str)

    def __init__(self, version_id: str, account: Account, config: LauncherConfig) -> None:
        super().__init__()
        self.version_id = version_id
        self.account = account
        self.config = config
        self._max_val = 100

    def _on_status(self, text: str) -> None:
        self.status_changed.emit(text)

    def _on_max(self, val: int) -> None:
        self._max_val = max(1, int(val))
        self.progress_changed.emit(0, self._max_val)

    def _on_progress(self, val: int) -> None:
        self.progress_changed.emit(int(val), self._max_val)

    def run(self) -> None:
        try:
            self.log_line.emit(
                f"[HMZLauncher] Başlatılıyor -> Sürüm: {self.version_id} | Hesap: {self.account.username} ({self.account.type_label})"
            )
            cmd = prepare_and_build_command(
                self.version_id,
                self.account,
                self.config,
                set_status=self._on_status,
                set_progress=self._on_progress,
                set_max=self._on_max,
                log_cb=self.log_line.emit,
            )
            self.status_changed.emit("Minecraft başlatılıyor...")
            self.log_line.emit(f"[HMZLauncher] Komut hazırlandı ({len(cmd)} argüman).")

            proc = spawn_minecraft_process(cmd, cwd=self.config.game_directory)
            self.game_started.emit()
            self.status_changed.emit(f"Oyun çalışıyor ({self.version_id})")

            if proc.stdout is not None:
                for line in proc.stdout:
                    self.log_line.emit(line.rstrip("\r\n"))

            code = proc.wait()
            self.log_line.emit(f"[HMZLauncher] Oyun süreci sonlandı (çıkış kodu: {code}).")
            self.game_exited.emit(code)
        except Exception as exc:
            self.log_line.emit(f"[HATA] Başlatma hatası: {exc}")
            self.log_line.emit(traceback.format_exc().rstrip())
            self.failed.emit(str(exc))


class ElyByLoginWorker(QThread):
    succeeded = pyqtSignal(object)  # Account
    two_factor_required = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, login: str, password: str, totp: str = "") -> None:
        super().__init__()
        self.login = login
        self.password = password
        self.totp = totp

    def run(self) -> None:
        try:
            acc = authenticate_elyby(self.login, self.password, self.totp)
            self.succeeded.emit(acc)
        except TwoFactorRequiredError as exc:
            self.two_factor_required.emit(str(exc))
        except AuthError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Beklenmeyen hata: {exc}")


class ElyByOAuthWorker(QThread):
    succeeded = pyqtSignal(object)  # Account
    failed = pyqtSignal(str)

    def __init__(self, session: ElyByOAuthSession) -> None:
        super().__init__()
        self.session = session

    def run(self) -> None:
        try:
            acc = self.session.wait_and_complete(timeout=180.0)
            self.succeeded.emit(acc)
        except AuthError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Ely.by OAuth hatası: {exc}")


class MicrosoftLoginWorker(QThread):
    succeeded = pyqtSignal(object)  # Account
    failed = pyqtSignal(str)

    def __init__(self, session: MicrosoftLoginSession) -> None:
        super().__init__()
        self.session = session

    def run(self) -> None:
        try:
            callback_url = self.session.wait_for_callback(timeout=180.0)
            acc = self.session.complete_from_url(callback_url)
            self.succeeded.emit(acc)
        except AuthError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Microsoft giriş hatası: {exc}")
