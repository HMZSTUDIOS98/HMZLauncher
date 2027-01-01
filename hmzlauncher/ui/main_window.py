"""Authentic Legacy Launcher main window for HMZLauncher (blurred panorama + right smoked-glass login/account panel + left notices/tools)."""

from __future__ import annotations

import html as html_lib
import os
import webbrowser
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QSize, QThread, QTimer, QUrl, Qt
from PyQt6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QProgressBar,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from hmzlauncher import APP_DISPLAY_VERSION, APP_NAME, APP_TITLE
from hmzlauncher.core.accounts import Account, AccountManager
from hmzlauncher.core.config import LauncherConfig, detect_java_installations
from hmzlauncher.core.updater import UpdateInfo, launch_installer_and_prepare_exit
from hmzlauncher.core.versions import (
    VersionEntry,
    get_installed_version_meta,
    get_supported_mod_loaders,
    remove_installed_version,
)
from hmzlauncher.ui.add_account_dialog import AccountPanelWidget
from hmzlauncher.ui.icons import (
    get_asset_path,
    make_elyby_badge,
    make_icon,
    make_microsoft_badge,
)
from hmzlauncher.ui.mods_panel import ModsPanelWidget
from hmzlauncher.ui.workers import (
    CheckUpdateWorker,
    DownloadUpdateWorker,
    InstallVersionWorker,
    LaunchGameWorker,
    MinecraftFeedWorker,
    ModLoaderVersionsWorker,
    PatchNoteDetailWorker,
    UpdateModdedWorker,
    VersionListWorker,
)

ADD_ACCOUNT_SENTINEL = "__add_account__"
MANAGE_ACCOUNTS_SENTINEL = "__manage_accounts__"
INSTALL_VERSION_SENTINEL = "__install_version__"


