"""Authentic Legacy Launcher in-panel 'Hesap ekle' & account management widget (zero emojis)."""

from __future__ import annotations

import webbrowser

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from hmzlauncher.core.accounts import Account, AccountManager
from hmzlauncher.core.auth import (
    MINECRAFT_STORE_URL,
    MS_REDIRECT_URI,
    AuthError,
    ElyByOAuthSession,
    MicrosoftLoginSession,
    create_offline_account,
)
from hmzlauncher.ui.icons import (
    get_asset_path,
    make_elyby_badge,
    make_icon,
    make_microsoft_badge,
    make_round_badge_icon,
)
from hmzlauncher.ui.workers import ElyByLoginWorker, ElyByOAuthWorker, MicrosoftLoginWorker


class AccountPanelWidget(QWidget):
    """Embeddable Legacy Launcher 'Hesap ekle' + 'Hesapları yönet' panel matching Legacy Launcher 1:1."""

    account_created = pyqtSignal(object)          # Account
    ms_client_id_updated = pyqtSignal(str)
    accounts_changed = pyqtSignal(str)            # selected_account_id
    closed = pyqtSignal()                         # return to main login card

    def __init__(
        self,
        account_manager: AccountManager | None = None,
        ms_client_id: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.account_manager = account_manager
        self.ms_client_id = ms_client_id
        self._ely_worker: ElyByLoginWorker | None = None
        self._ely_oauth_worker: ElyByOAuthWorker | None = None
        self._ely_oauth_session: ElyByOAuthSession | None = None
        self._ms_worker: MicrosoftLoginWorker | None = None
        self._ms_session: MicrosoftLoginSession | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # Legacy Top Header: [←] Hesap ekle
        header = QHBoxLayout()
        header.setSpacing(10)
        self.back_btn = QPushButton()
        self.back_btn.setIcon(make_icon("arrow_left", "#dcdfe3", 17))
        self.back_btn.setIconSize(QSize(17, 17))
        self.back_btn.setProperty("class", "IconToolBtn")
        self.back_btn.setFixedSize(30, 30)
        self.back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.clicked.connect(self._on_back)
        header.addWidget(self.back_btn)

        self.title_label = QLabel("Hesap ekle")
        self.title_label.setProperty("class", "PanelHeading")
        header.addWidget(self.title_label)
        header.addStretch()
        root.addLayout(header)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        self.stack.addWidget(self._build_menu_page())       # 0: 5 Legacy options
        self.stack.addWidget(self._build_elyby_page())      # 1: Ely.by
        self.stack.addWidget(self._build_microsoft_page())  # 2: Microsoft
        self.stack.addWidget(self._build_offline_page())    # 3: Bedava (şifresiz)
        self.stack.addWidget(self._build_help_page())       # 4: Yardım
        self.stack.addWidget(self._build_manage_page())     # 5: Kayıtlı hesapları yönet

    def show_add_menu(self) -> None:
        self._stop_oauth_sessions()
        self.offline_status.clear()
        self.ely_status.clear()
        self.ms_status.clear()
        self._update_manage_btn_visibility()
        self._go_to(0, "Hesap ekle")

    def show_manage_accounts(self, active_account_id: str = "") -> None:
        self._stop_oauth_sessions()
        self._refresh_manage_list(active_account_id)
        self._go_to(5, "Hesapları yönet")

    def set_ms_client_id(self, client_id: str) -> None:
        self.ms_client_id = client_id
        self.ms_client_input.setText(client_id)

    # ------------------------------------------------------------------
    # Pages
    # ------------------------------------------------------------------
    def _build_menu_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        options = [
            (make_elyby_badge(30), "  Ely.by kostüm sistemi", lambda: self._go_to(1, "Ely.by girişi")),
            (make_microsoft_badge(30), "  Microsoft", lambda: self._go_to(2, "Microsoft girişi")),
            (make_round_badge_icon("gift", "#5a5f64", "#f0f3f6", 30), "  Buy Minecraft", self._open_buy_minecraft),
            (make_round_badge_icon("user", "#5a5f64", "#f0f3f6", 30), "  Bedava (şifresiz)", lambda: self._go_to(3, "Bedava (şifresiz)")),
            (make_round_badge_icon("info", "#666b70", "#f0f3f6", 30), "  Kafam karıştı... Yardım et.", lambda: self._go_to(4, "Yardım")),
        ]

        for icon, text, handler in options:
            btn = QPushButton(text)
            btn.setIcon(icon)
            btn.setIconSize(QSize(30, 30))
            btn.setFixedHeight(46)
            btn.setProperty("class", "AuthOptionBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(handler)
            layout.addWidget(btn)

        layout.addStretch()

        self.manage_existing_btn = QPushButton(" Kayıtlı hesapları yönet / sil")
        self.manage_existing_btn.setIcon(make_icon("user", "#dcdfe3", 15))
        self.manage_existing_btn.setIconSize(QSize(15, 15))
        self.manage_existing_btn.setProperty("class", "SecondaryBtn")
        self.manage_existing_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.manage_existing_btn.clicked.connect(lambda: self.show_manage_accounts())
        layout.addWidget(self.manage_existing_btn)
        self._update_manage_btn_visibility()
        return page

    def _build_elyby_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        desc = QLabel(
            "Tarayıcınız üzerinden resmi Ely.by OAuth2 (PKCE) sayfasıyla şifrenizi başlatıcıya yazmadan güvenle giriş yapın."
        )
        desc.setWordWrap(True)
        desc.setProperty("class", "MutedText")
        layout.addWidget(desc)

        self.ely_oauth_btn = QPushButton("  Tarayıcı ile Ely.by Girişi Yap")
        self.ely_oauth_btn.setIcon(make_elyby_badge(22))
        self.ely_oauth_btn.setIconSize(QSize(22, 22))
        self.ely_oauth_btn.setObjectName("PlayButton")
        self.ely_oauth_btn.setFixedHeight(42)
        self.ely_oauth_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ely_oauth_btn.clicked.connect(self._start_elyby_oauth)
        layout.addWidget(self.ely_oauth_btn)

        self.ely_status = QLabel("")
        self.ely_status.setWordWrap(True)
        self.ely_status.setStyleSheet("color: #fca5a5; font-size: 12px;")
        layout.addWidget(self.ely_status)

        # Collapsible password fallback
        self.ely_toggle_pwd_btn = QPushButton("Şifre ile doğrudan giriş yap (Alternatif)")
        self.ely_toggle_pwd_btn.setProperty("class", "SecondaryBtn")
        self.ely_toggle_pwd_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ely_toggle_pwd_btn.clicked.connect(self._toggle_ely_pwd_box)
        layout.addWidget(self.ely_toggle_pwd_btn)

        self.ely_pwd_box = QWidget()
        pwd_layout = QVBoxLayout(self.ely_pwd_box)
        pwd_layout.setContentsMargins(0, 4, 0, 0)
        pwd_layout.setSpacing(6)

        self.ely_login_input = QLineEdit()
        self.ely_login_input.setPlaceholderText("E-posta veya kullanıcı adı")
        pwd_layout.addWidget(self.ely_login_input)

        self.ely_pass_input = QLineEdit()
        self.ely_pass_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.ely_pass_input.setPlaceholderText("Şifre")
        self.ely_pass_input.returnPressed.connect(self._submit_elyby)
        pwd_layout.addWidget(self.ely_pass_input)

        self.ely_totp_label = QLabel("2FA Doğrulama Kodu")
        self.ely_totp_input = QLineEdit()
        self.ely_totp_input.setPlaceholderText("6 haneli TOTP kodu")
        self.ely_totp_label.hide()
        self.ely_totp_input.hide()
        pwd_layout.addWidget(self.ely_totp_label)
        pwd_layout.addWidget(self.ely_totp_input)

        self.ely_submit_btn = QPushButton("Şifre ile Giriş Yap")
        self.ely_submit_btn.setProperty("class", "PrimaryBtn")
        self.ely_submit_btn.setFixedHeight(36)
        self.ely_submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ely_submit_btn.clicked.connect(self._submit_elyby)
        pwd_layout.addWidget(self.ely_submit_btn)

        self.ely_pwd_box.hide()
        layout.addWidget(self.ely_pwd_box)

        layout.addStretch()
        return page

    def _build_microsoft_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        desc = QLabel(
            "Resmi Microsoft / Xbox hesabınızla tarayıcı üzerinden güvenle giriş yapın. Giriş tamamlandığında HMZLauncher hesabınızı otomatik ekler."
        )
        desc.setWordWrap(True)
        desc.setProperty("class", "MutedText")
        layout.addWidget(desc)

        self.ms_start_btn = QPushButton("  Tarayıcı ile Microsoft Girişi Yap")
        self.ms_start_btn.setIcon(make_microsoft_badge(20))
        self.ms_start_btn.setIconSize(QSize(20, 20))
        self.ms_start_btn.setObjectName("PlayButton")
        self.ms_start_btn.setFixedHeight(42)
        self.ms_start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ms_start_btn.clicked.connect(self._start_microsoft_login)
        layout.addWidget(self.ms_start_btn)

        self.ms_status = QLabel("")
        self.ms_status.setWordWrap(True)
        self.ms_status.setStyleSheet("color: #fde68a; font-size: 12px;")
        layout.addWidget(self.ms_status)

        # Hidden optional custom Client ID input (keeps compatibility with Settings sync)
        self.ms_client_input = QLineEdit(self.ms_client_id)
        self.ms_client_input.hide()

        layout.addStretch()
        return page

    def _build_offline_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        desc = QLabel(
            "Şifre olmadan yerel kullanıcı adı belirleyin. Tek oyunculu dünyalar ve offline sunucular için uygundur."
        )
        desc.setWordWrap(True)
        desc.setProperty("class", "MutedText")
        layout.addWidget(desc)

        layout.addWidget(QLabel("Kullanıcı adı"))
        self.offline_name_input = QLineEdit()
        self.offline_name_input.setPlaceholderText("Örn: Steve_TR (3-16 karakter)")
        self.offline_name_input.returnPressed.connect(self._submit_offline)
        layout.addWidget(self.offline_name_input)

        self.offline_status = QLabel("")
        self.offline_status.setWordWrap(True)
        self.offline_status.setStyleSheet("color: #fca5a5; font-size: 12px;")
        layout.addWidget(self.offline_status)

        layout.addStretch()

        btn = QPushButton("Hesabı kaydet")
        btn.setObjectName("PlayButton")
        btn.setFixedHeight(40)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(self._submit_offline)
        layout.addWidget(btn)
        return page

    def _build_help_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        card = QFrame()
        card.setProperty("class", "NoticeItem")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(12, 10, 12, 10)

        help_text = QLabel(
            "<b>Ely.by kostüm sistemi:</b> Ücretsiz Ely.by hesabınızla özel skin ve pelerin kullanırsınız.<br><br>"
            "<b>Microsoft:</b> Satın alınmış resmi Minecraft Java Edition hesabınızla tüm orijinal sunuculara girersiniz.<br><br>"
            "<b>Buy Minecraft:</b> Resmi Minecraft mağazasını tarayıcıda açar.<br><br>"
            "<b>Bedava (şifresiz):</b> Şifresiz yerel kullanıcı adıyla anında oynarsınız."
        )
        help_text.setWordWrap(True)
        help_text.setTextFormat(Qt.TextFormat.RichText)
        c_layout.addWidget(help_text)

        layout.addWidget(card)
        layout.addStretch()

        ok_btn = QPushButton("Geri dön")
        ok_btn.setProperty("class", "SecondaryBtn")
        ok_btn.setFixedHeight(36)
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.clicked.connect(lambda: self._go_to(0, "Hesap ekle"))
        layout.addWidget(ok_btn)
        return page

    def _build_manage_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        self.manage_list = QListWidget()
        layout.addWidget(self.manage_list, 1)

        row = QHBoxLayout()
        row.setSpacing(6)
        use_btn = QPushButton("Seç")
        use_btn.setProperty("class", "PrimaryBtn")
        use_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        use_btn.clicked.connect(self._select_managed_account)
        row.addWidget(use_btn, 1)

        del_btn = QPushButton("Sil")
        del_btn.setProperty("class", "DangerBtn")
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(self._delete_managed_account)
        row.addWidget(del_btn)
        layout.addLayout(row)

        add_new_btn = QPushButton(" Yeni hesap ekle")
        add_new_btn.setIcon(make_icon("plus", "#eef1f4", 15))
        add_new_btn.setIconSize(QSize(15, 15))
        add_new_btn.setProperty("class", "SecondaryBtn")
        add_new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_new_btn.clicked.connect(self.show_add_menu)
        layout.addWidget(add_new_btn)
        return page

    # ------------------------------------------------------------------
    # Handlers
    # ------------------------------------------------------------------
    def _update_manage_btn_visibility(self) -> None:
        has_accounts = bool(self.account_manager and self.account_manager.accounts)
        self.manage_existing_btn.setVisible(has_accounts)

    def _refresh_manage_list(self, active_id: str = "") -> None:
        self.manage_list.clear()
        if not self.account_manager:
            return
        for acc in self.account_manager.accounts:
            is_active = acc.id == active_id
            prefix = "[Aktif] " if is_active else ""
            item = QListWidgetItem(f"{prefix}{acc.username} ({acc.type_label})")
            item.setIcon(make_icon("user", "#c084fc" if is_active else "#aeb5bc", 15))
            item.setData(Qt.ItemDataRole.UserRole, acc.id)
            self.manage_list.addItem(item)

    def _select_managed_account(self) -> None:
        item = self.manage_list.currentItem()
        if not item:
            return
        acc_id = item.data(Qt.ItemDataRole.UserRole)
        if acc_id:
            self.accounts_changed.emit(acc_id)
            self.closed.emit()

    def _delete_managed_account(self) -> None:
        if not self.account_manager:
            return
        item = self.manage_list.currentItem()
        if not item:
            return
        acc_id = item.data(Qt.ItemDataRole.UserRole)
        if not acc_id:
            return
        self.account_manager.remove(acc_id)
        next_id = self.account_manager.accounts[0].id if self.account_manager.accounts else ""
        self._refresh_manage_list(next_id)
        self._update_manage_btn_visibility()
        self.accounts_changed.emit(next_id)
        if not self.account_manager.accounts:
            self.show_add_menu()

    def _go_to(self, index: int, title: str) -> None:
        self.title_label.setText(title)
        self.stack.setCurrentIndex(index)

    def _on_back(self) -> None:
        idx = self.stack.currentIndex()
        if idx in (0, 5):
            self._stop_oauth_sessions()
            self.closed.emit()
        else:
            self._stop_oauth_sessions()
            self.ely_oauth_btn.setEnabled(True)
            self.ms_start_btn.setEnabled(True)
            self._go_to(0, "Hesap ekle")

    def _stop_oauth_sessions(self) -> None:
        if self._ms_session is not None:
            self._ms_session.stop_local_server()
            self._ms_session = None
        if self._ely_oauth_session is not None:
            self._ely_oauth_session.stop_local_server()
            self._ely_oauth_session = None

    def _toggle_ely_pwd_box(self) -> None:
        visible = not self.ely_pwd_box.isVisible()
        self.ely_pwd_box.setVisible(visible)

    def _start_elyby_oauth(self) -> None:
        self._stop_oauth_sessions()
        try:
            session = ElyByOAuthSession()
            login_url = session.start_local_server()
        except Exception as exc:
            self.ely_status.setStyleSheet("color: #fca5a5; font-size: 12px;")
            self.ely_status.setText(f"Yerel OAuth sunucusu başlatılamadı: {exc}")
            return

        self._ely_oauth_session = session
        self.ely_oauth_btn.setEnabled(False)
        self.ely_status.setStyleSheet("color: #93c5fd; font-size: 12px;")
        self.ely_status.setText("Tarayıcı açıldı. Lütfen Ely.by sayfasında 'İzin ver' butonuna tıklayın...")
        webbrowser.open(login_url)

        self._ely_oauth_worker = ElyByOAuthWorker(session)
        self._ely_oauth_worker.succeeded.connect(self._on_ely_oauth_success)
        self._ely_oauth_worker.failed.connect(self._on_ely_oauth_fail)
        self._ely_oauth_worker.start()

    def _on_ely_oauth_success(self, account: Account) -> None:
        self.ely_oauth_btn.setEnabled(True)
        self._ely_oauth_session = None
        self.account_created.emit(account)

    def _on_ely_oauth_fail(self, message: str) -> None:
        self.ely_oauth_btn.setEnabled(True)
        self._ely_oauth_session = None
        self.ely_status.setStyleSheet("color: #fca5a5; font-size: 12px;")
        self.ely_status.setText(message)

    def _open_buy_minecraft(self) -> None:
        webbrowser.open(MINECRAFT_STORE_URL)

    def _submit_offline(self) -> None:
        try:
            acc = create_offline_account(self.offline_name_input.text())
        except AuthError as exc:
            self.offline_status.setText(str(exc))
            return
        self.offline_name_input.clear()
        self.account_created.emit(acc)

    def _submit_elyby(self) -> None:
        self.ely_status.setStyleSheet("color: #93c5fd; font-size: 12px;")
        self.ely_status.setText("Ely.by doğrulanıyor...")
        self.ely_submit_btn.setEnabled(False)

        self._ely_worker = ElyByLoginWorker(
            self.ely_login_input.text(),
            self.ely_pass_input.text(),
            self.ely_totp_input.text(),
        )
        self._ely_worker.succeeded.connect(self._on_ely_success)
        self._ely_worker.two_factor_required.connect(self._on_ely_2fa)
        self._ely_worker.failed.connect(self._on_ely_fail)
        self._ely_worker.start()

    def _on_ely_success(self, account: Account) -> None:
        self.ely_submit_btn.setEnabled(True)
        self.ely_pass_input.clear()
        self.ely_totp_input.clear()
        self.account_created.emit(account)

    def _on_ely_2fa(self, message: str) -> None:
        self.ely_submit_btn.setEnabled(True)
        self.ely_totp_label.show()
        self.ely_totp_input.show()
        self.ely_totp_input.setFocus()
        self.ely_status.setStyleSheet("color: #fde68a; font-size: 12px;")
        self.ely_status.setText(message)

    def _on_ely_fail(self, message: str) -> None:
        self.ely_submit_btn.setEnabled(True)
        self.ely_status.setStyleSheet("color: #fca5a5; font-size: 12px;")
        self.ely_status.setText(message)

    def _start_microsoft_login(self) -> None:
        client_id = self.ms_client_input.text().strip()
        try:
            session = MicrosoftLoginSession(client_id)
            session.start_local_server()
        except Exception as exc:
            self.ms_status.setStyleSheet("color: #fca5a5; font-size: 12px;")
            self.ms_status.setText(str(exc))
            return

        self.ms_client_id = client_id
        self.ms_client_id_updated.emit(client_id)
        self._ms_session = session
        self.ms_start_btn.setEnabled(False)
        self.ms_status.setStyleSheet("color: #93c5fd; font-size: 12px;")
        self.ms_status.setText("Tarayıcı açıldı. Microsoft hesabınızla giriş yapın...")
        webbrowser.open(session.login_url)

        self._ms_worker = MicrosoftLoginWorker(session)
        self._ms_worker.succeeded.connect(self._on_ms_success)
        self._ms_worker.failed.connect(self._on_ms_fail)
        self._ms_worker.start()

    def _on_ms_success(self, account: Account) -> None:
        self.ms_start_btn.setEnabled(True)
        self.account_created.emit(account)

    def _on_ms_fail(self, message: str) -> None:
        self.ms_start_btn.setEnabled(True)
        self.ms_status.setStyleSheet("color: #fca5a5; font-size: 12px;")
        self.ms_status.setText(message)


class AddAccountDialog(QDialog):
    """Standalone dialog wrapper around AccountPanelWidget for compatibility."""

    def __init__(self, ms_client_id: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Hesap ekle — HMZLauncher")
        logo_path = get_asset_path("logo.png")
        if logo_path.exists():
            self.setWindowIcon(QIcon(str(logo_path)))
        self.setFixedSize(380, 420)
        self.created_account: Account | None = None
        self.updated_ms_client_id = ms_client_id

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        self.panel = AccountPanelWidget(ms_client_id=ms_client_id, parent=self)
        self.panel.account_created.connect(self._on_created)
        self.panel.ms_client_id_updated.connect(self._on_client_id)
        self.panel.closed.connect(self.reject)
        layout.addWidget(self.panel)

    @property
    def stack(self) -> QStackedWidget:
        return self.panel.stack

    def _on_client_id(self, cid: str) -> None:
        self.updated_ms_client_id = cid

    def _on_created(self, account: Account) -> None:
        self.created_account = account
        self.accept()
