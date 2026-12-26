"""HMZLauncher Custom Windows Setup Wizard (PyQt6, Legacy Smoked-Glass + HMZ Purple Theme)."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import winreg
import zipfile
from pathlib import Path

from PyQt6.QtCore import QSize, QThread, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

APP_NAME = "HMZLauncher"
APP_VERSION = "NT v5.1-alpha (Build A113)"
APP_VERSION_SHORT = "NT-5.1-alpha-A113"
APP_PUBLISHER = "HMZ Studios"
APP_URL = "https://hmzstudios98.github.io/HMZLauncher/"
APP_EXE_NAME = "HMZLauncher.exe"
UNINSTALL_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\HMZLauncher"


def get_bundle_dir() -> Path:
    """Return directory containing bundled assets/payload (PyInstaller _MEIPASS or repo root)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def get_asset(name: str) -> Path:
    base = get_bundle_dir()
    for candidate in (base / "assets" / name, base / "hmzlauncher" / "assets" / name):
        if candidate.exists():
            return candidate
    return base / "assets" / name


def get_payload_zip() -> Path:
    base = get_bundle_dir()
    for candidate in (base / "payload.zip", base / "build" / "payload.zip"):
        if candidate.exists():
            return candidate
    return base / "payload.zip"


def get_default_install_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / APP_NAME
    return Path.home() / APP_NAME


def is_admin() -> bool:
    """Return True if the current process has Windows Administrator privileges."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def needs_elevation(target_dir: Path) -> bool:
    """Test whether writing to target_dir requires Administrator privileges."""
    probe_parent = target_dir
    while not probe_parent.exists() and probe_parent.parent != probe_parent:
        probe_parent = probe_parent.parent
    try:
        test_file = probe_parent / ".hmz_setup_perm_test"
        test_file.write_text("ok", encoding="utf-8")
        test_file.unlink(missing_ok=True)
        return False
    except PermissionError:
        return True
    except OSError:
        return True


def relaunch_as_admin(install_dir: Path, use_appdata_mc: bool) -> bool:
    """Relaunch the setup wizard with Windows UAC elevation, preserving chosen options."""
    args_list: list[str] = []
    if getattr(sys, "frozen", False):
        executable = sys.executable
    else:
        executable = sys.executable
        args_list.append(f'"{Path(__file__).resolve()}"')

    args_list.append(f'--install-dir "{install_dir}"')
    if use_appdata_mc:
        args_list.append("--appdata-mc")

    params = " ".join(args_list)
    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", executable, params, None, 1)
    return int(ret) > 32


def _grant_users_write_access(folder: Path) -> None:
    """Grant standard Windows Users (*S-1-5-32-545) Modify access on folder (for Program Files installs)."""
    if not is_admin():
        return
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        ["icacls", str(folder), "/grant", "*S-1-5-32-545:(OI)(CI)M", "/T", "/Q"],
        check=False,
        creationflags=creationflags,
    )


def _create_shortcut(shortcut_path: Path, target_path: Path, working_dir: Path, icon_path: Path, desc: str) -> None:
    """Create a Windows .lnk shortcut using PowerShell WScript.Shell without extra dependencies."""
    shortcut_path.parent.mkdir(parents=True, exist_ok=True)
    ps_script = (
        f"$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{str(shortcut_path).replace(chr(39), chr(39)*2)}'); "
        f"$s.TargetPath = '{str(target_path).replace(chr(39), chr(39)*2)}'; "
        f"$s.WorkingDirectory = '{str(working_dir).replace(chr(39), chr(39)*2)}'; "
        f"$s.Description = '{desc.replace(chr(39), chr(39)*2)}'; "
        f"if (Test-Path '{str(icon_path).replace(chr(39), chr(39)*2)}') {{ "
        f"$s.IconLocation = '{str(icon_path).replace(chr(39), chr(39)*2)},0' }}; "
        f"$s.Save()"
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        check=False,
        creationflags=creationflags,
    )


def _write_uninstaller_and_registry(install_dir: Path, icon_path: Path) -> None:
    """Create a clean uninstall.bat and register HMZLauncher in Windows Apps & Features (HKCU)."""
    uninstall_bat = install_dir / "uninstall.bat"
    desktop_lnk = Path.home() / "Desktop" / f"{APP_NAME}.lnk"
    start_menu_dir = Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_NAME

    bat_content = f"""@echo off
