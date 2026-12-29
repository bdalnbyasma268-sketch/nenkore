"""Chrome profile discovery, guided OAuth verification, and onboarding wizard view."""

from __future__ import annotations

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QTextCursor
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from tonytak_cc.core.interfaces import (
    OTHER_SQUAD_NAME,
    SQUADS,
    ChromeProfile,
    redact_secrets,
)
from tonytak_cc.ui.theme import get_palette, normalize_mode, repolish


class OnboardingWizard(QWidget):
    """Guided wizard to link/unlink Chrome accounts, handle Google verification, and watch live logs."""

    link_requested = pyqtSignal(str, str, str)
    open_verification_requested = pyqtSignal(str, str)
    retry_signin_requested = pyqtSignal(str, str)
    unlink_requested = pyqtSignal(str, bool)
    refresh_discovery_requested = pyqtSignal()
    cancel_login_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None, theme_mode: str = "dark") -> None:
        super().__init__(parent)
        self.setObjectName("PageRoot")
        self._mode = normalize_mode(theme_mode)
        self._chrome_profiles: list[ChromeProfile] = []
        self._existing_roles: list[str] = []
        self._busy = False

        self._verify_role = ""
        self._verify_url = ""
        self._verify_chrome_dir = ""

        self._build_ui()
        self.apply_theme(self._mode)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 14)
        outer.setSpacing(12)

        # Page header
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(12)

        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(2)
        title = QLabel("Add & Link Accounts")
        title.setObjectName("PageTitle")
        titles.addWidget(title)
        sub = QLabel(
            "Link discovered local Chrome profiles to squad roles with guided Google verification and redacted logs."
        )
        sub.setObjectName("PageSubtitle")
        titles.addWidget(sub)
        header.addLayout(titles, 1)

        self._busy_pill = QLabel("Idle")
        self._busy_pill.setObjectName("BadgePill")
        header.addWidget(self._busy_pill, 0, Qt.AlignVCenter)
        outer.addLayout(header)

        # Scrollable main body so 1120x720 stays comfortable
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("ScrollContent")
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 0, 4, 8)
        body.setSpacing(12)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        # 1. Guided Verification Banner (hidden until triggered)
        self._verify_banner = QFrame()
        self._verify_banner.setObjectName("VerifyBanner")
        self._verify_banner.setVisible(False)
        vb = QVBoxLayout(self._verify_banner)
        vb.setContentsMargins(16, 14, 16, 14)
        vb.setSpacing(8)

        vb_top = QHBoxLayout()
        vb_top.setSpacing(8)
        v_badge = QLabel("ACTION REQUIRED")
        v_badge.setObjectName("BadgePill")
        v_badge.setProperty("tone", "warning")
        vb_top.addWidget(v_badge)
        self._verify_title = QLabel("Google Verification Requested")
        self._verify_title.setObjectName("CardTitle")
        vb_top.addWidget(self._verify_title)
        vb_top.addStretch(1)
        dismiss_btn = QPushButton("Dismiss")
        dismiss_btn.setProperty("variant", "ghost")
        dismiss_btn.setProperty("size", "compact")
        dismiss_btn.clicked.connect(self.clear_verification_banner)
        vb_top.addWidget(dismiss_btn)
        vb.addLayout(vb_top)

        self._verify_desc = QLabel("")
        self._verify_desc.setWordWrap(True)
        vb.addWidget(self._verify_desc)

        vb_btns = QHBoxLayout()
        vb_btns.setSpacing(8)
        self._open_verify_btn = QPushButton("Open Verification in Chrome")
        self._open_verify_btn.setProperty("variant", "warning")
        self._open_verify_btn.setCursor(Qt.PointingHandCursor)
        self._open_verify_btn.clicked.connect(self._on_open_verify)
        vb_btns.addWidget(self._open_verify_btn)

        self._retry_btn = QPushButton("Retry Sign-In")
        self._retry_btn.setCursor(Qt.PointingHandCursor)
        self._retry_btn.clicked.connect(self._on_retry_signin)
        vb_btns.addWidget(self._retry_btn)
        vb_btns.addStretch(1)
        vb.addLayout(vb_btns)
        body.addWidget(self._verify_banner)

        # Inline busy bar
        self._busy_frame = QFrame()
        self._busy_frame.setObjectName("StatusBanner")
        self._busy_frame.setProperty("tone", "info")
        self._busy_frame.setVisible(False)
        bf = QVBoxLayout(self._busy_frame)
        bf.setContentsMargins(12, 8, 12, 8)
        bf.setSpacing(5)
        self._busy_label = QLabel("")
        self._busy_label.setObjectName("MutedLabel")
        bf.addWidget(self._busy_label)
        self._busy_bar = QProgressBar()
        self._busy_bar.setObjectName("InlineBusyBar")
        self._busy_bar.setTextVisible(False)
        self._busy_bar.setRange(0, 0)
        bf.addWidget(self._busy_bar)
        body.addWidget(self._busy_frame)

        # 2. Two-column wizard cards
        columns = QHBoxLayout()
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(12)

        columns.addWidget(self._build_link_card(), 3)
        columns.addWidget(self._build_unlink_card(), 2)
        body.addLayout(columns)

        # 3. Live Onboarding Console
        body.addWidget(self._build_console_card(), 1)

    def _build_link_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("WizardCard")
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 15, 16, 15)
        lay.setSpacing(10)

        head = QHBoxLayout()
        title = QLabel("1 · Add / Link Chrome Account")
        title.setObjectName("CardTitle")
        head.addWidget(title)
        head.addStretch(1)
        self._rescan_btn = QPushButton("Rescan Chrome")
        self._rescan_btn.setProperty("size", "compact")
        self._rescan_btn.setCursor(Qt.PointingHandCursor)
        self._rescan_btn.clicked.connect(self.refresh_discovery_requested.emit)
        head.addWidget(self._rescan_btn)
        lay.addLayout(head)

        # Squad + Role row
        role_row = QHBoxLayout()
        role_row.setSpacing(10)

        sq_col = QVBoxLayout()
        sq_col.setSpacing(4)
        sq_lbl = QLabel("SQUAD")
        sq_lbl.setObjectName("FieldLabel")
        sq_col.addWidget(sq_lbl)
        self._squad_combo = QComboBox()
        for sq_name, _ in SQUADS:
            self._squad_combo.addItem(sq_name, sq_name)
        self._squad_combo.addItem(OTHER_SQUAD_NAME, OTHER_SQUAD_NAME)
        self._squad_combo.currentIndexChanged.connect(self._on_squad_changed)
        sq_col.addWidget(self._squad_combo)
        role_row.addLayout(sq_col, 1)

        r_col = QVBoxLayout()
        r_col.setSpacing(4)
        r_lbl = QLabel("ROLE (EDITABLE)")
        r_lbl.setObjectName("FieldLabel")
        r_col.addWidget(r_lbl)
        self._role_combo = QComboBox()
        self._role_combo.setEditable(True)
        self._role_combo.lineEdit().setPlaceholderText("e.g. worker_4 or custom_role")
        r_col.addWidget(self._role_combo)
        role_row.addLayout(r_col, 1)
        lay.addLayout(role_row)

        self._on_squad_changed()

        # Discovered Chrome profile dropdown + compact list
        cp_lbl = QLabel("DISCOVERED CHROME PROFILE")
        cp_lbl.setObjectName("FieldLabel")
        lay.addWidget(cp_lbl)

        self._chrome_combo = QComboBox()
        self._chrome_combo.currentIndexChanged.connect(self._on_chrome_combo_changed)
        lay.addWidget(self._chrome_combo)

        self._chrome_list = QListWidget()
        self._chrome_list.setMinimumHeight(130)
        self._chrome_list.setMaximumHeight(190)
        self._chrome_list.currentRowChanged.connect(self._on_chrome_list_changed)
        lay.addWidget(self._chrome_list)

        # Action buttons
        btns = QHBoxLayout()
        btns.setSpacing(8)
        self._link_btn = QPushButton("Link && Sign In with Chrome")
        self._link_btn.setProperty("variant", "primary")
        self._link_btn.setCursor(Qt.PointingHandCursor)
        self._link_btn.clicked.connect(self._on_link_clicked)
        btns.addWidget(self._link_btn)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setProperty("variant", "danger")
        self._cancel_btn.setCursor(Qt.PointingHandCursor)
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.clicked.connect(self.cancel_login_requested.emit)
        btns.addWidget(self._cancel_btn)
        btns.addStretch(1)
        lay.addLayout(btns)
        return card

    def _build_unlink_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("WizardCard")
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 15, 16, 15)
        lay.setSpacing(10)

        title = QLabel("2 · Remove / Unlink Profile")
        title.setObjectName("CardTitle")
        lay.addWidget(title)

        desc = QLabel(
            "Cleanly disconnect an existing role profile from its Chrome mapping. "
            "Your host home directory is never touched."
        )
        desc.setObjectName("MutedLabel")
        desc.setWordWrap(True)
        lay.addWidget(desc)

        r_lbl = QLabel("EXISTING ROLE")
        r_lbl.setObjectName("FieldLabel")
        lay.addWidget(r_lbl)

        self._unlink_combo = QComboBox()
        lay.addWidget(self._unlink_combo)

        self._delete_files_chk = QCheckBox(
            "Also delete/archive profile files inside profiles_dir (never touches host home)"
        )
        lay.addWidget(self._delete_files_chk)

        safety = QLabel(
            "Tip: Keep the checkbox unchecked to preserve local Antigravity config files while unlinking."
        )
        safety.setObjectName("HintLabel")
        safety.setWordWrap(True)
        lay.addWidget(safety)

        lay.addStretch(1)

        self._unlink_btn = QPushButton("Unlink / Remove Profile")
        self._unlink_btn.setProperty("variant", "danger")
        self._unlink_btn.setCursor(Qt.PointingHandCursor)
        self._unlink_btn.setEnabled(False)
        self._unlink_btn.clicked.connect(self._on_unlink_clicked)
        lay.addWidget(self._unlink_btn)
        return card

    def _build_console_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("WizardCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        head = QHBoxLayout()
        title = QLabel("3 · Live Onboarding Output")
        title.setObjectName("CardTitle")
        head.addWidget(title)

        safe_pill = QLabel("Secrets redacted")
        safe_pill.setObjectName("BadgePill")
        safe_pill.setProperty("tone", "success")
        head.addWidget(safe_pill)
        head.addStretch(1)

        clear_btn = QPushButton("Clear Log")
        clear_btn.setProperty("variant", "ghost")
        clear_btn.setProperty("size", "compact")
        clear_btn.clicked.connect(lambda: self._console.clear())
        head.addWidget(clear_btn)
        lay.addLayout(head)

        self._console = QPlainTextEdit()
        self._console.setObjectName("MonoLog")
        self._console.setReadOnly(True)
        self._console.setMaximumBlockCount(1000)
        self._console.setMinimumHeight(155)
        self._console.setPlaceholderText(
            "Onboarding & OAuth sign-in output will appear here live (tokens automatically redacted)."
        )
        lay.addWidget(self._console)
        return card

    # ------------------------------------------------------------------
    # Public API (ARCH_CONTRACT.md)
    # ------------------------------------------------------------------

    def set_chrome_profiles(self, profiles: list[ChromeProfile]) -> None:
        """Populate discovered Chrome profiles in both selector combo and list preview."""
        prev_dir = str(self._chrome_combo.currentData() or "")
        self._chrome_profiles = list(profiles or [])

        self._chrome_combo.blockSignals(True)
        self._chrome_list.blockSignals(True)
        self._chrome_combo.clear()
        self._chrome_list.clear()

        selected_idx = 0
        for idx, cp in enumerate(self._chrome_profiles):
            status = f"Linked to {cp.linked_role}" if cp.linked_role else "Unlinked"
            email = cp.email or "no email"
            tier_part = f" · {cp.ai_subscription_tier}" if cp.ai_subscription_tier else ""
            combo_text = f"{cp.display_name} ({email}) — {cp.profile_dir} [{status}]"
            list_text = f"{cp.display_name}  ·  {email}  ·  {cp.profile_dir}{tier_part}  —  {status}"
            self._chrome_combo.addItem(combo_text, cp.profile_dir)
            item = QListWidgetItem(list_text)
            item.setData(Qt.UserRole, cp.profile_dir)
            self._chrome_list.addItem(item)
            if prev_dir and cp.profile_dir == prev_dir:
                selected_idx = idx

        if self._chrome_profiles:
            self._chrome_combo.setCurrentIndex(selected_idx)
            self._chrome_list.setCurrentRow(selected_idx)
        else:
            empty_item = QListWidgetItem("No local Chrome profiles discovered. Click Rescan Chrome.")
            empty_item.setFlags(Qt.NoItemFlags)
            self._chrome_list.addItem(empty_item)

        self._chrome_combo.blockSignals(False)
        self._chrome_list.blockSignals(False)
        self._link_btn.setEnabled((not self._busy) and bool(self._chrome_profiles))

    def set_existing_roles(self, roles: list[str]) -> None:
        """Populate the Unlink / Remove Profile selector with existing roles."""
        prev = self._unlink_combo.currentText()
        self._existing_roles = [str(r).strip() for r in (roles or []) if str(r).strip()]
        self._unlink_combo.clear()
        for role in self._existing_roles:
            self._unlink_combo.addItem(role, role)
        if prev:
            idx = self._unlink_combo.findText(prev)
            if idx >= 0:
                self._unlink_combo.setCurrentIndex(idx)
        self._unlink_btn.setEnabled((not self._busy) and bool(self._existing_roles))

    def show_verification_banner(
        self, role: str, email: str, verify_url: str, chrome_profile_dir: str
    ) -> None:
        """Display prominent guided Google verification banner."""
        self._verify_role = (role or "").strip()
        self._verify_url = (verify_url or "").strip()
        self._verify_chrome_dir = (chrome_profile_dir or "Default").strip()

        safe_email = redact_secrets(email or "this account")
        safe_url = redact_secrets(self._verify_url)
        self._verify_title.setText(f"Google Verification Required — {self._verify_role or 'Account'}")
        self._verify_desc.setText(
            f"Google requested additional verification for {safe_email} "
            f"(Chrome profile: {self._verify_chrome_dir}). "
            "Open the verification link in that exact Chrome profile, finish checking in, "
            "then click Retry Sign-In.\n"
            f"Link preview: {safe_url[:110]}{'...' if len(safe_url) > 110 else ''}"
        )
        self._verify_banner.setVisible(True)

    def clear_verification_banner(self) -> None:
        """Hide and clear the verification banner."""
        self._verify_role = ""
        self._verify_url = ""
        self._verify_chrome_dir = ""
        self._verify_banner.setVisible(False)

    def append_log(self, line: str) -> None:
        """Append a secret-redacted line to the live console and auto-scroll."""
        safe = redact_secrets(line or "")
        self._console.appendPlainText(safe)
        cursor = self._console.textCursor()
        cursor.movePosition(QTextCursor.End)
        self._console.setTextCursor(cursor)

    def set_busy(self, busy: bool, status: str = "") -> None:
        """Toggle busy state for login/discovery operations."""
        self._busy = bool(busy)
        self._link_btn.setEnabled((not self._busy) and bool(self._chrome_profiles))
        self._rescan_btn.setEnabled(not self._busy)
        self._unlink_btn.setEnabled((not self._busy) and bool(self._existing_roles))
        self._cancel_btn.setEnabled(self._busy)
        self._retry_btn.setEnabled(not self._busy)

        clean_status = redact_secrets(status).strip()
        if self._busy:
            self._busy_pill.setText("Running")
            self._busy_pill.setProperty("tone", "warning")
            self._busy_bar.setRange(0, 0)
            self._busy_label.setText(clean_status or "Waiting for Chrome OAuth sign-in...")
            self._busy_frame.setProperty("tone", "info")
            repolish(self._busy_frame)
            self._busy_frame.setVisible(True)
        else:
            self._busy_pill.setText("Idle")
            self._busy_pill.setProperty("tone", "")
            if clean_status:
                self._busy_bar.setRange(0, 100)
                self._busy_bar.setValue(100)
                self._busy_label.setText(clean_status)
                self._busy_frame.setProperty("tone", "success")
                repolish(self._busy_frame)
                self._busy_frame.setVisible(True)
            else:
                self._busy_frame.setVisible(False)
        repolish(self._busy_pill)

    def apply_theme(self, mode: str) -> None:
        """Refresh dynamic accent styling for dark or light mode."""
        self._mode = normalize_mode(mode)
        p = get_palette(self._mode)
        self._verify_desc.setStyleSheet(f"color: {p['text_primary']}; font-size: 12px;")
        repolish(self._verify_banner)
        repolish(self._busy_pill)

    # ------------------------------------------------------------------
    # Internal handlers
    # ------------------------------------------------------------------

    def _on_squad_changed(self) -> None:
        sq_name = str(self._squad_combo.currentData() or "")
        current_text = self._role_combo.currentText().strip()
        self._role_combo.clear()
        for name, roles in SQUADS:
            if name == sq_name:
                for role in roles:
                    self._role_combo.addItem(role)
                break
        if current_text and self._role_combo.findText(current_text) < 0:
            self._role_combo.setEditText(current_text)

    def _on_chrome_combo_changed(self, index: int) -> None:
        if index < 0 or index >= self._chrome_list.count():
            return
        self._chrome_list.blockSignals(True)
        self._chrome_list.setCurrentRow(index)
        self._chrome_list.blockSignals(False)

    def _on_chrome_list_changed(self, row: int) -> None:
        if row < 0 or row >= self._chrome_combo.count():
            return
        self._chrome_combo.blockSignals(True)
        self._chrome_combo.setCurrentIndex(row)
        self._chrome_combo.blockSignals(False)

    def _on_link_clicked(self) -> None:
        role = self._role_combo.currentText().strip()
        squad = str(self._squad_combo.currentData() or OTHER_SQUAD_NAME)
        chrome_dir = str(self._chrome_combo.currentData() or "").strip()
        if not role:
            QMessageBox.warning(self, "Role Required", "Enter or select a role name before linking.")
            return
        if not chrome_dir:
            QMessageBox.warning(
                self,
                "Chrome Profile Required",
                "Select a discovered local Chrome profile to link.",
            )
            return
        self.link_requested.emit(role, squad, chrome_dir)

    def _on_open_verify(self) -> None:
        if self._verify_url:
            self.open_verification_requested.emit(self._verify_url, self._verify_chrome_dir)

    def _on_retry_signin(self) -> None:
        role = self._verify_role or self._role_combo.currentText().strip()
        chrome_dir = self._verify_chrome_dir or str(self._chrome_combo.currentData() or "Default")
        if role:
            self.retry_signin_requested.emit(role, chrome_dir)

    def _on_unlink_clicked(self) -> None:
        role = self._unlink_combo.currentText().strip()
        if not role:
            return
        delete_files = self._delete_files_chk.isChecked()
        extra = (
            "\n\nProfile files inside profiles_dir will also be archived/deleted "
            "(host home directory is never touched)."
            if delete_files
            else "\n\nLocal profile files inside profiles_dir will be preserved."
        )
        ans = QMessageBox.question(
            self,
            "Confirm Unlink Profile",
            f"Unlink and remove role '{role}'?{extra}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            self.unlink_requested.emit(role, delete_files)