class PanoramaCanvas(QWidget):
    """Paints the Legacy blurred Minecraft panorama (or chosen custom wallpaper) across the window."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pixmap = QPixmap()

    def set_background_image(self, path: Path) -> None:
        self._pixmap = QPixmap(str(path)) if path.exists() else QPixmap()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1e2b33"))
        if not self._pixmap.isNull():
            scaled = self._pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            p.drawPixmap(x, y, scaled)
            # Subtle dark atmospheric tint so smoked-glass panels always pop cleanly
            p.fillRect(self.rect(), QColor(12, 16, 20, 58))
        p.end()


class MainWindow(QMainWindow):
    """HMZLauncher main window faithfully built in Legacy Launcher's two-zone smoked-glass layout."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        logo_path = get_asset_path("logo.png")
        if logo_path.exists():
            self.setWindowIcon(QIcon(str(logo_path)))
        self.resize(1000, 600)
        self.setMinimumSize(880, 540)

        self.config = LauncherConfig.load()
        self.account_manager = AccountManager()
        self.all_versions: list[VersionEntry] = []
        self._installed_map: dict[str, bool] = {}

        self._ver_worker: VersionListWorker | None = None
        self._feed_worker: MinecraftFeedWorker | None = None
        self._patch_detail_worker: PatchNoteDetailWorker | None = None
        self._mod_ver_worker: ModLoaderVersionsWorker | None = None
        self._upd_ver_worker: ModLoaderVersionsWorker | None = None
        self._install_worker: InstallVersionWorker | None = None
        self._update_worker: UpdateModdedWorker | None = None
        self._app_update_check_worker: CheckUpdateWorker | None = None
        self._app_update_dl_worker: DownloadUpdateWorker | None = None
        self._launch_worker: LaunchGameWorker | None = None
        self._active_workers: set[QThread] = set()
        self._v2_patch_index: dict[str, dict] = {}
        self._current_patch_ver: str = ""
        self._pending_update_info: UpdateInfo | None = None

        self._patch_search_timer = QTimer(self)
        self._patch_search_timer.setSingleShot(True)
        self._patch_search_timer.setInterval(250)
        self._patch_search_timer.timeout.connect(self._populate_patch_notes_combo)

        self._build_ui()
        self._apply_background_from_config()
        self._refresh_accounts_ui()
        self._load_settings_into_ui()
        self._refresh_versions()
        self._load_mod_loader_mc_versions()
        self._load_minecraft_feeds()
        if self.config.auto_check_updates:
            self._check_launcher_updates(silent=True)

    # ------------------------------------------------------------------
    # UI Construction (Authentic Legacy Launcher Smoked-Glass Layout)
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.canvas = PanoramaCanvas()
        self.setCentralWidget(self.canvas)

        outer = QHBoxLayout(self.canvas)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(18)

        # ==============================================================
        # LEFT ZONE: Notices / Mod Manager / Settings / Console
        # ==============================================================
        left_col = QVBoxLayout()
        left_col.setContentsMargins(0, 0, 0, 0)
        left_col.setSpacing(12)

        # Left Workspace Stack
        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_notices_page())    # 0: Legacy Notices & Filters
        self.pages.addWidget(self._build_versions_page())   # 1: Versions, OptiFine & Mod Loaders
        self.pages.addWidget(self._build_settings_page())   # 2: Minecraft & Launcher Preferences
        self.pages.addWidget(self._build_console_page())    # 3: Developer Console
        left_col.addWidget(self.pages, 1)

        outer.addLayout(left_col, 1)

        # ==============================================================
        # RIGHT ZONE: Iconic Legacy Smoked-Glass Control & Account Panel
        # ==============================================================
        self.right_panel = QFrame()
        self.right_panel.setObjectName("LegacyRightPanel")
        self.right_panel.setFixedWidth(345)

        rp_layout = QVBoxLayout(self.right_panel)
        rp_layout.setContentsMargins(16, 16, 16, 16)
        rp_layout.setSpacing(0)

        self.right_stack = QStackedWidget()
        self.right_stack.addWidget(self._build_right_main_form())  # 0: Main Launch Form

        # 1: In-panel '← Hesap ekle' & '← Hesapları yönet' (identical to Legacy Launcher!)
        self.account_panel = AccountPanelWidget(
            account_manager=self.account_manager,
            ms_client_id=self.config.ms_client_id,
            parent=self.right_panel,
        )
        self.account_panel.account_created.connect(self._on_account_created)
        self.account_panel.ms_client_id_updated.connect(self._on_ms_client_id_updated)
        self.account_panel.accounts_changed.connect(self._on_accounts_changed)
        self.account_panel.closed.connect(lambda: self.right_stack.setCurrentIndex(0))
        self.right_stack.addWidget(self.account_panel)

        rp_layout.addWidget(self.right_stack, 1)
        outer.addWidget(self.right_panel)

    def _build_right_main_form(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(10)

        # Center Emblem inside the Legacy Right Card
        emblem_box = QVBoxLayout()
        emblem_box.setSpacing(4)
        logo_pm = QPixmap(str(get_asset_path("logo.png")))
        if not logo_pm.isNull():
            emblem = QLabel()
            emblem.setPixmap(
                logo_pm.scaled(74, 74, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
            emblem.setAlignment(Qt.AlignmentFlag.AlignCenter)
            emblem_box.addWidget(emblem)

        rp_title = QLabel("HMZLauncher")
        rp_title.setObjectName("RightPanelTitle")
        rp_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        emblem_box.addWidget(rp_title)

        rp_sub = QLabel(APP_DISPLAY_VERSION)
        rp_sub.setProperty("class", "MutedText")
        rp_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        emblem_box.addWidget(rp_sub)
        layout.addLayout(emblem_box)

        layout.addStretch()

        # 1. Account Selector Row (Legacy style: dropdown + add/manage button)
        acc_cap = QLabel("Hesap")
        acc_cap.setProperty("class", "FieldCaption")
        layout.addWidget(acc_cap)

        acc_row = QHBoxLayout()
        acc_row.setSpacing(6)
        self.play_account_combo = QComboBox()
        self.play_account_combo.setFixedHeight(36)
        self.play_account_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.play_account_combo.setMinimumContentsLength(14)
        self.play_account_combo.activated.connect(self._on_play_account_activated)
        acc_row.addWidget(self.play_account_combo, 1)

        add_acc_btn = QPushButton()
        add_acc_btn.setIcon(make_icon("plus", "#eef1f4", 16))
        add_acc_btn.setIconSize(QSize(16, 16))
        add_acc_btn.setFixedSize(36, 36)
        add_acc_btn.setProperty("class", "IconToolBtn")
        add_acc_btn.setToolTip("Hesap ekle (Ely.by, Microsoft, Bedava)")
        add_acc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_acc_btn.clicked.connect(self._open_add_account_panel)
        acc_row.addWidget(add_acc_btn)
        layout.addLayout(acc_row)

        # 2. Version Selector Row (Installed versions only + Sürüm İndir shortcut)
        ver_cap = QLabel("Yüklü Sürüm")
        ver_cap.setProperty("class", "FieldCaption")
        layout.addWidget(ver_cap)

        ver_row = QHBoxLayout()
        ver_row.setSpacing(6)
        self.play_version_combo = QComboBox()
        self.play_version_combo.setFixedHeight(36)
        self.play_version_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.play_version_combo.setMinimumContentsLength(16)
        self.play_version_combo.activated.connect(self._on_play_version_activated)
        ver_row.addWidget(self.play_version_combo, 1)

        ver_mgr_btn = QPushButton()
        ver_mgr_btn.setIcon(make_icon("download", "#eef1f4", 16))
        ver_mgr_btn.setIconSize(QSize(16, 16))
        ver_mgr_btn.setFixedSize(36, 36)
        ver_mgr_btn.setProperty("class", "IconToolBtn")
        ver_mgr_btn.setToolTip("Sürüm İndir & Mod Güncelle")
        ver_mgr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ver_mgr_btn.clicked.connect(lambda: self._toggle_left_page(1))
        ver_row.addWidget(ver_mgr_btn)
        layout.addLayout(ver_row)

        layout.addSpacing(4)

        # 3. Status + Slim Progress Bar
        self.status_label = QLabel("Hazır.")
        self.status_label.setProperty("class", "MutedText")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        # 4. Prominent Dynamic Legacy Launch Button ('Oyuna gir' / 'Kur ve oyna')
        self.play_btn = QPushButton("Oyuna gir")
        self.play_btn.setObjectName("PlayButton")
        self.play_btn.setFixedHeight(44)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.clicked.connect(self._on_play_clicked)
        layout.addWidget(self.play_btn)

        layout.addSpacing(4)

        # 5. Classic Legacy Bottom Utility Toolbar Row
        tools_row = QHBoxLayout()
        tools_row.setSpacing(6)

        self.btn_tool_accounts = QPushButton()
        self.btn_tool_accounts.setIcon(make_icon("user", "#eef1f4", 16))
        self.btn_tool_accounts.setToolTip("Hesapları yönet / Hesap ekle")
        self.btn_tool_accounts.clicked.connect(self._open_manage_or_add_accounts)

        self.btn_tool_versions = QPushButton()
        self.btn_tool_versions.setIcon(make_icon("cube", "#eef1f4", 16))
        self.btn_tool_versions.setToolTip("OptiFine & Mod Yükleyiciler")
        self.btn_tool_versions.clicked.connect(lambda: self._toggle_left_page(1))

        self.btn_tool_folder = QPushButton()
        self.btn_tool_folder.setIcon(make_icon("folder", "#eef1f4", 16))
        self.btn_tool_folder.setToolTip("Oyun klasörünü aç")
        self.btn_tool_folder.clicked.connect(self._open_game_dir)

        self.btn_tool_refresh = QPushButton()
        self.btn_tool_refresh.setIcon(make_icon("refresh", "#eef1f4", 16))
        self.btn_tool_refresh.setToolTip("Sürüm listesini yenile")
        self.btn_tool_refresh.clicked.connect(self._refresh_versions)

        self.btn_tool_console = QPushButton()
        self.btn_tool_console.setIcon(make_icon("terminal", "#eef1f4", 16))
        self.btn_tool_console.setToolTip("Geliştirici Konsolu")
        self.btn_tool_console.clicked.connect(lambda: self._toggle_left_page(3))

        self.btn_tool_settings = QPushButton()
        self.btn_tool_settings.setIcon(make_icon("settings", "#eef1f4", 16))
        self.btn_tool_settings.setToolTip("Ayarlar & Tercihler")
        self.btn_tool_settings.clicked.connect(lambda: self._toggle_left_page(2))

        for btn in (
            self.btn_tool_accounts,
            self.btn_tool_versions,
            self.btn_tool_folder,
            self.btn_tool_refresh,
            self.btn_tool_console,
            self.btn_tool_settings,
        ):
            btn.setIconSize(QSize(16, 16))
            btn.setFixedHeight(34)
            btn.setProperty("class", "IconToolBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            tools_row.addWidget(btn, 1)

        layout.addLayout(tools_row)
        return page

    # ------------------------------------------------------------------
    # Left Workspace Pages
    # ------------------------------------------------------------------
    def _build_notices_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.notices_container = QFrame()
        self.notices_container.setProperty("class", "LegacyPanel")
        n_layout = QVBoxLayout(self.notices_container)
        n_layout.setContentsMargins(16, 14, 16, 14)
        n_layout.setSpacing(10)

        # Header with 3 live tabs + Sürüm İndir button
        head = QHBoxLayout()
        head.setSpacing(6)

        self.hub_tab_buttons: list[QPushButton] = []
        for idx, label in enumerate(("Kurulu Sürümler", "Minecraft Haberleri", "Sürüm Notları", "Modlar")):
            tbtn = QPushButton(label)
            tbtn.setProperty("class", "IconToolBtn")
            tbtn.setFixedHeight(30)
            tbtn.setStyleSheet("padding: 0 10px; font-size: 12px;")
            tbtn.setCursor(Qt.CursorShape.PointingHandCursor)
            tbtn.clicked.connect(lambda checked=False, i=idx: self._switch_hub_tab(i))
            head.addWidget(tbtn)
            self.hub_tab_buttons.append(tbtn)

        head.addStretch()

        quick_mod_btn = QPushButton(" Sürüm İndir")
        quick_mod_btn.setIcon(make_icon("download", "#ffffff", 14))
        quick_mod_btn.setIconSize(QSize(14, 14))
        quick_mod_btn.setProperty("class", "PrimaryBtn")
        quick_mod_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quick_mod_btn.clicked.connect(lambda: self._switch_left_page(1))
        head.addWidget(quick_mod_btn)
        n_layout.addLayout(head)

        # 3-Tab Stack
        self.hub_stack = QStackedWidget()

        # Tab 0: Installed Versions Quick Cards
        installed_scroll = QScrollArea()
        installed_scroll.setWidgetResizable(True)
        installed_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.installed_cards_widget = QWidget()
        self.installed_cards_layout = QVBoxLayout(self.installed_cards_widget)
        self.installed_cards_layout.setContentsMargins(0, 2, 4, 2)
        self.installed_cards_layout.setSpacing(8)
        installed_scroll.setWidget(self.installed_cards_widget)
        self.hub_stack.addWidget(installed_scroll)

        # Tab 1: Live Official Minecraft.net News
        news_scroll = QScrollArea()
        news_scroll.setWidgetResizable(True)
        news_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.news_cards_widget = QWidget()
        self.news_cards_layout = QVBoxLayout(self.news_cards_widget)
        self.news_cards_layout.setContentsMargins(0, 2, 4, 2)
        self.news_cards_layout.setSpacing(8)
        loading_news = QLabel("Resmi Minecraft haberleri yükleniyor...")
        loading_news.setProperty("class", "MutedText")
        self.news_cards_layout.addWidget(loading_news)
        self.news_cards_layout.addStretch()
        news_scroll.setWidget(self.news_cards_widget)
        self.hub_stack.addWidget(news_scroll)

        # Tab 2: Official Minecraft Java Edition Patch Notes (ALL 936+ versions!)
        patch_tab = QWidget()
        patch_layout = QVBoxLayout(patch_tab)
        patch_layout.setContentsMargins(0, 2, 0, 0)
        patch_layout.setSpacing(8)

        patch_top = QHBoxLayout()
        patch_top.setSpacing(6)

        self.patch_search_input = QLineEdit()
        self.patch_search_input.setPlaceholderText("Sürüm ara (26.4.1, 1.12.2, b1.7.3, a1.2.6)...")
        self.patch_search_input.setFixedWidth(195)
        self.patch_search_input.textChanged.connect(lambda _t: self._patch_search_timer.start())
        patch_top.addWidget(self.patch_search_input)

        self.patch_select_combo = QComboBox()
        self.patch_select_combo.addItem("Tüm sürümler yükleniyor...", ("", ""))
        self.patch_select_combo.currentIndexChanged.connect(self._on_patch_note_selected)
        patch_top.addWidget(self.patch_select_combo, 1)

        refresh_feed_btn = QPushButton()
        refresh_feed_btn.setIcon(make_icon("refresh", "#eef1f4", 15))
        refresh_feed_btn.setIconSize(QSize(15, 15))
        refresh_feed_btn.setFixedSize(32, 32)
        refresh_feed_btn.setProperty("class", "IconToolBtn")
        refresh_feed_btn.setToolTip("Haberleri ve sürüm notlarını yenile")
        refresh_feed_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_feed_btn.clicked.connect(self._load_minecraft_feeds)
        patch_top.addWidget(refresh_feed_btn)
        patch_layout.addLayout(patch_top)

        self.patch_viewer = QTextBrowser()
        self.patch_viewer.setOpenExternalLinks(False)
        self.patch_viewer.setOpenLinks(False)
        self.patch_viewer.anchorClicked.connect(self._on_patch_anchor_clicked)
        self.patch_viewer.setStyleSheet(
            "QTextBrowser { background-color: rgba(26, 29, 32, 0.88); color: #e6eaee; "
            "border: 1px solid rgba(118, 124, 130, 0.45); border-radius: 3px; padding: 10px; font-size: 12.5px; }"
        )
        self.patch_viewer.setHtml("<p style='color:#aeb5bc;'>Resmi Java Edition sürüm notları yükleniyor...</p>")
        patch_layout.addWidget(self.patch_viewer, 1)
        self.hub_stack.addWidget(patch_tab)

        # Tab 3: In-app Mod Manager (Modrinth + CurseForge + Local mods/)
        self.mods_panel = ModsPanelWidget(
            get_game_dir=lambda: self.config.game_directory,
            get_curseforge_key=lambda: self.config.get_effective_curseforge_api_key(),
            get_default_mc_and_loader=self._get_selected_mc_and_loader,
            parent=self.notices_container,
        )
        self.mods_panel.log_message.connect(self._log)
        self.mods_panel.open_settings_requested.connect(lambda: self._switch_left_page(2))
        self.hub_stack.addWidget(self.mods_panel)

        n_layout.addWidget(self.hub_stack, 1)

        # Channel Filters Footer inside panel
        filter_row = QHBoxLayout()
        filter_row.setSpacing(12)
        fl = QLabel("Sürüm filtreleri:")
        fl.setProperty("class", "FieldCaption")
        filter_row.addWidget(fl)

        self.chk_release = QCheckBox("Vanilla")
        self.chk_snapshot = QCheckBox("Snapshot")
        self.chk_beta = QCheckBox("Beta")
        self.chk_alpha = QCheckBox("Alpha")
        self.chk_optifine = QCheckBox("OptiFine")

        for chk in (self.chk_release, self.chk_snapshot, self.chk_beta, self.chk_alpha, self.chk_optifine):
            chk.stateChanged.connect(self._on_quick_filter_changed)
            filter_row.addWidget(chk)

        filter_row.addStretch()
        n_layout.addLayout(filter_row)

        layout.addWidget(self.notices_container, 1)
        self._switch_hub_tab(0)
        return page

    def _switch_hub_tab(self, index: int) -> None:
        self.hub_stack.setCurrentIndex(index)
        for i, btn in enumerate(self.hub_tab_buttons):
            btn.setProperty("active", "true" if i == index else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if index == 3 and hasattr(self, "mods_panel"):
            self.mods_panel.on_tab_activated()

    def _on_patch_anchor_clicked(self, url: QUrl) -> None:
        if url.isValid() and url.scheme().lower() == "https":
            QDesktopServices.openUrl(url)

    def _get_selected_mc_and_loader(self) -> tuple[str, str]:
        ver_id = (
            str(self.play_version_combo.currentData() or "").strip()
            if hasattr(self, "play_version_combo")
            else ""
        )
        if not ver_id or ver_id == INSTALL_VERSION_SENTINEL:
            return ("", "")
        try:
            meta = get_installed_version_meta(self.config.game_directory, ver_id)
            if meta:
                mc_ver = str(meta.get("mc_version") or "")
                loader_id = str(meta.get("loader_id") or "")
                return (mc_ver, loader_id if loader_id in ("fabric", "forge", "neoforge", "quilt") else "")
        except Exception:
            pass
        return ("", "")

    def _track_worker(self, worker: QThread) -> None:
        """Keep a strong reference to every QThread until it finishes so GC never destroys a running thread."""
        self._active_workers.add(worker)
        worker.finished.connect(lambda w=worker: self._active_workers.discard(w))

    def _load_minecraft_feeds(self) -> None:
        if self._feed_worker is not None and self._feed_worker.isRunning():
            return
        self._feed_worker = MinecraftFeedWorker()
        self._feed_worker.loaded.connect(self._on_feeds_loaded)
        self._feed_worker.failed.connect(self._on_feeds_failed)
        self._track_worker(self._feed_worker)
        self._feed_worker.start()

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _on_feeds_loaded(self, news_entries: list[dict], v2_index: dict[str, dict]) -> None:
        # 1. Populate Official Minecraft.net News
        self._clear_layout(self.news_cards_layout)
        if not news_entries:
            lbl = QLabel("Haber bulunamadı.")
            lbl.setProperty("class", "MutedText")
            self.news_cards_layout.addWidget(lbl)
        else:
            for entry in news_entries:
                card = QFrame()
                card.setProperty("class", "NoticeItem")
                cl = QVBoxLayout(card)
                cl.setContentsMargins(12, 9, 12, 9)
                cl.setSpacing(4)

                top = QHBoxLayout()
                title = QLabel(str(entry.get("title", "Minecraft Haberi")))
                title.setWordWrap(True)
                title.setStyleSheet("font-weight: 700; font-size: 13px; color: #f3e8ff;")
                top.addWidget(title, 1)

                cat = str(entry.get("category", ""))
                date_str = str(entry.get("date", ""))[:10]
                meta = QLabel(f"{cat} • {date_str}" if cat and date_str else (cat or date_str))
                meta.setProperty("class", "MutedText")
                top.addWidget(meta)
                cl.addLayout(top)

                summary = str(entry.get("text", "")).strip()
                if summary:
                    body = QLabel(summary)
                    body.setWordWrap(True)
                    body.setProperty("class", "MutedText")
                    cl.addWidget(body)

                link = str(entry.get("readMoreLink", "")).strip()
                if link.startswith(("https://", "http://")):
                    btn_row = QHBoxLayout()
                    btn_row.addStretch()
                    read_btn = QPushButton("minecraft.net'te Oku")
                    read_btn.setProperty("class", "SecondaryBtn")
                    read_btn.setStyleSheet("padding: 3px 10px; font-size: 11.5px;")
                    read_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    read_btn.clicked.connect(lambda checked=False, u=link: webbrowser.open(u))
                    btn_row.addWidget(read_btn)
                    cl.addLayout(btn_row)

                self.news_cards_layout.addWidget(card)
        self.news_cards_layout.addStretch()

        # 2. Store Mojang v2 official patch notes index & populate ALL Minecraft versions
        self._v2_patch_index = v2_index
        self._populate_patch_notes_combo()

    def _populate_patch_notes_combo(self) -> None:
        query = self.patch_search_input.text().strip().lower()
        prev_ver = self._current_patch_ver

        # Include ALL vanilla Minecraft versions (release, snapshot, old_beta, old_alpha)
        candidates = [
            v
            for v in self.all_versions
            if v.version_type in ("release", "snapshot", "old_beta", "old_alpha") and not v.mod_loader
        ]
        # Fallback if manifest hasn't arrived yet: show Mojang v2 entries directly
        if not candidates and self._v2_patch_index:
            candidates = [
                VersionEntry(id=ver, version_type=str(e.get("type", "release")))
                for ver, e in self._v2_patch_index.items()
            ]

        self.patch_select_combo.blockSignals(True)
        self.patch_select_combo.clear()
        selected_idx = 0
        count = 0
        for v in candidates:
            label = f"[{v.badge}] {v.id}"
            if query and query not in v.id.lower() and query not in v.badge.lower():
                continue
            tag = " • Resmi" if v.id in self._v2_patch_index else " • Arşiv"
            self.patch_select_combo.addItem(f"{label}{tag}", (v.id, v.version_type))
            if v.id == prev_ver:
                selected_idx = count
            count += 1

        self.patch_select_combo.blockSignals(False)
        if count > 0:
            self.patch_select_combo.setCurrentIndex(selected_idx)
            self._on_patch_note_selected(selected_idx)
        else:
            self.patch_viewer.setHtml("<p style='color:#aeb5bc;'>Aramayla eşleşen sürüm bulunamadı.</p>")

    def _on_feeds_failed(self, err: str) -> None:
        self._clear_layout(self.news_cards_layout)
        lbl = QLabel(f"Çevrimdışı veya bağlantı hatası: {err}")
        lbl.setWordWrap(True)
        lbl.setProperty("class", "MutedText")
        self.news_cards_layout.addWidget(lbl)
        self.news_cards_layout.addStretch()
        self._populate_patch_notes_combo()

    def _on_patch_note_selected(self, index: int) -> None:
        data = self.patch_select_combo.itemData(index)
        if not isinstance(data, tuple) or not data[0]:
            return
        ver_id, ver_type = data
        self._current_patch_ver = ver_id
        self.patch_viewer.setHtml(
            f"<p style='color:#aeb5bc;'><b>{ver_id}</b> sürüm notları yükleniyor...</p>"
        )
        self._patch_detail_worker = PatchNoteDetailWorker(ver_id, ver_type, self._v2_patch_index)
        self._patch_detail_worker.loaded.connect(self._on_patch_detail_loaded)
        self._patch_detail_worker.failed.connect(self._on_patch_detail_failed)
        self._track_worker(self._patch_detail_worker)
        self._patch_detail_worker.start()

    def _on_patch_detail_loaded(self, ver_id: str, title: str, subtitle: str, body_html: str) -> None:
        if ver_id != self._current_patch_ver:
            return
        safe_title = html_lib.escape(title)
        safe_sub = html_lib.escape(subtitle)
        styled_html = (
            f"<h3 style='color:#e9d5ff;margin-top:0;'>{safe_title}</h3>"
            f"<p style='color:#9ca3af;font-size:11.5px;margin-top:-6px;'>{safe_sub}</p>"
            f"<hr style='border:0;border-top:1px solid #4a4e52;'>"
            f"<div style='color:#e6eaee;line-height:1.5;'>{body_html}</div>"
        )
        self.patch_viewer.setHtml(styled_html)

    def _on_patch_detail_failed(self, ver_id: str, err: str) -> None:
        if ver_id != self._current_patch_ver:
            return
        self.patch_viewer.setHtml(
            f"<p style='color:#fca5a5;'>Sürüm notu alınamadı ({html_lib.escape(ver_id)}): {html_lib.escape(err)}</p>"
        )

    def _refresh_installed_hub_cards(self) -> None:
        self._clear_layout(self.installed_cards_layout)
        installed = [v for v in self.all_versions if v.installed]
        if not installed:
            empty = QFrame()
            empty.setProperty("class", "NoticeItem")
            el = QVBoxLayout(empty)
            el.setContentsMargins(14, 14, 14, 14)
            el.setSpacing(6)
            t = QLabel("Henüz kurulu Minecraft sürümün yok")
            t.setStyleSheet("font-weight: 700; font-size: 13.5px; color: #f3e8ff;")
            d = QLabel("Sağ üstteki 'Sürüm İndir' butonuna tıklayarak Vanilla, Snapshot, Beta, Alpha, OptiFine veya modlu bir sürüm kurabilirsin.")
            d.setWordWrap(True)
            d.setProperty("class", "MutedText")
            el.addWidget(t)
            el.addWidget(d)
            self.installed_cards_layout.addWidget(empty)
        else:
            for v in installed:
                card = QFrame()
                card.setProperty("class", "NoticeItem")
                row = QHBoxLayout(card)
                row.setContentsMargins(12, 9, 12, 9)
                row.setSpacing(10)

                info_col = QVBoxLayout()
                info_col.setSpacing(2)
                is_active = v.id == self.config.selected_version
                name_lbl = QLabel(f"{v.id}" + ("  •  Seçili" if is_active else ""))
                name_lbl.setStyleSheet(
                    "font-weight: 700; font-size: 13px; color: #4ade80;"
                    if is_active
                    else "font-weight: 700; font-size: 13px; color: #f3e8ff;"
                )
                sub_lbl = QLabel(f"Tür: {v.badge}")
                sub_lbl.setProperty("class", "MutedText")
                info_col.addWidget(name_lbl)
                info_col.addWidget(sub_lbl)
                row.addLayout(info_col, 1)

                if v.mod_loader:
                    mods_btn = QPushButton("mods")
                    mods_btn.setProperty("class", "SecondaryBtn")
                    mods_btn.setStyleSheet("padding: 4px 10px; font-size: 11.5px;")
                    mods_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    mods_btn.clicked.connect(self._open_mods_folder)
                    row.addWidget(mods_btn)

                sel_btn = QPushButton("Seç")
                sel_btn.setProperty("class", "PrimaryBtn" if not is_active else "SecondaryBtn")
                sel_btn.setStyleSheet("padding: 4px 12px; font-size: 11.5px;")
                sel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                sel_btn.clicked.connect(lambda checked=False, vid=v.id: self._select_installed_from_card(vid))
                row.addWidget(sel_btn)

                self.installed_cards_layout.addWidget(card)
        self.installed_cards_layout.addStretch()

    def _select_installed_from_card(self, version_id: str) -> None:
        self.config.selected_version = version_id
        self.config.save()
        self._populate_play_version_combo()
        self._refresh_installed_hub_cards()

    def _make_left_panel_header(self, title_text: str) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(10)
        back_btn = QPushButton()
        back_btn.setIcon(make_icon("arrow_left", "#eef1f4", 16))
        back_btn.setIconSize(QSize(16, 16))
        back_btn.setFixedSize(30, 30)
        back_btn.setProperty("class", "IconToolBtn")
        back_btn.setToolTip("Ana ekrana dön")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(lambda: self._switch_left_page(0))
        header.addWidget(back_btn)

        title = QLabel(title_text)
        title.setProperty("class", "PanelHeading")
        header.addWidget(title)
        header.addStretch()
        return header

    def _build_versions_page(self) -> QWidget:
        panel = QFrame()
        panel.setProperty("class", "LegacyPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        layout.addLayout(self._make_left_panel_header("Sürüm İndir & Mod Yöneticisi"))

        split = QHBoxLayout()
        split.setSpacing(12)

        # Left column: All downloadable & installed versions list
        l_col = QVBoxLayout()
        l_col.setSpacing(8)
        self.version_search_input = QLineEdit()
        self.version_search_input.setPlaceholderText("Sürüm ara... (1.21, optifine, b1.7.3, a1.2.6, fabric)")
        self.version_search_input.textChanged.connect(self._populate_version_list_widget)
        l_col.addWidget(self.version_search_input)

        self.versions_list = QListWidget()
        l_col.addWidget(self.versions_list, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.install_selected_btn = QPushButton(" İndir / Kur")
        self.install_selected_btn.setIcon(make_icon("download", "#ffffff", 15))
        self.install_selected_btn.setIconSize(QSize(15, 15))
        self.install_selected_btn.setProperty("class", "PrimaryBtn")
        self.install_selected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.install_selected_btn.clicked.connect(self._install_selected_vanilla)
        btn_row.addWidget(self.install_selected_btn)

        use_btn = QPushButton(" Seç")
        use_btn.setIcon(make_icon("check", "#eef1f4", 15))
        use_btn.setIconSize(QSize(15, 15))
        use_btn.setProperty("class", "SecondaryBtn")
        use_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        use_btn.clicked.connect(self._use_selected_version)
        btn_row.addWidget(use_btn)

        remove_ver_btn = QPushButton()
        remove_ver_btn.setIcon(make_icon("trash", "#fecaca", 15))
        remove_ver_btn.setIconSize(QSize(15, 15))
        remove_ver_btn.setFixedWidth(36)
        remove_ver_btn.setProperty("class", "DangerBtn")
        remove_ver_btn.setToolTip("Seçili kurulu sürümü kaldır")
        remove_ver_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_ver_btn.clicked.connect(self._remove_selected_version)
        btn_row.addWidget(remove_ver_btn)
        l_col.addLayout(btn_row)
        split.addLayout(l_col, 3)

        # Right column: OptiFine/Mod Installer + Modded Version Updater
        r_col = QVBoxLayout()
        r_col.setSpacing(10)

        # Card 1: OptiFine & Mod Loader Installer
        r_box = QFrame()
        r_box.setProperty("class", "NoticeItem")
        r_layout = QVBoxLayout(r_box)
        r_layout.setContentsMargins(12, 10, 12, 10)
        r_layout.setSpacing(6)

        rt = QLabel("OptiFine & Modlu Sürüm Kur")
        rt.setProperty("class", "CardTitle")
        r_layout.addWidget(rt)

        self.mod_loader_combo = QComboBox()
        for lid, display in get_supported_mod_loaders():
            self.mod_loader_combo.addItem(display, lid)
        self.mod_loader_combo.currentIndexChanged.connect(self._load_mod_loader_mc_versions)
        r_layout.addWidget(self.mod_loader_combo)

        self.mod_mc_ver_combo = QComboBox()
        r_layout.addWidget(self.mod_mc_ver_combo)

        self.mod_install_status = QLabel("")
        self.mod_install_status.setWordWrap(True)
        self.mod_install_status.setProperty("class", "MutedText")
        r_layout.addWidget(self.mod_install_status)

        mod_btn_row = QHBoxLayout()
        mod_btn_row.setSpacing(6)
        self.install_mod_btn = QPushButton(" İndir ve Kur")
        self.install_mod_btn.setIcon(make_icon("download", "#ffffff", 14))
        self.install_mod_btn.setIconSize(QSize(14, 14))
        self.install_mod_btn.setProperty("class", "PrimaryBtn")
        self.install_mod_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.install_mod_btn.clicked.connect(self._install_modded_version)
        mod_btn_row.addWidget(self.install_mod_btn, 1)

        open_mods_btn = QPushButton()
        open_mods_btn.setIcon(make_icon("folder", "#eef1f4", 15))
        open_mods_btn.setIconSize(QSize(15, 15))
        open_mods_btn.setFixedWidth(36)
        open_mods_btn.setProperty("class", "SecondaryBtn")
        open_mods_btn.setToolTip("mods Klasörünü Aç")
        open_mods_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_mods_btn.clicked.connect(self._open_mods_folder)
        mod_btn_row.addWidget(open_mods_btn)
        r_layout.addLayout(mod_btn_row)
        r_col.addWidget(r_box)

        # Card 2: Modlu Sürüm Güncelle (install new + remove old)
        u_box = QFrame()
        u_box.setProperty("class", "NoticeItem")
        u_layout = QVBoxLayout(u_box)
        u_layout.setContentsMargins(12, 10, 12, 10)
        u_layout.setSpacing(6)

        ut = QLabel("Modlu Sürüm Güncelle")
        ut.setProperty("class", "CardTitle")
        u_layout.addWidget(ut)

        u_desc = QLabel("Yeni sürümü kurar ve eski modlu sürümü otomatik kaldırır.")
        u_desc.setWordWrap(True)
        u_desc.setProperty("class", "MutedText")
        u_layout.addWidget(u_desc)

        self.upd_installed_combo = QComboBox()
        self.upd_installed_combo.currentIndexChanged.connect(self._on_update_source_changed)
        u_layout.addWidget(self.upd_installed_combo)

        self.upd_target_mc_combo = QComboBox()
        u_layout.addWidget(self.upd_target_mc_combo)

        self.upd_mod_btn = QPushButton(" Güncelle (Eskiyi Kaldır)")
        self.upd_mod_btn.setIcon(make_icon("refresh", "#ffffff", 14))
        self.upd_mod_btn.setIconSize(QSize(14, 14))
        self.upd_mod_btn.setProperty("class", "PrimaryBtn")
        self.upd_mod_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upd_mod_btn.clicked.connect(self._start_update_modded_version)
        u_layout.addWidget(self.upd_mod_btn)

        r_col.addWidget(u_box)
        r_col.addStretch()

        split.addLayout(r_col, 2)
        layout.addLayout(split, 1)
        return panel

    def _build_settings_page(self) -> QWidget:
        panel = QFrame()
        panel.setProperty("class", "LegacyPanel")
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)

        outer.addLayout(self._make_left_panel_header("Minecraft & Başlatıcı Ayarları"))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        grid = QGridLayout(container)
        grid.setContentsMargins(2, 4, 8, 4)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)

        # 1. Game Directory
        grid.addWidget(QLabel("Oyun Klasörü"), 0, 0)
        dir_row = QHBoxLayout()
        dir_row.setSpacing(6)
        self.game_dir_input = QLineEdit()
        dir_row.addWidget(self.game_dir_input, 1)

        browse_dir_btn = QPushButton("Seç")
        browse_dir_btn.setProperty("class", "SecondaryBtn")
        browse_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_dir_btn.clicked.connect(self._browse_game_dir)
        dir_row.addWidget(browse_dir_btn)
        grid.addLayout(dir_row, 0, 1)

        # 2. Resolution & Fullscreen
        grid.addWidget(QLabel("Çözünürlük"), 1, 0)
        res_row = QHBoxLayout()
        res_row.setSpacing(6)
        self.width_spin = QSpinBox()
        self.width_spin.setRange(640, 7680)
        self.height_spin = QSpinBox()
        self.height_spin.setRange(480, 4320)
        self.fullscreen_chk = QCheckBox("Tam ekran")
        res_row.addWidget(self.width_spin)
        res_row.addWidget(QLabel("x"))
        res_row.addWidget(self.height_spin)
        res_row.addSpacing(8)
        res_row.addWidget(self.fullscreen_chk)
        res_row.addStretch()
        grid.addLayout(res_row, 1, 1)

        # 3. RAM Slider
        grid.addWidget(QLabel("Bellek (RAM)"), 2, 0)
        ram_row = QHBoxLayout()
        self.ram_slider = QSlider(Qt.Orientation.Horizontal)
        self.ram_slider.setRange(1024, 16384)
        self.ram_slider.setSingleStep(512)
        self.ram_slider.setPageStep(1024)
        self.ram_value_label = QLabel("4096 MB")
        self.ram_value_label.setMinimumWidth(68)
        self.ram_slider.valueChanged.connect(lambda v: self.ram_value_label.setText(f"{v} MB"))
        ram_row.addWidget(self.ram_slider, 1)
        ram_row.addWidget(self.ram_value_label)
        grid.addLayout(ram_row, 2, 1)

        # 4. Java Selection
        grid.addWidget(QLabel("Java Seçimi"), 3, 0)
        java_row = QHBoxLayout()
        java_row.setSpacing(6)
        self.java_combo = QComboBox()
        self.java_combo.setEditable(True)
        self.java_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.java_combo.setMinimumContentsLength(18)
        self.java_combo.addItem("Otomatik Algıla", "")
        for j in detect_java_installations():
            self.java_combo.addItem(j["label"], j["path"])
        java_row.addWidget(self.java_combo, 1)

        browse_java_btn = QPushButton("Gözat")
        browse_java_btn.setProperty("class", "SecondaryBtn")
        browse_java_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_java_btn.clicked.connect(self._browse_java)
        java_row.addWidget(browse_java_btn)
        grid.addLayout(java_row, 3, 1)

        # 5. JVM Args
        grid.addWidget(QLabel("JVM Argümanları"), 4, 0)
        self.jvm_args_input = QLineEdit()
        self.jvm_args_input.setPlaceholderText("Örn: -XX:+UseG1GC")
        grid.addWidget(self.jvm_args_input, 4, 1)

        # 6. Background Wallpaper (Legacy Launcher feature!)
        grid.addWidget(QLabel("Arka Plan"), 5, 0)
        bg_row = QHBoxLayout()
        bg_row.setSpacing(6)
        self.bg_combo = QComboBox()
        self.bg_combo.addItem("Legacy Bulanık Panorama", "legacy")
        self.bg_combo.addItem("Karanlık Obsidyen Voxel", "obsidian")
        self.bg_combo.addItem("Özel Görsel...", "custom")
        bg_row.addWidget(self.bg_combo, 1)

        browse_bg_btn = QPushButton("Görsel Seç")
        browse_bg_btn.setProperty("class", "SecondaryBtn")
        browse_bg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_bg_btn.clicked.connect(self._browse_custom_bg)
        bg_row.addWidget(browse_bg_btn)
        grid.addLayout(bg_row, 5, 1)

        # 7. Microsoft Client ID
        grid.addWidget(QLabel("MS Client ID"), 6, 0)
        self.ms_client_id_input = QLineEdit()
        self.ms_client_id_input.setPlaceholderText("Microsoft OAuth Client ID (isteğe bağlı)")
        grid.addWidget(self.ms_client_id_input, 6, 1)

        # 8. CurseForge API Key (optional; Modrinth works without a key)
        grid.addWidget(QLabel("CurseForge API"), 7, 0)
        self.cf_api_key_input = QLineEdit()
        self.cf_api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.cf_api_key_input.setPlaceholderText("CurseForge x-api-key (isteğe bağlı; console.curseforge.com)")
        grid.addWidget(self.cf_api_key_input, 7, 1)

        # 9. Launcher Preferences Toggles
        toggles_col = QVBoxLayout()
        toggles_col.setSpacing(6)
        self.show_notices_chk = QCheckBox("Ana ekranda duyurular panelini göster")
        self.close_on_launch_chk = QCheckBox("Oyun açıldığında başlatıcıyı gizle")
        self.auto_update_chk = QCheckBox("Açılışta HMZLauncher güncellemelerini otomatik denetle")
        toggles_col.addWidget(self.show_notices_chk)
        toggles_col.addWidget(self.close_on_launch_chk)
        toggles_col.addWidget(self.auto_update_chk)
        grid.addLayout(toggles_col, 8, 1)

        # 10. Launcher Update Check Row
        grid.addWidget(QLabel("Başlatıcı Sürümü"), 9, 0)
        upd_row = QHBoxLayout()
        upd_row.setSpacing(8)
        self.app_update_status_lbl = QLabel(APP_DISPLAY_VERSION)
        self.app_update_status_lbl.setProperty("class", "MutedText")
        upd_row.addWidget(self.app_update_status_lbl, 1)

        self.check_app_upd_btn = QPushButton(" Güncellemeleri Denetle")
        self.check_app_upd_btn.setIcon(make_icon("refresh", "#eef1f4", 14))
        self.check_app_upd_btn.setIconSize(QSize(14, 14))
        self.check_app_upd_btn.setProperty("class", "SecondaryBtn")
        self.check_app_upd_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_app_upd_btn.clicked.connect(lambda: self._check_launcher_updates(silent=False))
        upd_row.addWidget(self.check_app_upd_btn)
        grid.addLayout(upd_row, 9, 1)

        grid.setColumnStretch(1, 1)
        grid.setRowStretch(10, 1)
        scroll.setWidget(container)
        outer.addWidget(scroll, 1)

        save_row = QHBoxLayout()
        save_row.addStretch()
        save_btn = QPushButton(" Ayarları Kaydet")
        save_btn.setIcon(make_icon("check", "#ffffff", 15))
        save_btn.setIconSize(QSize(15, 15))
        save_btn.setProperty("class", "PrimaryBtn")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save_settings_from_ui)
        save_row.addWidget(save_btn)
        outer.addLayout(save_row)
        return panel

    def _build_console_page(self) -> QWidget:
        panel = QFrame()
        panel.setProperty("class", "LegacyPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = self._make_left_panel_header("Geliştirici Konsolu")

        self.auto_open_console_chk = QCheckBox("Otomatik aç")
        self.auto_open_console_chk.setChecked(True)
        self.auto_open_console_chk.setToolTip("Kurulum veya oyun başlatıldığında konsolu otomatik açar")
        header.addWidget(self.auto_open_console_chk)

        copy_btn = QPushButton(" Kopyala")
        copy_btn.setIcon(make_icon("copy", "#eef1f4", 14))
        copy_btn.setIconSize(QSize(14, 14))
        copy_btn.setProperty("class", "SecondaryBtn")
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.clicked.connect(self._copy_console)
        header.addWidget(copy_btn)

        clear_btn = QPushButton(" Temizle")
        clear_btn.setIcon(make_icon("trash", "#eef1f4", 14))
        clear_btn.setIconSize(QSize(14, 14))
        clear_btn.setProperty("class", "SecondaryBtn")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(lambda: self.console_edit.clear())
        header.addWidget(clear_btn)
        layout.addLayout(header)

        self.console_edit = QPlainTextEdit()
        self.console_edit.setObjectName("ConsoleOutput")
        self.console_edit.setReadOnly(True)
        self.console_edit.appendPlainText(f"[{APP_TITLE}] Konsol hazır.")
        layout.addWidget(self.console_edit, 1)
        return panel

    # ------------------------------------------------------------------
    # Navigation & Background
    # ------------------------------------------------------------------
    def _toggle_left_page(self, index: int) -> None:
        if self.pages.currentIndex() == index:
            self._switch_left_page(0)
        else:
            self._switch_left_page(index)

    def _switch_left_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        mapping = [
            (self.btn_tool_versions, 1),
            (self.btn_tool_settings, 2),
            (self.btn_tool_console, 3),
        ]
        for btn, target in mapping:
            btn.setProperty("active", "true" if index == target else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _apply_background_from_config(self) -> None:
        mode = self.config.background_mode
        if mode == "obsidian":
            bg_path = get_asset_path("background.png")
        elif mode == "legacy" or not mode:
            bg_path = get_asset_path("legacy_bg.png")
        else:
            custom = Path(mode)
            bg_path = custom if custom.exists() else get_asset_path("legacy_bg.png")
        self.canvas.set_background_image(bg_path)
        show_notices = bool(self.config.show_notices)
        self.notices_container.setVisible(True)
        if len(self.hub_tab_buttons) >= 3:
            self.hub_tab_buttons[1].setVisible(show_notices)
            self.hub_tab_buttons[2].setVisible(show_notices)
        if not show_notices and self.hub_stack.currentIndex() in (1, 2):
            self._switch_hub_tab(0)

    # ------------------------------------------------------------------
    # In-Panel Account Flows (Right Panel)
    # ------------------------------------------------------------------
    def _open_add_account_panel(self) -> None:
        self.account_panel.set_ms_client_id(self.config.ms_client_id)
        self.account_panel.show_add_menu()
        self.right_stack.setCurrentIndex(1)

    def _open_manage_or_add_accounts(self) -> None:
        self.account_panel.set_ms_client_id(self.config.ms_client_id)
        if self.account_manager.accounts:
            self.account_panel.show_manage_accounts(self.config.selected_account_id)
        else:
            self.account_panel.show_add_menu()
        self.right_stack.setCurrentIndex(1)

    def _on_ms_client_id_updated(self, cid: str) -> None:
        if cid != self.config.ms_client_id:
            self.config.ms_client_id = cid
            self.ms_client_id_input.setText(cid)
            self.config.save()

    def _on_account_created(self, account: Account) -> None:
        saved = self.account_manager.add_or_update(account)
        self.config.selected_account_id = saved.id
        self.config.save()
        self._refresh_accounts_ui()
        self.right_stack.setCurrentIndex(0)
        self._log(f"[HMZLauncher] Hesap eklendi: {saved.username} ({saved.type_label})")

    def _on_accounts_changed(self, selected_id: str) -> None:
        self.config.selected_account_id = selected_id
        self.config.save()
        self._refresh_accounts_ui()

    def _account_icon(self, acc_type: str) -> QIcon:
        if acc_type == "elyby":
            return make_elyby_badge(20)
        if acc_type == "microsoft":
            return make_microsoft_badge(20)
        return make_icon("user", "#dcdfe3", 18)

    def _refresh_accounts_ui(self) -> None:
        self.play_account_combo.blockSignals(True)
        self.play_account_combo.clear()

        selected_idx = -1
        for idx, acc in enumerate(self.account_manager.accounts):
            self.play_account_combo.addItem(
                self._account_icon(acc.account_type),
                f"{acc.username} ({acc.type_label})",
                acc.id,
            )
            if acc.id == self.config.selected_account_id:
                selected_idx = idx

        if selected_idx == -1 and self.account_manager.accounts:
            selected_idx = 0
            self.config.selected_account_id = self.account_manager.accounts[0].id
            self.config.save()

        # Classic Legacy Launcher inline dropdown actions
        self.play_account_combo.addItem(make_icon("plus", "#c084fc", 16), "+ Hesap ekle...", ADD_ACCOUNT_SENTINEL)
        if self.account_manager.accounts:
            self.play_account_combo.addItem(
                make_icon("settings", "#aeb5bc", 16), "Hesapları yönet...", MANAGE_ACCOUNTS_SENTINEL
            )

        if selected_idx >= 0:
            self.play_account_combo.setCurrentIndex(selected_idx)
        else:
            self.play_account_combo.setCurrentIndex(0)

        self.play_account_combo.blockSignals(False)

    def _on_play_account_activated(self, index: int) -> None:
        data = self.play_account_combo.itemData(index)
        if data == ADD_ACCOUNT_SENTINEL:
            self._refresh_accounts_ui()
            self._open_add_account_panel()
        elif data == MANAGE_ACCOUNTS_SENTINEL:
            self._refresh_accounts_ui()
            self._open_manage_or_add_accounts()
        elif data:
            self.config.selected_account_id = str(data)
            self.config.save()

    def _get_active_account(self) -> Account | None:
        return self.account_manager.get(self.config.selected_account_id)

    # ------------------------------------------------------------------
    # Versions & Mod Loaders (incl. OptiFine)
    # ------------------------------------------------------------------
    def _refresh_versions(self) -> None:
        if self._ver_worker is not None and self._ver_worker.isRunning():
            return
        self.status_label.setText("Sürüm listesi yükleniyor...")
        self._ver_worker = VersionListWorker(self.config.game_directory)
        self._ver_worker.finished_versions.connect(self._on_versions_loaded)
        self._ver_worker.failed.connect(lambda err: self.status_label.setText(f"Sürüm hatası: {err}"))
        self._track_worker(self._ver_worker)
        self._ver_worker.start()

    def _on_versions_loaded(self, versions: list[VersionEntry]) -> None:
        self.all_versions = versions
        self._installed_map = {v.id: v.installed for v in versions}
        self._populate_play_version_combo()
        self._populate_version_list_widget()
        self._populate_modded_updater_combo()
        self._refresh_installed_hub_cards()
        self._populate_patch_notes_combo()
        installed_count = sum(1 for v in versions if v.installed)
        self.status_label.setText(f"{installed_count} yüklü sürüm ({len(versions)} indirilebilir).")
        self._update_play_button_label()

    def _filter_versions(self) -> list[VersionEntry]:
        allowed_types = {"modded"}
        if self.config.show_releases:
            allowed_types.add("release")
        if self.config.show_snapshots:
            allowed_types.add("snapshot")
        if self.config.show_old_beta:
            allowed_types.add("old_beta")
        if self.config.show_old_alpha:
            allowed_types.add("old_alpha")
        if self.config.show_optifine:
            allowed_types.add("optifine")

        return [
            v
            for v in self.all_versions
            if v.version_type in allowed_types or (v.installed and v.mod_loader)
        ]

    def _populate_play_version_combo(self) -> None:
        """Populate right-panel dropdown with ONLY installed versions + '+ Sürüm indir...'."""
        self.play_version_combo.blockSignals(True)
        self.play_version_combo.clear()
        installed = [v for v in self.all_versions if v.installed]
        selected_idx = -1

        for idx, v in enumerate(installed):
            prefix = "Sürüm " if v.version_type == "release" and not v.mod_loader else ""
            self.play_version_combo.addItem(f"{prefix}{v.id} [{v.badge}]", v.id)
            if v.id == self.config.selected_version:
                selected_idx = idx

        self.play_version_combo.addItem(
            make_icon("download", "#c084fc", 15), "+ Sürüm indir...", INSTALL_VERSION_SENTINEL
        )

        if selected_idx == -1 and installed:
            selected_idx = 0
            self.config.selected_version = installed[0].id
            self.config.save()

        if selected_idx >= 0:
            self.play_version_combo.setCurrentIndex(selected_idx)
        else:
            self.play_version_combo.setCurrentIndex(0)
        self.play_version_combo.blockSignals(False)
        self._update_play_button_label()

    def _update_play_button_label(self) -> None:
        if self._launch_worker and self._launch_worker.isRunning():
            return
        if self._install_worker and self._install_worker.isRunning():
            return
        if self._update_worker and self._update_worker.isRunning():
            return
        vid = self.play_version_combo.currentData()
        if vid and vid != INSTALL_VERSION_SENTINEL and self._installed_map.get(str(vid), False):
            self.play_btn.setText("Oyuna gir")
        else:
            self.play_btn.setText("Sürüm İndir")

    def _on_play_version_activated(self, index: int) -> None:
        vid = self.play_version_combo.itemData(index)
        if vid == INSTALL_VERSION_SENTINEL:
            self._populate_play_version_combo()
            self._switch_left_page(1)
        elif vid:
            self.config.selected_version = str(vid)
            self.config.save()
            self._update_play_button_label()

    def _populate_version_list_widget(self) -> None:
        query = self.version_search_input.text().strip().lower()
        self.versions_list.clear()
        for v in self._filter_versions():
            if query and query not in v.id.lower() and query not in v.badge.lower():
                continue
            status = "Kurulu" if v.installed else "İndirilebilir"
            date_part = f" • {v.release_time}" if v.release_time else ""
            item = QListWidgetItem(f"{v.id}  [{v.badge}]  —  {status}{date_part}")
            item.setIcon(make_icon("check" if v.installed else "cube", "#4ade80" if v.installed else "#aeb5bc", 15))
            item.setData(Qt.ItemDataRole.UserRole, v.id)
            self.versions_list.addItem(item)

    def _on_quick_filter_changed(self) -> None:
        self.config.show_releases = self.chk_release.isChecked()
        self.config.show_snapshots = self.chk_snapshot.isChecked()
        self.config.show_old_beta = self.chk_beta.isChecked()
        self.config.show_old_alpha = self.chk_alpha.isChecked()
        self.config.show_optifine = self.chk_optifine.isChecked()
        self.config.save()
        self._populate_play_version_combo()
        self._populate_version_list_widget()

    def _use_selected_version(self) -> None:
        item = self.versions_list.currentItem()
        if not item:
            return
        vid = item.data(Qt.ItemDataRole.UserRole)
        if not vid:
            return
        if not self._installed_map.get(str(vid), False):
            QMessageBox.information(
                self, APP_NAME, "Bu sürüm henüz kurulu değil. Önce 'İndir / Kur' butonuna tıklayın."
            )
            return
        self.config.selected_version = str(vid)
        self.config.save()
        self._populate_play_version_combo()

    def _remove_selected_version(self) -> None:
        item = self.versions_list.currentItem()
        if not item:
            return
        vid = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not vid or not self._installed_map.get(vid, False):
            QMessageBox.information(self, APP_NAME, "Sadece kurulu sürümler kaldırılabilir.")
            return
        ans = QMessageBox.question(
            self,
            APP_NAME,
            f"'{vid}' sürümünü kaldırmak istediğinize emin misiniz?",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        try:
            remove_installed_version(self.config.game_directory, vid)
            self._log(f"[Sürüm] Kaldırıldı: {vid}")
            if self.config.selected_version == vid:
                self.config.selected_version = ""
                self.config.save()
            self._refresh_versions()
        except Exception as exc:
            QMessageBox.critical(self, "Kaldırma Hatası", f"Sürüm kaldırılamadı:\n{exc}")

    def _populate_modded_updater_combo(self) -> None:
        self.upd_installed_combo.blockSignals(True)
        self.upd_installed_combo.clear()
        modded = [v for v in self.all_versions if v.installed and v.mod_loader]
        for v in modded:
            self.upd_installed_combo.addItem(f"{v.id} [{v.badge}]", v.id)
        if not modded:
            self.upd_installed_combo.addItem("Kurulu modlu sürüm yok", "")
            self.upd_target_mc_combo.clear()
            self.upd_mod_btn.setEnabled(False)
        else:
            self.upd_mod_btn.setEnabled(True)
        self.upd_installed_combo.blockSignals(False)
        if modded:
            self._on_update_source_changed(0)

    def _on_update_source_changed(self, _index: int) -> None:
        old_id = str(self.upd_installed_combo.currentData() or "")
        if not old_id:
            self.upd_target_mc_combo.clear()
            self.upd_mod_btn.setEnabled(False)
            return
        meta = get_installed_version_meta(self.config.game_directory, old_id)
        loader_id = meta["loader_id"]
        if not loader_id:
            self.upd_mod_btn.setEnabled(False)
            return
        self.upd_target_mc_combo.clear()
        self.upd_target_mc_combo.addItem("Hedef sürümler yükleniyor...", "")
        self.upd_mod_btn.setEnabled(False)
        self._upd_ver_worker = ModLoaderVersionsWorker(loader_id, stable_only=True)
        self._upd_ver_worker.loaded.connect(lambda lid, vers: self._on_upd_targets_loaded(lid, vers, meta["mc_version"]))
        self._upd_ver_worker.failed.connect(lambda _e: self.upd_target_mc_combo.setItemText(0, "Yüklenemedi"))
        self._track_worker(self._upd_ver_worker)
        self._upd_ver_worker.start()

    def _on_upd_targets_loaded(self, loader_id: str, mc_versions: list[str], current_mc: str) -> None:
        old_id = str(self.upd_installed_combo.currentData() or "")
        meta = get_installed_version_meta(self.config.game_directory, old_id)
        if meta["loader_id"] != loader_id:
            return
        self.upd_target_mc_combo.clear()
        default_idx = 0
        for idx, v in enumerate(mc_versions):
            suffix = " (Mevcut)" if v == current_mc else ""
            self.upd_target_mc_combo.addItem(f"Minecraft {v}{suffix}", v)
            if current_mc and v == current_mc:
                default_idx = idx
        if mc_versions:
            self.upd_target_mc_combo.setCurrentIndex(default_idx)
        self.upd_mod_btn.setEnabled(bool(mc_versions))

    def _start_update_modded_version(self) -> None:
        old_id = str(self.upd_installed_combo.currentData() or "")
        target_mc = str(self.upd_target_mc_combo.currentData() or "")
        if not old_id or not target_mc:
            return
        if (self._install_worker and self._install_worker.isRunning()) or (
            self._update_worker and self._update_worker.isRunning()
        ):
            QMessageBox.warning(self, APP_NAME, "Şu anda başka bir kurulum/güncelleme devam ediyor.")
            return

        self.play_btn.setEnabled(False)
        self.play_btn.setText("Güncelleniyor...")
        self.install_selected_btn.setEnabled(False)
        self.install_mod_btn.setEnabled(False)
        self.upd_mod_btn.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        self._update_worker = UpdateModdedWorker(
            game_dir=self.config.game_directory,
            old_version_id=old_id,
            target_mc_version=target_mc,
            java_path=self.config.java_path,
        )
        self._update_worker.status_changed.connect(self._on_install_status)
        self._update_worker.progress_changed.connect(self._on_progress_update)
        self._update_worker.log_line.connect(self._log)
        self._update_worker.finished_update.connect(self._on_update_done)
        self._update_worker.already_up_to_date.connect(self._on_update_up_to_date)
        self._update_worker.failed.connect(self._on_update_failed)
        self._update_worker.finished.connect(self._update_play_button_label)
        self._track_worker(self._update_worker)
        if self.auto_open_console_chk.isChecked():
            self._switch_left_page(3)
        self._update_worker.start()

    def _on_update_done(self, new_id: str, old_id: str, removed_old: bool) -> None:
        self.play_btn.setEnabled(True)
        self.install_selected_btn.setEnabled(True)
        self.install_mod_btn.setEnabled(True)
        self.upd_mod_btn.setEnabled(True)
        self.progress_bar.setValue(self.progress_bar.maximum())
        self.config.selected_version = new_id
        self.config.save()
        msg = f"Güncellendi: {new_id}" + (f" (Eski sürüm '{old_id}' kaldırıldı)" if removed_old else "")
        self.status_label.setText(msg)
        self._refresh_versions()
        QMessageBox.information(self, APP_NAME, msg)

    def _on_update_up_to_date(self, version_id: str, message: str) -> None:
        self.play_btn.setEnabled(True)
        self.install_selected_btn.setEnabled(True)
        self.install_mod_btn.setEnabled(True)
        self.upd_mod_btn.setEnabled(True)
        self._update_play_button_label()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.status_label.setText(message)
        self.mod_install_status.setText(message)
        QMessageBox.information(self, APP_NAME, message)

    def _on_update_failed(self, err: str) -> None:
        self.play_btn.setEnabled(True)
        self.install_selected_btn.setEnabled(True)
        self.install_mod_btn.setEnabled(True)
        self.upd_mod_btn.setEnabled(True)
        self._update_play_button_label()
        self.status_label.setText("Güncelleme başarısız.")
        QMessageBox.critical(self, "Güncelleme Hatası", f"Modlu sürüm güncellenemedi:\n{err}")

    def _install_selected_vanilla(self) -> None:
        item = self.versions_list.currentItem()
        if not item:
            QMessageBox.information(self, APP_NAME, "Lütfen kurmak için bir sürüm seçin.")
            return
        vid = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(vid, str) and vid.startswith("OptiFine "):
            mc_ver = vid.replace("OptiFine ", "", 1).strip()
            self._start_install_worker(mc_ver, loader_id="optifine")
        else:
            self._start_install_worker(str(vid), loader_id="")

    def _load_mod_loader_mc_versions(self) -> None:
        loader_id = self.mod_loader_combo.currentData()
        if not loader_id:
            return
        self.mod_mc_ver_combo.clear()
        self.mod_mc_ver_combo.addItem("Yükleniyor...", "")
        self.install_mod_btn.setEnabled(False)

        self._mod_ver_worker = ModLoaderVersionsWorker(loader_id, stable_only=True)
        self._mod_ver_worker.loaded.connect(self._on_mod_mc_versions_loaded)
        self._mod_ver_worker.failed.connect(self._on_mod_mc_versions_failed)
        self._track_worker(self._mod_ver_worker)
        self._mod_ver_worker.start()

    def _on_mod_mc_versions_loaded(self, loader_id: str, mc_versions: list[str]) -> None:
        if loader_id != self.mod_loader_combo.currentData():
            return
        self.mod_mc_ver_combo.clear()
        for v in mc_versions:
            self.mod_mc_ver_combo.addItem(v, v)
        self.install_mod_btn.setEnabled(bool(mc_versions))
        self.mod_install_status.setText(f"{len(mc_versions)} uyumlu sürüm bulundu.")

    def _on_mod_mc_versions_failed(self, err: str) -> None:
        self.mod_mc_ver_combo.clear()
        self.install_mod_btn.setEnabled(False)
        self.mod_install_status.setText(f"Sürümler alınamadı: {err}")

    def _install_modded_version(self) -> None:
        loader_id = self.mod_loader_combo.currentData()
        mc_ver = self.mod_mc_ver_combo.currentData()
        if not loader_id or not mc_ver:
            return
        self._start_install_worker(str(mc_ver), loader_id=str(loader_id))

    def _start_install_worker(self, version_id: str, loader_id: str = "") -> None:
        if (self._install_worker is not None and self._install_worker.isRunning()) or (
            self._update_worker is not None and self._update_worker.isRunning()
        ):
            QMessageBox.warning(self, APP_NAME, "Şu anda başka bir kurulum/güncelleme devam ediyor.")
            return

        self.play_btn.setEnabled(False)
        self.play_btn.setText("Kuruluyor...")
        self.install_selected_btn.setEnabled(False)
        self.install_mod_btn.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.mod_install_status.setText("Kurulum başlatılıyor...")
        self._log(f"[HMZLauncher] Kurulum başlatıldı: {loader_id or 'vanilla'} {version_id}")

        self._install_worker = InstallVersionWorker(
            game_dir=self.config.game_directory,
            version_id=version_id,
            loader_id=loader_id,
            java_path=self.config.java_path,
        )
        self._install_worker.status_changed.connect(self._on_install_status)
        self._install_worker.progress_changed.connect(self._on_progress_update)
        self._install_worker.log_line.connect(self._log)
        self._install_worker.finished_install.connect(self._on_install_done)
        self._install_worker.failed.connect(self._on_install_failed)
        self._track_worker(self._install_worker)
        if self.auto_open_console_chk.isChecked():
            self._switch_left_page(3)
        self._install_worker.start()

    def _on_install_status(self, text: str) -> None:
        self.status_label.setText(text)
        self.mod_install_status.setText(text)

    def _on_progress_update(self, current: int, maximum: int) -> None:
        self.progress_bar.setRange(0, max(1, maximum))
        self.progress_bar.setValue(min(current, max(1, maximum)))

    def _on_install_done(self, installed_id: str) -> None:
        self.play_btn.setEnabled(True)
        self.install_selected_btn.setEnabled(True)
        self.install_mod_btn.setEnabled(True)
        self.progress_bar.setValue(self.progress_bar.maximum())
        self.config.selected_version = installed_id
        self.config.save()
        self.status_label.setText(f"Kuruldu: {installed_id}")
        self.mod_install_status.setText(f"Kuruldu: {installed_id}")
        self._log(f"[HMZLauncher] Kurulum tamamlandı: {installed_id}")
        self._refresh_versions()

    def _on_install_failed(self, err: str) -> None:
        self.play_btn.setEnabled(True)
        self.install_selected_btn.setEnabled(True)
        self.install_mod_btn.setEnabled(True)
        self._update_play_button_label()
        self.status_label.setText("Kurulum başarısız.")
        self.mod_install_status.setText(f"Hata: {err}")
        self._log(f"[HMZLauncher] Kurulum hatası: {err}")
        QMessageBox.critical(self, "Kurulum Hatası", f"Sürüm kurulamadı:\n{err}")

    # ------------------------------------------------------------------
    # Launch Game
    # ------------------------------------------------------------------
    def _on_play_clicked(self) -> None:
        version_id = self.play_version_combo.currentData()
        if not version_id or version_id == INSTALL_VERSION_SENTINEL:
            self._switch_left_page(1)
            return

        account = self._get_active_account()
        if account is None:
            self._open_add_account_panel()
            return

        if self._launch_worker is not None and self._launch_worker.isRunning():
            return

        self.play_btn.setEnabled(False)
        self.play_btn.setText("Hazırlanıyor...")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        self._launch_worker = LaunchGameWorker(str(version_id), account, self.config)
        self._launch_worker.status_changed.connect(self.status_label.setText)
        self._launch_worker.progress_changed.connect(self._on_progress_update)
        self._launch_worker.log_line.connect(self._log)
        self._launch_worker.game_started.connect(self._on_game_started)
        self._launch_worker.game_exited.connect(self._on_game_exited)
        self._launch_worker.failed.connect(self._on_launch_failed)
        self._track_worker(self._launch_worker)
        if self.auto_open_console_chk.isChecked():
            self._switch_left_page(3)
        self._launch_worker.start()

    def _on_game_started(self) -> None:
        self.play_btn.setText("Oyun çalışıyor")
        self.progress_bar.setValue(self.progress_bar.maximum())
        if self.config.close_on_launch:
            self.hide()

    def _on_game_exited(self, code: int) -> None:
        if not self.isVisible():
            self.show()
        self.play_btn.setEnabled(True)
        self.status_label.setText(f"Oyun kapandı (kod: {code}).")
        self._refresh_versions()

    def _on_launch_failed(self, err: str) -> None:
        if not self.isVisible():
            self.show()
        self.play_btn.setEnabled(True)
        self._update_play_button_label()
        self.status_label.setText("Başlatma başarısız.")
        QMessageBox.critical(self, "Başlatma Hatası", f"Minecraft başlatılamadı:\n{err}")

    # ------------------------------------------------------------------
    # Settings & Helpers
    # ------------------------------------------------------------------
    def _load_settings_into_ui(self) -> None:
        for chk, val in (
            (self.chk_release, self.config.show_releases),
            (self.chk_snapshot, self.config.show_snapshots),
            (self.chk_beta, self.config.show_old_beta),
            (self.chk_alpha, self.config.show_old_alpha),
            (self.chk_optifine, self.config.show_optifine),
        ):
            chk.blockSignals(True)
            chk.setChecked(val)
            chk.blockSignals(False)

        self.ram_slider.setValue(self.config.ram_mb)
        self.ram_value_label.setText(f"{self.config.ram_mb} MB")

        if self.config.java_path:
            idx = self.java_combo.findData(self.config.java_path)
            if idx >= 0:
                self.java_combo.setCurrentIndex(idx)
            else:
                self.java_combo.setEditText(self.config.java_path)
        else:
            self.java_combo.setCurrentIndex(0)

        if self.config.background_mode == "legacy":
            self.bg_combo.setCurrentIndex(0)
        elif self.config.background_mode == "obsidian":
            self.bg_combo.setCurrentIndex(1)
        else:
            self.bg_combo.setItemData(2, self.config.background_mode)
            self.bg_combo.setItemText(2, f"Özel: {Path(self.config.background_mode).name}")
            self.bg_combo.setCurrentIndex(2)

        self.game_dir_input.setText(self.config.game_directory)
        self.width_spin.setValue(self.config.resolution_width)
        self.height_spin.setValue(self.config.resolution_height)
        self.fullscreen_chk.setChecked(self.config.fullscreen)
        self.jvm_args_input.setText(self.config.jvm_arguments)
        self.ms_client_id_input.setText(self.config.ms_client_id)
        self.cf_api_key_input.setText(self.config.curseforge_api_key)
        self.show_notices_chk.setChecked(self.config.show_notices)
        self.close_on_launch_chk.setChecked(self.config.close_on_launch)
        self.auto_update_chk.setChecked(self.config.auto_check_updates)

    def _save_settings_from_ui(self) -> None:
        self.config.ram_mb = self.ram_slider.value()
        current_java_data = self.java_combo.currentData()
        if current_java_data is not None and self.java_combo.currentText() == self.java_combo.itemText(self.java_combo.currentIndex()):
            self.config.java_path = str(current_java_data)
        else:
            text = self.java_combo.currentText().strip()
            self.config.java_path = "" if text == "Otomatik Algıla" else text

        new_dir = self.game_dir_input.text().strip()
        if new_dir:
            Path(new_dir).mkdir(parents=True, exist_ok=True)
            self.config.game_directory = new_dir

        bg_data = str(self.bg_combo.currentData() or "legacy")
        self.config.background_mode = "legacy" if bg_data == "custom" else bg_data

        self.config.resolution_width = self.width_spin.value()
        self.config.resolution_height = self.height_spin.value()
        self.config.fullscreen = self.fullscreen_chk.isChecked()
        self.config.jvm_arguments = self.jvm_args_input.text().strip()
        self.config.ms_client_id = self.ms_client_id_input.text().strip()
        self.config.curseforge_api_key = self.cf_api_key_input.text().strip()
        self.config.show_notices = self.show_notices_chk.isChecked()
        self.config.close_on_launch = self.close_on_launch_chk.isChecked()
        self.config.auto_check_updates = self.auto_update_chk.isChecked()
        self.config.save()

        if hasattr(self, "mods_panel"):
            self.mods_panel.notify_api_key_changed()

        self._apply_background_from_config()
        self._refresh_versions()
        QMessageBox.information(self, APP_NAME, "Ayarlar kaydedildi.")

    def _browse_custom_bg(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Arka Plan Görseli Seç", "", "Görseller (*.png *.jpg *.jpeg *.webp)"
        )
        if path:
            self.bg_combo.setItemData(2, path)
            self.bg_combo.setItemText(2, f"Özel: {Path(path).name}")
            self.bg_combo.setCurrentIndex(2)

    def _browse_java(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Java (javaw.exe / java.exe) Seç", "", "Java Executable (javaw.exe java.exe);;Tüm Dosyalar (*)"
        )
        if path:
            self.java_combo.setEditText(path)

    def _browse_game_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Oyun Klasörü Seç", self.game_dir_input.text())
        if folder:
            self.game_dir_input.setText(folder)

    def _open_game_dir(self) -> None:
        folder = Path(self.game_dir_input.text() or self.config.game_directory)
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(str(folder))

    def _open_mods_folder(self) -> None:
        mods_dir = Path(self.config.game_directory) / "mods"
        mods_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(str(mods_dir))

    def _log(self, text: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.console_edit.appendPlainText(f"[{ts}] {text}")
        sb = self.console_edit.verticalScrollBar()
        if sb is not None:
            sb.setValue(sb.maximum())

    def _copy_console(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.console_edit.toPlainText())

    # ------------------------------------------------------------------
    # HMZLauncher Self-Updater (GitHub Releases)
    # ------------------------------------------------------------------
    def _check_launcher_updates(self, silent: bool = False) -> None:
        if self._app_update_check_worker is not None and self._app_update_check_worker.isRunning():
            return
        if not silent:
            self.check_app_upd_btn.setEnabled(False)
            self.app_update_status_lbl.setText("Güncellemeler denetleniyor...")
        self._app_update_check_worker = CheckUpdateWorker(silent=silent)
        self._app_update_check_worker.checked.connect(self._on_launcher_update_checked)
        self._track_worker(self._app_update_check_worker)
        self._app_update_check_worker.start()

    def _on_launcher_update_checked(self, info: UpdateInfo | None, msg: str, silent: bool) -> None:
        self.check_app_upd_btn.setEnabled(True)
        self.app_update_status_lbl.setText(msg)
        self._log(f"[Güncelleyici] {msg}")

        if info is None:
            if not silent:
                QMessageBox.information(self, f"{APP_NAME} Güncelleme", msg)
            return

        self._pending_update_info = info
        notes_preview = info.notes[:450] + ("..." if len(info.notes) > 450 else "")
        action_hint = (
            "Setup dosyası indirilip güncelleme başlatılsın mı?"
            if info.installer_url
            else "GitHub sürüm sayfası tarayıcıda açılsın mı?"
        )
        ans = QMessageBox.question(
            self,
            f"Yeni {APP_NAME} Sürümü: v{info.version}",
            f"{info.title}\n\n{notes_preview}\n\n{action_hint}",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        if info.installer_url:
            self._start_launcher_update_download(info)
        elif info.html_url.startswith(("https://", "http://")):
            webbrowser.open(info.html_url)

    def _start_launcher_update_download(self, info: UpdateInfo) -> None:
        self.status_label.setText(f"HMZLauncher v{info.version} indiriliyor...")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self._log(f"[Güncelleyici] İndiriliyor: {info.installer_url}")

        self._app_update_dl_worker = DownloadUpdateWorker(info)
        self._app_update_dl_worker.progress_changed.connect(self._on_progress_update)
        self._app_update_dl_worker.finished_download.connect(self._on_launcher_update_downloaded)
        self._app_update_dl_worker.failed.connect(self._on_launcher_update_download_failed)
        self._track_worker(self._app_update_dl_worker)
        self._app_update_dl_worker.start()

    def _on_launcher_update_downloaded(self, installer_path: str) -> None:
        self._log(f"[Güncelleyici] Kurulum dosyası indirildi: {installer_path}")
        try:
            launch_installer_and_prepare_exit(Path(installer_path))
            QApplication.quit()
        except Exception as exc:
            QMessageBox.critical(self, "Güncelleme Hatası", f"Kurulum başlatılamadı:\n{exc}")

    def _on_launcher_update_download_failed(self, err: str) -> None:
        self.status_label.setText("Güncelleme indirilemedi.")
        self._log(f"[Güncelleyici] İndirme hatası: {err}")
        QMessageBox.critical(self, "Güncelleme Hatası", f"Güncelleme indirilemedi:\n{err}")

    def closeEvent(self, event) -> None:  # noqa: N802
        self.account_panel._stop_oauth_sessions()
        if hasattr(self, "mods_panel"):
            self.mods_panel.stop_all_workers()
        panel_workers = [
            self.account_panel._ely_worker,
            self.account_panel._ely_oauth_worker,
            self.account_panel._ms_worker,
        ]
        for worker in list(self._active_workers) + [w for w in panel_workers if w is not None]:
            if worker.isRunning():
                worker.quit()
                if not worker.wait(1200):
                    worker.terminate()
                    worker.wait(500)
        self._active_workers.clear()
        super().closeEvent(event)
