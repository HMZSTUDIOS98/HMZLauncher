"""In-app Mod Manager UI (Modrinth + CurseForge search/install + local mods/ .jar toggle)."""

from __future__ import annotations

import math
import os
import webbrowser
from pathlib import Path
from typing import Callable

import requests
from PyQt6 import sip
from PyQt6.QtCore import QSize, QThread, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from hmzlauncher.core.mods import (
    CurseForgeDownloadBlockedError,
    InstalledMod,
    ModManagerError,
    ModSearchPage,
    ModSearchResult,
    get_mods_dir,
    install_curseforge_mod,
    install_modrinth_mod,
    list_installed_mods,
    remove_installed_mod,
    search_curseforge_page,
    search_modrinth_page,
    toggle_installed_mod,
)
from hmzlauncher.ui.icons import make_icon


def _format_downloads(count: int) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    if count >= 1_000:
        return f"{count / 1_000:.1f}K"
    return str(count)


def _format_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB"
    return f"{max(1, num_bytes // 1024)} KB"


def _make_rounded_pixmap(raw_bytes: bytes, size: int = 48, radius: int = 8) -> QPixmap | None:
    src = QPixmap()
    if not src.loadFromData(raw_bytes) or src.isNull():
        return None
    scaled = src.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    x = max(0, (scaled.width() - size) // 2)
    y = max(0, (scaled.height() - size) // 2)
    cropped = scaled.copy(x, y, size, size)

    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0.0, 0.0, float(size), float(size), float(radius), float(radius))
    p.setClipPath(path)
    p.drawPixmap(0, 0, cropped)
    p.end()
    return out


class _IconFetchWorker(QThread):
    """Downloads mod icons in the background without blocking the UI."""

    fetched = pyqtSignal(str, bytes)  # url, image_bytes

    def __init__(self, urls: list[str]) -> None:
        super().__init__()
        self.urls = urls

    def run(self) -> None:
        headers = {"User-Agent": "HMZSTUDIOS98/HMZLauncher"}
        for url in self.urls:
            if self.isInterruptionRequested():
                break
            if not url.startswith("https://"):
                continue
            try:
                resp = requests.get(url, headers=headers, timeout=8)
                if resp.ok and 0 < len(resp.content) <= 512 * 1024:
                    self.fetched.emit(url, resp.content)
            except Exception:
                pass


class _ModSearchWorker(QThread):
    loaded = pyqtSignal(str, object)  # source, ModSearchPage
    failed = pyqtSignal(str, str)     # source, error

    def __init__(
        self,
        source: str,
        query: str,
        game_version: str,
        loader: str,
        api_key: str = "",
        limit: int = 20,
        offset: int = 0,
    ) -> None:
        super().__init__()
        self.source = source
        self.query = query
        self.game_version = game_version
        self.loader = loader
        self.api_key = api_key
        self.limit = limit
        self.offset = offset

    def run(self) -> None:
        try:
            if self.source == "curseforge":
                page = search_curseforge_page(
                    self.query,
                    api_key=self.api_key,
                    game_version=self.game_version,
                    loader=self.loader,
                    limit=self.limit,
                    offset=self.offset,
                )
            else:
                page = search_modrinth_page(
                    self.query,
                    game_version=self.game_version,
                    loader=self.loader,
                    limit=self.limit,
                    offset=self.offset,
                )
            self.loaded.emit(self.source, page)
        except Exception as exc:
            self.failed.emit(self.source, str(exc))


class _ModInstallWorker(QThread):
    status = pyqtSignal(str)
    installed = pyqtSignal(str, list)       # title, list[str]
    blocked_cf = pyqtSignal(str, str, str)  # title, message, page_url
    failed = pyqtSignal(str, str)           # title, error

    def __init__(
        self,
        result: ModSearchResult,
        game_dir: str,
        game_version: str,
        loader: str,
        api_key: str = "",
    ) -> None:
        super().__init__()
        self.result = result
        self.game_dir = game_dir
        self.game_version = game_version
        self.loader = loader
        self.api_key = api_key

    def run(self) -> None:
        try:
            if self.result.source == "curseforge":
                p = install_curseforge_mod(
                    self.result.project_id,
                    api_key=self.api_key,
                    game_dir=self.game_dir,
                    game_version=self.game_version,
                    loader=self.loader,
                    page_url=self.result.page_url,
                    status_cb=lambda m: self.status.emit(m),
                )
                self.installed.emit(self.result.title, [p.name])
            else:
                paths = install_modrinth_mod(
                    self.result.project_id,
                    game_dir=self.game_dir,
                    game_version=self.game_version,
                    loader=self.loader,
                    include_dependencies=True,
                    status_cb=lambda m: self.status.emit(m),
                )
                self.installed.emit(self.result.title, [p.name for p in paths])
        except CurseForgeDownloadBlockedError as exc:
            self.blocked_cf.emit(self.result.title, str(exc), exc.page_url)
        except Exception as exc:
            self.failed.emit(self.result.title, str(exc))


class ModsPanelWidget(QWidget):
    """Embedded Mods tab widget (Modrinth + CurseForge + Local mods/ manager)."""

    log_message = pyqtSignal(str)
    open_settings_requested = pyqtSignal()

    def __init__(
        self,
        get_game_dir: Callable[[], str],
        get_curseforge_key: Callable[[], str],
        get_default_mc_and_loader: Callable[[], tuple[str, str]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._get_game_dir = get_game_dir
        self._get_curseforge_key = get_curseforge_key
        self._get_default_mc_and_loader = get_default_mc_and_loader
        self._last_curseforge_key: str = self._get_curseforge_key().strip()
        self._active_workers: set[QThread] = set()
        self._has_loaded_initial_modrinth = False
        self._has_loaded_initial_curseforge = False
        self._icon_cache: dict[str, QPixmap] = {}
        self._icon_targets: dict[str, list[QLabel]] = {}
        self._placeholder_icon_pm = make_icon("cube", "#8b949e", 28).pixmap(28, 28)
        self._page_size = 20
        self._page_state: dict[str, dict[str, int]] = {
            "modrinth": {"page": 1, "total_hits": 0, "total_pages": 1},
            "curseforge": {"page": 1, "total_hits": 0, "total_pages": 1},
        }

        self._build_ui()
        self._switch_subtab(0)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 0)
        root.setSpacing(8)

        # Sub-tab bar + Open mods folder
        tabs_row = QHBoxLayout()
        tabs_row.setSpacing(6)
        self._subtab_btns: list[QPushButton] = []
        for idx, label in enumerate(("Modrinth", "CurseForge", "Kurulu Modlar")):
            btn = QPushButton(label)
            btn.setProperty("class", "IconToolBtn")
            btn.setFixedHeight(28)
            btn.setStyleSheet("padding: 0 10px; font-size: 12px;")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, i=idx: self._switch_subtab(i))
            tabs_row.addWidget(btn)
            self._subtab_btns.append(btn)

        tabs_row.addStretch()

        open_btn = QPushButton(" mods")
        open_btn.setIcon(make_icon("folder", "#eef1f4", 14))
        open_btn.setIconSize(QSize(14, 14))
        open_btn.setProperty("class", "IconToolBtn")
        open_btn.setFixedHeight(28)
        open_btn.setStyleSheet("padding: 0 8px; font-size: 11.5px;")
        open_btn.setToolTip("mods klasörünü aç")
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(self._open_mods_folder)
        tabs_row.addWidget(open_btn)
        root.addLayout(tabs_row)

        # Shared status line
        self.status_lbl = QLabel("Modrinth ve CurseForge üzerinde API anahtarı olmadan doğrudan mod arayabilir ve kurabilirsin.")
        self.status_lbl.setProperty("class", "MutedText")
        self.status_lbl.setWordWrap(True)
        root.addWidget(self.status_lbl)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_search_tab("modrinth"))
        self._stack.addWidget(self._build_search_tab("curseforge"))
        self._stack.addWidget(self._build_installed_tab())
        root.addWidget(self._stack, 1)

    def _build_search_tab(self, source: str) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(6)

        search_input = QLineEdit()
        search_input.setPlaceholderText(
            "Mod ara (ör. Sodium, Iris, JEI)..." if source == "modrinth" else "CurseForge'da mod ara..."
        )
        search_input.returnPressed.connect(lambda s=source: self._run_search(s))
        bar.addWidget(search_input, 1)

        mc_input = QLineEdit()
        mc_input.setPlaceholderText("MC (1.21.4)")
        mc_input.setFixedWidth(92)
        mc_input.returnPressed.connect(lambda s=source: self._run_search(s))
        bar.addWidget(mc_input)

        loader_combo = QComboBox()
        loader_combo.addItem("Tüm Yükleyiciler", "all")
        loader_combo.addItem("Fabric", "fabric")
        loader_combo.addItem("Forge", "forge")
        loader_combo.addItem("NeoForge", "neoforge")
        loader_combo.addItem("Quilt", "quilt")
        loader_combo.setFixedWidth(142)
        bar.addWidget(loader_combo)

        search_btn = QPushButton(" Ara")
        search_btn.setIcon(make_icon("refresh", "#ffffff", 14))
        search_btn.setIconSize(QSize(14, 14))
        search_btn.setProperty("class", "PrimaryBtn")
        search_btn.setFixedHeight(32)
        search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_btn.clicked.connect(lambda checked=False, s=source: self._run_search(s))
        bar.addWidget(search_btn)
        layout.addLayout(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        cards_w = QWidget()
        cards_l = QVBoxLayout(cards_w)
        cards_l.setContentsMargins(0, 2, 4, 2)
        cards_l.setSpacing(8)
        scroll.setWidget(cards_w)
        layout.addWidget(scroll, 1)

        # Google-style pagination bar
        pager_row = QHBoxLayout()
        pager_row.setContentsMargins(0, 2, 0, 0)
        pager_row.setSpacing(4)
        pager_info = QLabel("")
        pager_info.setProperty("class", "MutedText")
        pager_row.addWidget(pager_info)
        pager_row.addStretch()
        pager_buttons_layout = QHBoxLayout()
        pager_buttons_layout.setSpacing(4)
        pager_row.addLayout(pager_buttons_layout)
        layout.addLayout(pager_row)

        if source == "modrinth":
            self.mr_search_input = search_input
            self.mr_mc_input = mc_input
            self.mr_loader_combo = loader_combo
            self.mr_search_btn = search_btn
            self.mr_scroll = scroll
            self.mr_cards_layout = cards_l
            self.mr_pager_info = pager_info
            self.mr_pager_buttons = pager_buttons_layout
            self._show_placeholder(cards_l, "Popüler modları görmek veya aramak için 'Ara' butonuna tıkla.")
        else:
            self.cf_search_input = search_input
            self.cf_mc_input = mc_input
            self.cf_loader_combo = loader_combo
            self.cf_search_btn = search_btn
            self.cf_scroll = scroll
            self.cf_cards_layout = cards_l
            self.cf_pager_info = pager_info
            self.cf_pager_buttons = pager_buttons_layout
            self._render_cf_key_notice()

        return page

    def _build_installed_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(6)
        self.installed_count_lbl = QLabel("Kurulu modlar taranıyor...")
        self.installed_count_lbl.setProperty("class", "MutedText")
        top.addWidget(self.installed_count_lbl, 1)

        refresh_btn = QPushButton(" Yenile")
        refresh_btn.setIcon(make_icon("refresh", "#eef1f4", 14))
        refresh_btn.setIconSize(QSize(14, 14))
        refresh_btn.setProperty("class", "SecondaryBtn")
        refresh_btn.setFixedHeight(28)
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self.refresh_installed_mods)
        top.addWidget(refresh_btn)
        layout.addLayout(top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        cards_w = QWidget()
        self.installed_mods_layout = QVBoxLayout(cards_w)
        self.installed_mods_layout.setContentsMargins(0, 2, 4, 2)
        self.installed_mods_layout.setSpacing(6)
        scroll.setWidget(cards_w)
        layout.addWidget(scroll, 1)
        return page

    # ------------------------------------------------------------------
    # Public hooks
    # ------------------------------------------------------------------
    def on_tab_activated(self) -> None:
        """Called when the user clicks the main hub's Modlar tab."""
        self.sync_defaults_from_selected()
        self.refresh_installed_mods()
        if not self._has_loaded_initial_modrinth:
            self._has_loaded_initial_modrinth = True
            self._run_search("modrinth")

    def sync_defaults_from_selected(self) -> None:
        if not self._get_default_mc_and_loader:
            return
        mc_ver, loader = self._get_default_mc_and_loader()
        if mc_ver and not self.mr_mc_input.text().strip():
            self.mr_mc_input.setText(mc_ver)
        if mc_ver and not self.cf_mc_input.text().strip():
            self.cf_mc_input.setText(mc_ver)
        if loader:
            for combo in (self.mr_loader_combo, self.cf_loader_combo):
                idx = combo.findData(loader.lower())
                if idx >= 0 and combo.currentIndex() == 0:
                    combo.setCurrentIndex(idx)

    def notify_api_key_changed(self) -> None:
        current_key = self._get_curseforge_key().strip()
        if current_key == self._last_curseforge_key:
            return
        self._last_curseforge_key = current_key
        self._has_loaded_initial_curseforge = False
        self._render_pagination("curseforge", 1, 0)
        self._render_cf_key_notice()

    def stop_all_workers(self) -> None:
        for w in list(self._active_workers):
            if w.isRunning():
                w.requestInterruption()
                w.wait(1500)
        self._active_workers.clear()

    # ------------------------------------------------------------------
    # Internal UI helpers
    # ------------------------------------------------------------------
    def _track_worker(self, worker: QThread) -> None:
        self._active_workers.add(worker)
        worker.finished.connect(lambda w=worker: self._active_workers.discard(w))

    def _switch_subtab(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        for i, btn in enumerate(self._subtab_btns):
            if i == index:
                btn.setStyleSheet(
                    "padding: 0 10px; font-size: 12px; background-color: #9C27B0; "
                    "border: 1px solid #C084FC; color: #ffffff; font-weight: 700;"
                )
            else:
                btn.setStyleSheet("padding: 0 10px; font-size: 12px;")
        if index == 1 and not self._has_loaded_initial_curseforge:
            self._has_loaded_initial_curseforge = True
            self.sync_defaults_from_selected()
            self._run_search("curseforge", page=1)
        elif index == 2:
            self.refresh_installed_mods()

    @staticmethod
    def _clear_layout(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _show_placeholder(self, layout: QVBoxLayout, text: str) -> None:
        self._clear_layout(layout)
        lbl = QLabel(text)
        lbl.setProperty("class", "MutedText")
        lbl.setWordWrap(True)
        layout.addWidget(lbl)
        layout.addStretch()

    def _render_cf_key_notice(self) -> None:
        self._show_placeholder(
            self.cf_cards_layout,
            "Popüler CurseForge modlarını görmek veya aramak için 'Ara' butonuna tıkla (HMZLauncher proxy ile anahtarsız çalışır).",
        )

    def _open_mods_folder(self) -> None:
        try:
            mods_dir = get_mods_dir(self._get_game_dir())
            if os.name == "nt":
                os.startfile(str(mods_dir))
            else:
                webbrowser.open(mods_dir.as_uri())
        except Exception as exc:
            self.status_lbl.setText(f"mods klasörü açılamadı: {exc}")

    # ------------------------------------------------------------------
    # Search & Install
    # ------------------------------------------------------------------
    def _run_search(self, source: str, page: int = 1) -> None:
        target_page = max(1, int(page))
        offset = (target_page - 1) * self._page_size
        self._page_state[source]["page"] = target_page

        if source == "curseforge":
            api_key = self._get_curseforge_key().strip()
            query = self.cf_search_input.text().strip()
            mc_ver = self.cf_mc_input.text().strip()
            loader = str(self.cf_loader_combo.currentData() or "all")
            btn = self.cf_search_btn
            layout = self.cf_cards_layout
        else:
            api_key = ""
            query = self.mr_search_input.text().strip()
            mc_ver = self.mr_mc_input.text().strip()
            loader = str(self.mr_loader_combo.currentData() or "all")
            btn = self.mr_search_btn
            layout = self.mr_cards_layout

        btn.setEnabled(False)
        self._show_placeholder(layout, f"{source.title()} üzerinde sayfa {target_page} yükleniyor...")
        self.status_lbl.setText(f"{source.title()} aranıyor (Sayfa {target_page})...")

        worker = _ModSearchWorker(
            source,
            query,
            mc_ver,
            loader,
            api_key=api_key,
            limit=self._page_size,
            offset=offset,
        )
        worker.loaded.connect(self._on_search_loaded)
        worker.failed.connect(self._on_search_failed)
        self._track_worker(worker)
        worker.start()

    def _clear_hbox(self, layout: QHBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _render_pagination(self, source: str, page: int, total_hits: int) -> None:
        pager_info = self.cf_pager_info if source == "curseforge" else self.mr_pager_info
        pager_layout = self.cf_pager_buttons if source == "curseforge" else self.mr_pager_buttons
        self._clear_hbox(pager_layout)

        total_pages = max(1, math.ceil(total_hits / self._page_size)) if total_hits > 0 else 1
        page = max(1, min(page, total_pages))
        self._page_state[source] = {"page": page, "total_hits": total_hits, "total_pages": total_pages}

        if total_hits <= 0:
            pager_info.setText("")
            return

        pager_info.setText(f"Sayfa {page} / {total_pages:,} (toplam {total_hits:,} mod)".replace(",", "."))

        def _add_nav_btn(label: str, target_p: int, enabled: bool = True, active: bool = False) -> None:
            b = QPushButton(label)
            b.setProperty("class", "IconToolBtn")
            b.setFixedHeight(26)
            b.setEnabled(enabled)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if active:
                b.setStyleSheet(
                    "padding: 0 8px; font-size: 11.5px; background-color: #9C27B0; "
                    "border: 1px solid #C084FC; color: #ffffff; font-weight: 700;"
                )
            else:
                b.setStyleSheet("padding: 0 8px; font-size: 11.5px;")
            b.clicked.connect(lambda checked=False, s=source, p=target_p: self._run_search(s, page=p))
            pager_layout.addWidget(b)

        _add_nav_btn("‹ Önceki", page - 1, enabled=page > 1)

        # Google-style sliding window of page numbers
        win_start = max(1, page - 2)
        win_end = min(total_pages, win_start + 4)
        win_start = max(1, win_end - 4)

        if win_start > 1:
            _add_nav_btn("1", 1, active=(page == 1))
            if win_start > 2:
                dots = QLabel("…")
                dots.setProperty("class", "MutedText")
                pager_layout.addWidget(dots)

        for p_num in range(win_start, win_end + 1):
            _add_nav_btn(str(p_num), p_num, active=(p_num == page))

        if win_end < total_pages:
            if win_end < total_pages - 1:
                dots = QLabel("…")
                dots.setProperty("class", "MutedText")
                pager_layout.addWidget(dots)
            _add_nav_btn(str(total_pages), total_pages, active=(page == total_pages))

        _add_nav_btn("Sonraki ›", page + 1, enabled=page < total_pages)

    def _on_search_loaded(self, source: str, page_data: object) -> None:
        btn = self.cf_search_btn if source == "curseforge" else self.mr_search_btn
        layout = self.cf_cards_layout if source == "curseforge" else self.mr_cards_layout
        scroll = self.cf_scroll if source == "curseforge" else self.mr_scroll
        btn.setEnabled(True)

        if not isinstance(page_data, ModSearchPage) or not page_data.results:
            self._show_placeholder(layout, "Bu filtrelerle eşleşen mod bulunamadı.")
            self._render_pagination(source, 1, 0)
            self.status_lbl.setText(f"{source.title()}: 0 sonuç.")
            return

        self._clear_layout(layout)
        urls_to_fetch: list[str] = []
        seen_urls: set[str] = set()
        for mod in page_data.results:
            card = self._make_result_card(mod)
            layout.addWidget(card)
            u = mod.icon_url.strip()
            if u and u.startswith("https://") and u not in self._icon_cache and u not in seen_urls:
                seen_urls.add(u)
                urls_to_fetch.append(u)
        layout.addStretch()
        scroll.verticalScrollBar().setValue(0)
        if urls_to_fetch:
            self._fetch_icons(urls_to_fetch)

        current_page = (page_data.offset // max(1, page_data.limit)) + 1
        self._render_pagination(source, current_page, page_data.total_hits)
        total_fmt = f"{page_data.total_hits:,}".replace(",", ".")
        self.status_lbl.setText(
            f"{source.title()}: {len(page_data.results)} mod gösteriliyor (toplam {total_fmt}, Sayfa {current_page})."
        )

    def _on_search_failed(self, source: str, error: str) -> None:
        btn = self.cf_search_btn if source == "curseforge" else self.mr_search_btn
        layout = self.cf_cards_layout if source == "curseforge" else self.mr_cards_layout
        btn.setEnabled(True)
        self._show_placeholder(layout, f"Arama başarısız: {error}")
        self.status_lbl.setText(f"{source.title()} hatası: {error}")
        self.log_message.emit(f"[Modlar/{source}] Hata: {error}")

    def _fetch_icons(self, urls: list[str]) -> None:
        worker = _IconFetchWorker(urls)
        worker.fetched.connect(self._on_icon_fetched)
        self._track_worker(worker)
        worker.start()

    def _on_icon_fetched(self, url: str, data: bytes) -> None:
        pm = _make_rounded_pixmap(data, size=48, radius=8)
        if pm is None:
            return
        self._icon_cache[url] = pm
        targets = self._icon_targets.pop(url, [])
        for lbl in targets:
            if sip.isdeleted(lbl):
                continue
            try:
                lbl.setPixmap(pm)
            except RuntimeError:
                pass

    def _make_result_card(self, mod: ModSearchResult) -> QFrame:
        card = QFrame()
        card.setProperty("class", "NoticeItem")
        row = QHBoxLayout(card)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(10)

        # Mod icon (cached or async-loaded from Modrinth / CurseForge)
        icon_lbl = QLabel()
        icon_lbl.setFixedSize(48, 48)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet(
            "background-color: rgba(20, 23, 27, 0.9); "
            "border: 1px solid rgba(118, 124, 130, 0.35); border-radius: 8px;"
        )
        u = mod.icon_url.strip()
        if u and u in self._icon_cache:
            icon_lbl.setPixmap(self._icon_cache[u])
        else:
            icon_lbl.setPixmap(self._placeholder_icon_pm)
            if u and u.startswith("https://"):
                self._icon_targets.setdefault(u, []).append(icon_lbl)
        row.addWidget(icon_lbl, 0, Qt.AlignmentFlag.AlignTop)

        info = QVBoxLayout()
        info.setSpacing(3)

        title_lbl = QLabel(mod.title)
        title_lbl.setProperty("class", "CardTitle")
        info.addWidget(title_lbl)

        meta_parts = [mod.author, f"{_format_downloads(mod.downloads)} indirme"]
        if mod.loaders:
            meta_parts.append(", ".join(x.title() for x in mod.loaders[:4]))
        meta_lbl = QLabel(" • ".join(meta_parts))
        meta_lbl.setStyleSheet("color: #C084FC; font-size: 11px; font-weight: 600;")
        info.addWidget(meta_lbl)

        if mod.description:
            desc_lbl = QLabel(mod.description[:180] + ("..." if len(mod.description) > 180 else ""))
            desc_lbl.setWordWrap(True)
            desc_lbl.setProperty("class", "MutedText")
            info.addWidget(desc_lbl)

        row.addLayout(info, 1)

        btns = QVBoxLayout()
        btns.setSpacing(4)
        if mod.allow_direct_download:
            install_btn = QPushButton(" Kur")
            install_btn.setIcon(make_icon("download", "#ffffff", 13))
            install_btn.setIconSize(QSize(13, 13))
            install_btn.setProperty("class", "PrimaryBtn")
            install_btn.setFixedWidth(88)
            install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            install_btn.clicked.connect(lambda checked=False, m=mod, b=install_btn: self._install_mod(m, b))
            btns.addWidget(install_btn)
        else:
            ext_btn = QPushButton("Sayfa")
            ext_btn.setProperty("class", "SecondaryBtn")
            ext_btn.setFixedWidth(88)
            ext_btn.setToolTip("3. parti indirme kapalı; tarayıcıdan aç")
            ext_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            ext_btn.clicked.connect(lambda checked=False, u=mod.page_url: self._open_external(u))
            btns.addWidget(ext_btn)

        web_btn = QPushButton("Detay")
        web_btn.setProperty("class", "SecondaryBtn")
        web_btn.setFixedWidth(88)
        web_btn.setFixedHeight(26)
        web_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        web_btn.clicked.connect(lambda checked=False, u=mod.page_url: self._open_external(u))
        btns.addWidget(web_btn)
        btns.addStretch()

        row.addLayout(btns)
        return card

    @staticmethod
    def _open_external(url: str) -> None:
        if url.startswith("https://"):
            webbrowser.open(url)

    @staticmethod
    def _update_install_button(
        btn: QPushButton | None,
        *,
        text: str | None = None,
        enabled: bool | None = None,
    ) -> None:
        if btn is None or sip.isdeleted(btn):
            return
        try:
            if enabled is not None:
                btn.setEnabled(enabled)
            if text is not None:
                btn.setText(text)
        except RuntimeError:
            pass

    def _install_mod(self, mod: ModSearchResult, btn: QPushButton) -> None:
        if mod.source == "curseforge":
            mc_ver = self.cf_mc_input.text().strip()
            loader = str(self.cf_loader_combo.currentData() or "all")
            api_key = self._get_curseforge_key().strip()
        else:
            mc_ver = self.mr_mc_input.text().strip()
            loader = str(self.mr_loader_combo.currentData() or "all")
            api_key = ""

        btn.setEnabled(False)
        btn.setText("...")
        self.status_lbl.setText(f"'{mod.title}' kuruluyor...")
        self.log_message.emit(f"[Modlar/{mod.source}] Kurulum başladı: {mod.title} ({mc_ver or 'tümü'} / {loader})")

        worker = _ModInstallWorker(
            result=mod,
            game_dir=self._get_game_dir(),
            game_version=mc_ver,
            loader=loader,
            api_key=api_key,
        )
        worker.status.connect(lambda s: self.status_lbl.setText(s))
        worker.installed.connect(lambda title, names, b=btn: self._on_mod_installed(title, names, b))
        worker.blocked_cf.connect(lambda title, msg, url, b=btn: self._on_cf_blocked(title, msg, url, b))
        worker.failed.connect(lambda title, err, b=btn: self._on_mod_install_failed(title, err, b))
        self._track_worker(worker)
        worker.start()

    def _on_mod_installed(self, title: str, names: list, btn: QPushButton) -> None:
        self._update_install_button(btn, text=" Kuruldu", enabled=True)
        summary = ", ".join(names[:3]) + (f" (+{len(names) - 3})" if len(names) > 3 else "")
        self.status_lbl.setText(f"Kuruldu: {title} → {summary}")
        self.log_message.emit(f"[Modlar] Kuruldu: {title} ({summary})")
        self.refresh_installed_mods()

    def _on_cf_blocked(self, title: str, msg: str, url: str, btn: QPushButton) -> None:
        self._update_install_button(btn, text="Sayfa", enabled=True)
        self.status_lbl.setText(f"{title}: {msg}")
        self.log_message.emit(f"[Modlar/curseforge] {title}: {msg}")
        if url and url.startswith("https://"):
            reply = QMessageBox.question(
                self,
                "3. Parti İndirme Kapalı",
                f"{title}\n\n{msg}\n\nModun CurseForge sayfası tarayıcıda açılsın mı?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                webbrowser.open(url)

    def _on_mod_install_failed(self, title: str, error: str, btn: QPushButton) -> None:
        self._update_install_button(btn, text=" Kur", enabled=True)
        self.status_lbl.setText(f"Kurulum hatası ({title}): {error}")
        self.log_message.emit(f"[Modlar] Kurulum hatası ({title}): {error}")

    # ------------------------------------------------------------------
    # Local installed mods/ manager
    # ------------------------------------------------------------------
    def refresh_installed_mods(self) -> None:
        self._clear_layout(self.installed_mods_layout)
        try:
            mods = list_installed_mods(self._get_game_dir())
        except Exception as exc:
            self.installed_count_lbl.setText(f"mods klasörü okunamadı: {exc}")
            return

        enabled_count = sum(1 for m in mods if m.enabled)
        self.installed_count_lbl.setText(f"{len(mods)} mod dosyası ({enabled_count} etkin)")

        if not mods:
            self._show_placeholder(
                self.installed_mods_layout,
                "Henüz mods klasöründe kurulu mod yok. Modrinth veya CurseForge sekmesinden hemen ekleyebilirsin.",
            )
            return

        for m in mods:
            self.installed_mods_layout.addWidget(self._make_installed_card(m))
        self.installed_mods_layout.addStretch()

    def _make_installed_card(self, mod: InstalledMod) -> QFrame:
        card = QFrame()
        card.setProperty("class", "NoticeItem")
        row = QHBoxLayout(card)
        row.setContentsMargins(10, 7, 10, 7)
        row.setSpacing(8)

        info = QVBoxLayout()
        info.setSpacing(1)
        name_lbl = QLabel(mod.filename)
        name_lbl.setStyleSheet(
            f"font-weight: 600; font-size: 12px; color: {'#eef1f4' if mod.enabled else '#8b949e'};"
        )
        info.addWidget(name_lbl)

        state = "Etkin" if mod.enabled else "Devre dışı"
        sub_lbl = QLabel(f"{state} • {_format_size(mod.size_bytes)}")
        sub_lbl.setProperty("class", "MutedText")
        info.addWidget(sub_lbl)
        row.addLayout(info, 1)

        toggle_btn = QPushButton("Kapat" if mod.enabled else "Aç")
        toggle_btn.setProperty("class", "SecondaryBtn")
        toggle_btn.setFixedWidth(64)
        toggle_btn.setFixedHeight(26)
        toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        toggle_btn.clicked.connect(lambda checked=False, p=mod.path: self._toggle_mod(p))
        row.addWidget(toggle_btn)

        del_btn = QPushButton()
        del_btn.setIcon(make_icon("trash", "#fecaca", 14))
        del_btn.setIconSize(QSize(14, 14))
        del_btn.setProperty("class", "DangerBtn")
        del_btn.setFixedSize(30, 26)
        del_btn.setToolTip("Mod dosyasını sil")
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(lambda checked=False, p=mod.path: self._delete_mod(p))
        row.addWidget(del_btn)
        return card

    def _toggle_mod(self, path: Path) -> None:
        try:
            new_path = toggle_installed_mod(path, self._get_game_dir())
            self.log_message.emit(f"[Modlar] Durum değiştirildi: {new_path.name}")
            self.refresh_installed_mods()
        except ModManagerError as exc:
            self.status_lbl.setText(str(exc))

    def _delete_mod(self, path: Path) -> None:
        reply = QMessageBox.question(
            self,
            "Modu Sil",
            f"'{path.name}' dosyasını mods klasöründen kalıcı olarak silmek istiyor musun?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            remove_installed_mod(path, self._get_game_dir())
            self.log_message.emit(f"[Modlar] Silindi: {path.name}")
            self.refresh_installed_mods()
        except ModManagerError as exc:
            self.status_lbl.setText(str(exc))