title {APP_NAME} Kaldirici
echo {APP_NAME} kaldiriliyor...
taskkill /F /IM {APP_EXE_NAME} >nul 2>&1
timeout /t 1 /nobreak >nul
del /F /Q "{desktop_lnk}" >nul 2>&1
rmdir /S /Q "{start_menu_dir}" >nul 2>&1
reg delete "HKCU\\{UNINSTALL_REG_KEY}" /f >nul 2>&1
echo Uygulama dosyalari temizleniyor...
start /B cmd /c "timeout /t 2 /nobreak >nul & rmdir /S /Q "{install_dir}""
exit
"""
    uninstall_bat.write_text(bat_content, encoding="utf-8")

    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
            winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, APP_PUBLISHER)
            winreg.SetValueEx(key, "URLInfoAbout", 0, winreg.REG_SZ, APP_URL)
            winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
            winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(icon_path))
            winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'cmd.exe /c "{uninstall_bat}"')
            winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
    except Exception:
        pass


class InstallWorker(QThread):
    status_changed = pyqtSignal(str)
    progress_changed = pyqtSignal(int, int)
    finished_ok = pyqtSignal(str)  # exe_path
    failed = pyqtSignal(str)

    def __init__(
        self,
        install_dir: Path,
        game_dir: Path,
        create_desktop: bool,
        create_start_menu: bool,
    ) -> None:
        super().__init__()
        self.install_dir = install_dir
        self.game_dir = game_dir
        self.create_desktop = create_desktop
        self.create_start_menu = create_start_menu

    def run(self) -> None:
        try:
            payload = get_payload_zip()
            if not payload.exists():
                raise RuntimeError(
                    "Kurulum paketi (payload.zip) bulunamadı.\n"
                    "Önce '.\\build_setup.ps1' betiğini çalıştırarak Setup paketini derleyin."
                )

            self.status_changed.emit("Kurulum klasörü hazırlanıyor...")
            self.install_dir.mkdir(parents=True, exist_ok=True)
            data_dir = self.install_dir / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            self.game_dir.mkdir(parents=True, exist_ok=True)
            if is_admin():
                _grant_users_write_access(data_dir)
                _grant_users_write_access(self.game_dir)

            # Extract payload safely (prevent Zip Slip)
            install_root = self.install_dir.resolve()
            with zipfile.ZipFile(payload, "r") as zf:
                members = zf.infolist()
                total = max(1, len(members))
                self.progress_changed.emit(0, total)

                for idx, member in enumerate(members, start=1):
                    target = (install_root / member.filename).resolve()
                    if not str(target).startswith(str(install_root)):
                        raise RuntimeError(f"Güvenlik hatası: geçersiz arşiv yolu ({member.filename})")
                    if member.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(member, "r") as src, target.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
                    if idx == 1 or idx % 8 == 0 or idx == total:
                        self.status_changed.emit(f"Çıkarılıyor: {Path(member.filename).name}")
                        self.progress_changed.emit(idx, total)

            # Ensure launcher_profiles.json & initial config.json
            self.status_changed.emit("Minecraft klasörü ve başlangıç ayarları yazılıyor...")
            profiles_path = self.game_dir / "launcher_profiles.json"
            if not profiles_path.exists():
                profiles_path.write_text(json.dumps({"profiles": {}, "version": 3}, indent=2), encoding="utf-8")

            config_path = data_dir / "config.json"
            if not config_path.exists():
                config_path.write_text(
                    json.dumps(
                        {
                            "game_directory": str(self.game_dir),
                            "config_version": 3,
                            "show_releases": True,
                            "show_snapshots": True,
                            "show_old_beta": True,
                            "show_old_alpha": True,
                            "show_optifine": True,
                            "background_mode": "legacy",
                            "show_notices": True,
                            "auto_check_updates": True,
                        },
                        indent=2,
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )

            exe_path = self.install_dir / APP_EXE_NAME
            icon_path = self.install_dir / "logo.ico"
            bundled_ico = get_asset("logo.ico")
            if bundled_ico.exists():
                shutil.copy2(bundled_ico, icon_path)

            if self.create_desktop:
                self.status_changed.emit("Masaüstü kısayolu oluşturuluyor...")
                desktop_lnk = Path.home() / "Desktop" / f"{APP_NAME}.lnk"
                _create_shortcut(desktop_lnk, exe_path, self.install_dir, icon_path, f"{APP_NAME} {APP_VERSION}")

            if self.create_start_menu:
                self.status_changed.emit("Başlat Menüsü kısayolu oluşturuluyor...")
                start_dir = (
                    Path(os.environ.get("APPDATA", str(Path.home())))
                    / "Microsoft"
                    / "Windows"
                    / "Start Menu"
                    / "Programs"
                    / APP_NAME
                )
                _create_shortcut(
                    start_dir / f"{APP_NAME}.lnk", exe_path, self.install_dir, icon_path, f"{APP_NAME} {APP_VERSION}"
                )

            self.status_changed.emit("Windows kaldırma kaydı oluşturuluyor...")
            _write_uninstaller_and_registry(self.install_dir, icon_path)

            self.status_changed.emit("Kurulum tamamlandı!")
            self.finished_ok.emit(str(exe_path))
        except Exception as exc:
            self.failed.emit(str(exc))


SETUP_STYLESHEET = """
QMainWindow, QDialog, QMessageBox {
    background-color: #23272a;
    color: #e6eaee;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
QWidget { color: #e6eaee; font-family: "Segoe UI", sans-serif; }
QLabel { background: transparent; }
QFrame#WizardCard {
    background-color: rgba(43, 47, 51, 0.88);
    border: 1px solid rgba(132, 138, 144, 0.45);
    border-radius: 5px;
}
QLabel#TitleLbl { font-size: 20px; font-weight: 800; color: #ffffff; }
QLabel#BadgeLbl {
    background-color: rgba(156, 39, 176, 0.35);
    color: #f3e8ff;
    border: 1px solid rgba(192, 132, 252, 0.65);
    border-radius: 3px;
    padding: 2px 8px;
    font-size: 10.5px;
    font-weight: 700;
}
QLabel#MutedLbl { color: #b6bec6; font-size: 12px; }
QLineEdit {
    background-color: rgba(31, 34, 38, 0.94);
    color: #f0f3f6;
    border: 1px solid rgba(128, 134, 140, 0.62);
    border-radius: 3px;
    padding: 7px 10px;
}
QLineEdit:focus { border-color: #c084fc; }
QPushButton#NextBtn {
    background-color: #368f48;
    color: #ffffff;
    border: 1px solid #52b365;
    border-radius: 3px;
    padding: 8px 22px;
    font-weight: 700;
    font-size: 13.5px;
}
QPushButton#NextBtn:hover { background-color: #3fa353; }
QPushButton#NextBtn:disabled { background-color: #4a4e52; border-color: #6c7074; color: #9aa0a6; }
QPushButton#SecBtn {
    background-color: rgba(78, 82, 86, 0.90);
    color: #eef1f4;
    border: 1px solid rgba(136, 142, 148, 0.62);
    border-radius: 3px;
    padding: 8px 16px;
    font-weight: 600;
}
QPushButton#SecBtn:hover { background-color: rgba(98, 103, 108, 0.96); }
QCheckBox, QRadioButton { background: transparent; spacing: 8px; color: #e2e6ea; }
QProgressBar {
    background-color: rgba(26, 29, 32, 0.94);
    border: 1px solid rgba(118, 124, 130, 0.5);
    border-radius: 3px;
    height: 12px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk { background-color: #9c27b0; border-radius: 2px; }
"""


class PanoramaBg(QWidget):
    def __init__(self, img_path: Path) -> None:
        super().__init__()
        self._pm = QPixmap(str(img_path)) if img_path.exists() else QPixmap()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1e2b33"))
        if not self._pm.isNull():
            scaled = self._pm.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.drawPixmap((self.width() - scaled.width()) // 2, (self.height() - scaled.height()) // 2, scaled)
            p.fillRect(self.rect(), QColor(12, 16, 20, 80))
        p.end()


class SetupWindow(QMainWindow):
    def __init__(self, initial_install_dir: str = "", initial_appdata_mc: bool = False) -> None:
        super().__init__()
        admin_tag = " [Yönetici]" if is_admin() else ""
        self.setWindowTitle(f"{APP_NAME} Kurulum Sihirbazı — {APP_VERSION}{admin_tag}")
        ico = get_asset("logo.png")
        if ico.exists():
            self.setWindowIcon(QIcon(str(ico)))
        self.setFixedSize(640, 440)

        self._initial_install_dir = initial_install_dir
        self._initial_appdata_mc = initial_appdata_mc
        self._worker: InstallWorker | None = None
        self._installed_exe: str = ""

        bg = PanoramaBg(get_asset("legacy_bg.png"))
        self.setCentralWidget(bg)
        root = QVBoxLayout(bg)
        root.setContentsMargins(24, 22, 24, 22)

        card = QFrame()
        card.setObjectName("WizardCard")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(24, 22, 24, 20)
        c_layout.setSpacing(14)

        # Header
        head = QHBoxLayout()
        head.setSpacing(12)
        logo_pm = QPixmap(str(get_asset("logo.png")))
        if not logo_pm.isNull():
            lbl = QLabel()
            lbl.setPixmap(logo_pm.scaled(46, 46, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            lbl.setFixedSize(46, 46)
            head.addWidget(lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        t_row = QHBoxLayout()
        t_row.setSpacing(8)
        t_lbl = QLabel(f"{APP_NAME} Kurulumu")
        t_lbl.setObjectName("TitleLbl")
        t_row.addWidget(t_lbl)
        b_lbl = QLabel(APP_VERSION)
        b_lbl.setObjectName("BadgeLbl")
        b_lbl.setFixedHeight(20)
        t_row.addWidget(b_lbl)
        t_row.addStretch()
        title_col.addLayout(t_row)

        sub = QLabel(f"{APP_PUBLISHER} • Minecraft Başlatıcısı")
        sub.setObjectName("MutedLbl")
        title_col.addWidget(sub)
        head.addLayout(title_col, 1)
        c_layout.addLayout(head)

        # Wizard Pages
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_welcome_page())    # 0
        self.stack.addWidget(self._build_options_page())    # 1
        self.stack.addWidget(self._build_progress_page())   # 2
        self.stack.addWidget(self._build_done_page())       # 3
        c_layout.addWidget(self.stack, 1)

        # Footer buttons
        foot = QHBoxLayout()
        self.back_btn = QPushButton("← Geri")
        self.back_btn.setObjectName("SecBtn")
        self.back_btn.clicked.connect(self._on_back)
        foot.addWidget(self.back_btn)

        foot.addStretch()

        self.cancel_btn = QPushButton("İptal")
        self.cancel_btn.setObjectName("SecBtn")
        self.cancel_btn.clicked.connect(self.close)
        foot.addWidget(self.cancel_btn)

        self.next_btn = QPushButton("İleri →")
        self.next_btn.setObjectName("NextBtn")
        self.next_btn.clicked.connect(self._on_next)
        foot.addWidget(self.next_btn)
        c_layout.addLayout(foot)

        root.addWidget(card)
        if self._initial_install_dir:
            self.install_dir_input.setText(self._initial_install_dir)
            if self._initial_appdata_mc:
                self.rb_appdata_mc.setChecked(True)
            self.stack.setCurrentIndex(1)
        self._sync_nav()

    def _build_welcome_page(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 8, 0, 0)
        l.setSpacing(10)

        p1 = QLabel(
            f"<b>{APP_NAME} {APP_VERSION}</b> kurulum sihirbazına hoş geldiniz!"
        )
        p1.setWordWrap(True)
        p1.setStyleSheet("font-size: 14px;")
        l.addWidget(p1)

        p2 = QLabel(
            "Bu sihirbaz HMZLauncher'ı bilgisayarınıza kuracak; Vanilla, Snapshot, Old Beta, Old Alpha, "
            "OptiFine ve modlu (Fabric, Forge, NeoForge, Quilt) Minecraft sürümleri için hazır hale getirecektir."
        )
        p2.setWordWrap(True)
        p2.setObjectName("MutedLbl")
        l.addWidget(p2)

        p3 = QLabel(
            "• Yönetici izni gerektirmez (kullanıcı klasörüne temiz kurulum)\n"
            "• Minecraft sürümleri doğrudan Launcher klasörünün içine kurulur\n"
            "• Ely.by OAuth2 (PKCE), Microsoft ve Bedava (şifresiz) giriş desteği"
        )
        p3.setStyleSheet("color: #d8dee4; line-height: 1.6;")
        l.addWidget(p3)
        l.addStretch()
        return w

    def _build_options_page(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 4, 0, 0)
        l.setSpacing(10)

        l.addWidget(QLabel("Kurulum Klasörü"))
        dir_row = QHBoxLayout()
        self.install_dir_input = QLineEdit(str(get_default_install_dir()))
        dir_row.addWidget(self.install_dir_input, 1)
        browse_btn = QPushButton("Gözat")
        browse_btn.setObjectName("SecBtn")
        browse_btn.clicked.connect(self._browse_dir)
        dir_row.addWidget(browse_btn)
        l.addLayout(dir_row)

        l.addWidget(QLabel("Minecraft Oyun Dosyaları Konumu"))
        self.rb_local_mc = QRadioButton("Launcher klasörünün içi (<kurulum>\\minecraft) — Önerilen")
        self.rb_local_mc.setChecked(True)
        self.rb_appdata_mc = QRadioButton("Standart Minecraft klasörü (%APPDATA%\\.minecraft)")
        l.addWidget(self.rb_local_mc)
        l.addWidget(self.rb_appdata_mc)

        self.chk_desktop = QCheckBox("Masaüstü kısayolu oluştur")
        self.chk_desktop.setChecked(True)
        self.chk_start = QCheckBox("Başlat Menüsü kısayolu oluştur")
        self.chk_start.setChecked(True)
        l.addWidget(self.chk_desktop)
        l.addWidget(self.chk_start)
        l.addStretch()
        return w

    def _build_progress_page(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 20, 0, 0)
        l.setSpacing(12)

        lbl = QLabel("HMZLauncher kuruluyor, lütfen bekleyin...")
        lbl.setStyleSheet("font-size: 14px; font-weight: 700;")
        l.addWidget(lbl)

        self.install_progress = QProgressBar()
        self.install_progress.setRange(0, 100)
        l.addWidget(self.install_progress)

        self.install_status = QLabel("Hazırlanıyor...")
        self.install_status.setObjectName("MutedLbl")
        l.addWidget(self.install_status)
        l.addStretch()
        return w

    def _build_done_page(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 12, 0, 0)
        l.setSpacing(12)

        done_title = QLabel("Kurulum Başarıyla Tamamlandı!")
        done_title.setStyleSheet("font-size: 17px; font-weight: 800; color: #4ade80;")
        l.addWidget(done_title)

        self.done_summary = QLabel("")
        self.done_summary.setWordWrap(True)
        self.done_summary.setObjectName("MutedLbl")
        l.addWidget(self.done_summary)

        self.chk_launch_now = QCheckBox("HMZLauncher'ı şimdi başlat")
        self.chk_launch_now.setChecked(True)
        l.addWidget(self.chk_launch_now)
        l.addStretch()
        return w

    def _browse_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Kurulum Klasörü Seç", self.install_dir_input.text())
        if folder:
            self.install_dir_input.setText(folder)

    def _sync_nav(self) -> None:
        idx = self.stack.currentIndex()
        self.back_btn.setVisible(idx == 1)
        self.cancel_btn.setVisible(idx in (0, 1))
        if idx == 0:
            self.next_btn.setText("İleri →")
            self.next_btn.setEnabled(True)
        elif idx == 1:
            self.next_btn.setText("Kur")
            self.next_btn.setEnabled(True)
        elif idx == 2:
            self.next_btn.setText("Kuruluyor...")
            self.next_btn.setEnabled(False)
        elif idx == 3:
            self.next_btn.setText("Bitir")
            self.next_btn.setEnabled(True)

    def _on_back(self) -> None:
        if self.stack.currentIndex() == 1:
            self.stack.setCurrentIndex(0)
            self._sync_nav()

    def _on_next(self) -> None:
        idx = self.stack.currentIndex()
        if idx == 0:
            self.stack.setCurrentIndex(1)
            self._sync_nav()
        elif idx == 1:
            self._start_install()
        elif idx == 3:
            if self.chk_launch_now.isChecked() and self._installed_exe and Path(self._installed_exe).exists():
                subprocess.Popen([self._installed_exe], cwd=str(Path(self._installed_exe).parent))
            self.close()

    def _start_install(self) -> None:
        install_dir = Path(self.install_dir_input.text().strip() or str(get_default_install_dir()))
        if needs_elevation(install_dir) and not is_admin():
            ans = QMessageBox.question(
                self,
                "Yönetici İzni Gerekiyor",
                f"Seçtiğiniz klasöre yazmak için Yönetici izni gerekiyor:\n{install_dir}\n\n"
                "Kurulum sihirbazı Yönetici (UAC) olarak yeniden başlatılsın mı?",
            )
            if ans == QMessageBox.StandardButton.Yes:
                if relaunch_as_admin(install_dir, self.rb_appdata_mc.isChecked()):
                    self.close()
                else:
                    QMessageBox.warning(self, "İzin İptal Edildi", "Yönetici izni verilmedi. Başka bir klasör seçebilirsiniz.")
            return

        if self.rb_local_mc.isChecked():
            game_dir = install_dir / "minecraft"
        else:
            game_dir = Path(os.environ.get("APPDATA", str(Path.home()))) / ".minecraft"

        self.stack.setCurrentIndex(2)
        self._sync_nav()

        self._worker = InstallWorker(
            install_dir=install_dir,
            game_dir=game_dir,
            create_desktop=self.chk_desktop.isChecked(),
            create_start_menu=self.chk_start.isChecked(),
        )
        self._worker.status_changed.connect(self.install_status.setText)
        self._worker.progress_changed.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, cur: int, tot: int) -> None:
        self.install_progress.setRange(0, max(1, tot))
        self.install_progress.setValue(min(cur, max(1, tot)))

    def _on_done(self, exe_path: str) -> None:
        self._installed_exe = exe_path
        self.done_summary.setText(
            f"{APP_NAME} şu konuma kuruldu:\n{Path(exe_path).parent}\n\n"
            "Kısayollar ve Windows Program Ekle/Kaldır kaydı oluşturuldu."
        )
        self.stack.setCurrentIndex(3)
        self._sync_nav()

    def _on_failed(self, err: str) -> None:
        QMessageBox.critical(self, "Kurulum Hatası", f"Kurulum tamamlanamadı:\n{err}")
        self.stack.setCurrentIndex(1)
        self._sync_nav()


def main() -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--install-dir", default="")
    parser.add_argument("--appdata-mc", action="store_true")
    known, _ = parser.parse_known_args()

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor("#23272a"))
    p.setColor(QPalette.ColorRole.WindowText, QColor("#e6eaee"))
    p.setColor(QPalette.ColorRole.Base, QColor("#1f2225"))
    p.setColor(QPalette.ColorRole.Text, QColor("#e6eaee"))
    p.setColor(QPalette.ColorRole.Button, QColor("#4a4e52"))
    p.setColor(QPalette.ColorRole.ButtonText, QColor("#f0f3f6"))
    app.setPalette(p)
    app.setStyleSheet(SETUP_STYLESHEET)

    win = SetupWindow(initial_install_dir=known.install_dir, initial_appdata_mc=known.appdata_mc)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
