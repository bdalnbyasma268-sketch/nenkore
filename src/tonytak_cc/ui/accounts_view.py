"""Accounts & Quotas dashboard view grouped by Squad with responsive cards."""

from __future__ import annotations

from typing import Any

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from tonytak_cc.core.interfaces import (
    ACCOUNT_STATE_LABELS,
    OTHER_SQUAD_NAME,
    ROLE_COLORS,
    SQUADS,
    AccountRecord,
    ChromeProfile,
    QuotaSlot,
    get_squad_for_role,
    redact_secrets,
)
from tonytak_cc.ui.theme import (
    get_palette,
    hex_to_rgba,
    normalize_mode,
    pill_qss,
    repolish,
    squad_accent_color,
    status_pill_colors,
    tier_badge_colors,
)

STATE_FILTER_OPTIONS: tuple[tuple[str, str], ...] = (
    ("All States", "all"),
    ("Active", "active"),
    ("Needs Verification", "needs_verification"),
    ("Not Signed In", "not_signed_in"),
    ("Unlinked Chrome", "unlinked_chrome"),
)


def _quota_level(slot: QuotaSlot) -> str:
    if slot.disabled:
        return "disabled"
    if not slot.available:
        return "muted"
    if slot.percent >= 50:
        return "high"
    if slot.percent >= 20:
        return "mid"
    return "low"


def _clear_layout(layout: QGridLayout | QVBoxLayout | QHBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        child_layout = item.layout()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif child_layout is not None:
            _clear_layout(child_layout)


class _QuotaRow(QWidget):
    """Compact labeled progress bar row for a single quota slot."""

    def __init__(self, label: str, slot: QuotaSlot, mode: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._slot = slot
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)

        self._name_lbl = QLabel(label)
        self._name_lbl.setObjectName("QuotaLabel")
        top.addWidget(self._name_lbl)
        top.addStretch(1)

        if slot.disabled:
            val_text = "Disabled"
        elif slot.available:
            val_text = f"{slot.percent}%"
            if slot.reset_short:
                val_text = f"{slot.percent}% · {slot.reset_short}"
        else:
            val_text = slot.text or "N/A"

        self._val_lbl = QLabel(val_text)
        self._val_lbl.setObjectName("QuotaValue")
        top.addWidget(self._val_lbl)
        root.addLayout(top)

        self._bar = QProgressBar()
        self._bar.setObjectName("QuotaBar")
        self._bar.setTextVisible(False)
        self._bar.setRange(0, 100)
        self._bar.setValue(slot.percent if slot.available else 0)
        self._bar.setProperty("level", _quota_level(slot))
        repolish(self._bar)
        if slot.reset:
            self.setToolTip(f"{label}: {val_text}\nReset: {slot.reset}")
        root.addWidget(self._bar)
        self.apply_theme(mode)

    def apply_theme(self, mode: str) -> None:
        p = get_palette(mode)
        level = _quota_level(self._slot)
        if level == "high":
            fg = "#047857" if normalize_mode(mode) == "light" else "#34d399"
        elif level == "mid":
            fg = "#b45309" if normalize_mode(mode) == "light" else "#fbbf24"
        elif level == "low":
            fg = "#b91c1c" if normalize_mode(mode) == "light" else "#f87171"
        else:
            fg = p["text_muted"]
        self._val_lbl.setStyleSheet(f"color: {fg}; font-size: 11px; font-weight: 600;")
        repolish(self._bar)


class _KpiCard(QFrame):
    """Compact metric card displayed in the top KPI strip."""

    def __init__(self, caption: str, parent: QWidget | None = None, show_bar: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("KpiCard")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(118)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        self._dot = QLabel()
        self._dot.setFixedSize(7, 7)
        top.addWidget(self._dot)
        self._caption = QLabel(caption)
        self._caption.setObjectName("KpiCaption")
        top.addWidget(self._caption)
        top.addStretch(1)
        lay.addLayout(top)

        self._value = QLabel("—")
        self._value.setObjectName("KpiValue")
        lay.addWidget(self._value)

        self._bar: QProgressBar | None = None
        if show_bar:
            bar = QProgressBar()
            bar.setObjectName("QuotaBar")
            bar.setTextVisible(False)
            bar.setRange(0, 100)
            bar.setValue(0)
            bar.setProperty("level", "muted")
            lay.addWidget(bar)
            self._bar = bar

        self._sub = QLabel("")
        self._sub.setObjectName("KpiSub")
        self._sub.setWordWrap(False)
        lay.addWidget(self._sub)

    def set_metric(self, value: str, sub: str = "", accent_hex: str = "#38bdf8", bar_pct: int | None = None) -> None:
        self._value.setText(value)
        self._sub.setText(sub)
        self._dot.setStyleSheet(f"background-color: {accent_hex}; border-radius: 3px;")
        if self._bar is not None:
            if bar_pct is None:
                self._bar.setValue(0)
                self._bar.setProperty("level", "muted")
            else:
                clamped = max(0, min(100, int(bar_pct)))
                self._bar.setValue(clamped)
                level = "high" if clamped >= 50 else ("mid" if clamped >= 20 else "low")
                self._bar.setProperty("level", level)
            repolish(self._bar)


class _AccountCard(QFrame):
    """Selectable account card displaying state, tier, unlocked families, and quotas."""

    clicked = pyqtSignal(str)
    refresh_clicked = pyqtSignal(str)
    models_clicked = pyqtSignal(str)
    verify_clicked = pyqtSignal(str, str)

    def __init__(self, record: AccountRecord, mode: str, selected: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.record = record
        self._mode = normalize_mode(mode)
        self.setObjectName("AccountCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setMinimumWidth(340)
        self.setProperty("selected", selected)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 13, 14, 13)
        root.setSpacing(10)

        # Row 1: avatar + role + email + state & tier badges
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(9)

        role_color = ROLE_COLORS.get(record.role, squad_accent_color(record.squad, self._mode))
        self._avatar = QLabel(record.role[:1].upper() if record.role else "?")
        self._avatar.setAlignment(Qt.AlignCenter)
        self._avatar.setFixedSize(30, 30)
        self._role_color = role_color
        head.addWidget(self._avatar, 0, Qt.AlignTop)

        identity = QVBoxLayout()
        identity.setContentsMargins(0, 0, 0, 0)
        identity.setSpacing(1)
        role_lbl = QLabel(record.role)
        role_lbl.setObjectName("CardTitle")
        identity.addWidget(role_lbl)

        email_text = record.email.strip() if record.email else "No email linked"
        self._email_lbl = QLabel(email_text)
        self._email_lbl.setObjectName("MutedLabel")
        self._email_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        identity.addWidget(self._email_lbl)
        head.addLayout(identity, 1)

        badges = QVBoxLayout()
        badges.setContentsMargins(0, 0, 0, 0)
        badges.setSpacing(4)
        badges.setAlignment(Qt.AlignRight | Qt.AlignTop)

        state_text = ACCOUNT_STATE_LABELS.get(record.state, record.state.replace("_", " ").title())
        self._state_pill = QLabel(state_text)
        self._state_pill.setAlignment(Qt.AlignCenter)
        badges.addWidget(self._state_pill, 0, Qt.AlignRight)

        tier_text = self._format_tier(record.tier)
        self._tier_pill = QLabel(tier_text)
        self._tier_pill.setAlignment(Qt.AlignCenter)
        badges.addWidget(self._tier_pill, 0, Qt.AlignRight)
        head.addLayout(badges, 0)
        root.addLayout(head)

        # Row 2: unlocked model family chips
        chips = QHBoxLayout()
        chips.setContentsMargins(0, 0, 0, 0)
        chips.setSpacing(5)
        chip_items = self._derive_chips(record)
        for text in chip_items[:4]:
            chip = QLabel(text)
            chip.setObjectName("ChipLabel")
            chips.addWidget(chip)
        if len(chip_items) > 4:
            more = QLabel(f"+{len(chip_items) - 4}")
            more.setObjectName("ChipLabel")
            more.setToolTip(", ".join(chip_items))
            chips.addWidget(more)
        if record.shared_email_with:
            shared = QLabel(f"Shared w/ {record.shared_email_with}")
            shared.setObjectName("BadgePill")
            shared.setProperty("tone", "warning")
            chips.addWidget(shared)
        chips.addStretch(1)
        root.addLayout(chips)

        # Row 3: Quota bars
        quotas = QVBoxLayout()
        quotas.setContentsMargins(0, 2, 0, 2)
        quotas.setSpacing(7)
        self._quota_rows: list[_QuotaRow] = [
            _QuotaRow("Gemini Weekly", record.gemini_weekly, self._mode),
            _QuotaRow("Gemini 5h", record.gemini_5h, self._mode),
            _QuotaRow("Claude / GPT Weekly", record.claude_weekly, self._mode),
        ]
        for qrow in self._quota_rows:
            quotas.addWidget(qrow)
        root.addLayout(quotas)

        # Optional error / verification notice
        notice_text = self._build_notice(record)
        self._notice_lbl: QLabel | None = None
        if notice_text:
            lbl = QLabel(notice_text)
            lbl.setWordWrap(True)
            lbl.setObjectName("WarnHint" if record.state == "needs_verification" else "HintLabel")
            root.addWidget(lbl)
            self._notice_lbl = lbl

        # Row 4: Quick action buttons
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 2, 0, 0)
        actions.setSpacing(6)

        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setProperty("size", "compact")
        self._refresh_btn.setCursor(Qt.PointingHandCursor)
        self._refresh_btn.clicked.connect(lambda: self.refresh_clicked.emit(record.role))
        actions.addWidget(self._refresh_btn)

        self._models_btn = QPushButton("Models")
        self._models_btn.setProperty("size", "compact")
        self._models_btn.setCursor(Qt.PointingHandCursor)
        self._models_btn.clicked.connect(lambda: self.models_clicked.emit(record.role))
        actions.addWidget(self._models_btn)

        actions.addStretch(1)

        if record.state == "needs_verification":
            self._verify_btn = QPushButton("Verify in Chrome")
            self._verify_btn.setProperty("size", "compact")
            self._verify_btn.setProperty("variant", "warning")
            self._verify_btn.setCursor(Qt.PointingHandCursor)
            target = record.verification_url or record.chrome_profile_dir
            self._verify_btn.clicked.connect(lambda: self.verify_clicked.emit(record.role, target))
            actions.addWidget(self._verify_btn)
        else:
            self._verify_btn = None

        root.addLayout(actions)
        self.apply_theme(self._mode)

    @staticmethod
    def _format_tier(tier: str) -> str:
        low = (tier or "").lower()
        if "ultra" in low:
            return "Pro / Ultra"
        if "pro" in low or "paid" in low:
            return "Pro / Ultra"
        if "free" in low or "plus" in low:
            return "Free / Plus"
        return tier or "Not Checked"

    @staticmethod
    def _derive_chips(record: AccountRecord) -> list[str]:
        if record.model_families:
            return [str(x).strip() for x in record.model_families if str(x).strip()]
        bases = record.available_base_models()
        if bases:
            return bases
        if record.model_count > 0:
            return [f"{record.model_count} models"]
        return ["No model data"]

    @staticmethod
    def _build_notice(record: AccountRecord) -> str:
        if record.state == "needs_verification":
            return "Google verification required before this account can serve tasks."
        raw = record.error or record.models_error or record.usage_error
        if raw:
            clean = redact_secrets(raw).strip()
            return clean if len(clean) <= 130 else f"{clean[:127]}..."
        return ""

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        repolish(self)

    def set_busy(self, busy: bool) -> None:
        self._refresh_btn.setEnabled(not busy)

    def apply_theme(self, mode: str) -> None:
        self._mode = normalize_mode(mode)
        self._avatar.setStyleSheet(
            f"background-color: {hex_to_rgba(self._role_color, 0.22)};"
            f" color: {self._role_color};"
            f" border: 1.5px solid {hex_to_rgba(self._role_color, 0.65)};"
            " border-radius: 15px;"
            " font-size: 13px;"
            " font-weight: 800;"
        )
        fg, bg, border = status_pill_colors(self.record.state, self._mode)
        self._state_pill.setStyleSheet(pill_qss(fg, bg, border))
        tfg, tbg, tborder = tier_badge_colors(self.record.tier, self._mode)
        self._tier_pill.setStyleSheet(pill_qss(tfg, tbg, tborder))
        for qrow in self._quota_rows:
            qrow.apply_theme(self._mode)
        repolish(self)

    def mousePressEvent(self, event: QMouseEvent | None) -> None:
        if event is not None and event.button() == Qt.LeftButton:
            self.clicked.emit(self.record.role)
        super().mousePressEvent(event)


class _UnlinkedChromeCard(QFrame):
    """Card representing a discovered local Chrome profile not yet linked to a squad role."""

    link_clicked = pyqtSignal(str)

    def __init__(self, profile: ChromeProfile, mode: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.profile = profile
        self._mode = normalize_mode(mode)
        self.setObjectName("UnlinkedCard")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(320)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(6)
        name_lbl = QLabel(profile.display_name or profile.profile_dir)
        name_lbl.setObjectName("CardTitle")
        title_row.addWidget(name_lbl)

        dir_chip = QLabel(profile.profile_dir)
        dir_chip.setObjectName("ChipLabel")
        title_row.addWidget(dir_chip)

        if profile.ai_subscription_tier:
            tier_lbl = QLabel(profile.ai_subscription_tier)
            tier_lbl.setObjectName("BadgePill")
            tier_lbl.setProperty("tone", "info")
            title_row.addWidget(tier_lbl)
        title_row.addStretch(1)
        info.addLayout(title_row)

        sub = profile.email or profile.gaia_name or "Local Chrome profile (no email metadata)"
        sub_lbl = QLabel(sub)
        sub_lbl.setObjectName("MutedLabel")
        info.addWidget(sub_lbl)
        lay.addLayout(info, 1)

        btn = QPushButton("Link to Squad")
        btn.setProperty("variant", "primary")
        btn.setProperty("size", "compact")
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda: self.link_clicked.emit(profile.profile_dir))
        lay.addWidget(btn, 0, Qt.AlignVCenter)


class AccountsView(QWidget):
    """Dashboard showing KPI metrics, filters, squad-grouped account cards, and unlinked Chrome profiles."""

    refresh_role_requested = pyqtSignal(str)
    refresh_all_requested = pyqtSignal()
    cancel_requested = pyqtSignal()
    verify_account_requested = pyqtSignal(str, str)
    link_chrome_requested = pyqtSignal(str)
    open_models_requested = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None, theme_mode: str = "dark") -> None:
        super().__init__(parent)
        self.setObjectName("PageRoot")
        self._mode = normalize_mode(theme_mode)
        self._records: list[AccountRecord] = []
        self._unlinked: list[ChromeProfile] = []
        self._kpis: dict[str, Any] = {}
        self._updated_at_iso = ""
        self._selected_role = ""
        self._busy = False
        self._cards_by_role: dict[str, _AccountCard] = {}
        self._squad_grids: list[tuple[QGridLayout, list[QWidget]]] = []
        self._current_cols = 2

        self._build_ui()
        self.apply_theme(self._mode)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(14)

        # Header
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(12)

        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(2)
        h_title = QLabel("Accounts & Quotas")
        h_title.setObjectName("PageTitle")
        titles.addWidget(h_title)
        h_sub = QLabel("Live squad account status, subscription tiers, and Gemini / Claude rate-limit windows.")
        h_sub.setObjectName("PageSubtitle")
        h_sub.setWordWrap(True)
        titles.addWidget(h_sub)
        header.addLayout(titles, 1)

        self._alert_pill = QLabel("")
        self._alert_pill.setObjectName("BadgePill")
        self._alert_pill.setProperty("tone", "warning")
        self._alert_pill.setVisible(False)
        header.addWidget(self._alert_pill, 0, Qt.AlignVCenter)

        self._updated_pill = QLabel("No report yet")
        self._updated_pill.setObjectName("BadgePill")
        header.addWidget(self._updated_pill, 0, Qt.AlignVCenter)
        root.addLayout(header)

        # 5 KPI Cards
        kpi_row = QHBoxLayout()
        kpi_row.setContentsMargins(0, 0, 0, 0)
        kpi_row.setSpacing(10)
        self._kpi_total = _KpiCard("TOTAL ACCOUNTS")
        self._kpi_active = _KpiCard("ACTIVE")
        self._kpi_paid = _KpiCard("PAID PRO / ULTRA")
        self._kpi_free = _KpiCard("FREE / PLUS")
        self._kpi_avg = _KpiCard("AVG WEEKLY QUOTA", show_bar=True)
        for card in (self._kpi_total, self._kpi_active, self._kpi_paid, self._kpi_free, self._kpi_avg):
            kpi_row.addWidget(card, 1)
        root.addLayout(kpi_row)

        # Toolbar
        toolbar_card = QFrame()
        toolbar_card.setObjectName("ToolbarCard")
        tb = QHBoxLayout(toolbar_card)
        tb.setContentsMargins(12, 10, 12, 10)
        tb.setSpacing(10)

        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Search by role, email, squad, or model...")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(self._rebuild_cards)
        tb.addWidget(self._search_input, 1)

        self._filter_combo = QComboBox()
        self._filter_combo.setMinimumWidth(165)
        for label, key in STATE_FILTER_OPTIONS:
            self._filter_combo.addItem(label, key)
        self._filter_combo.currentIndexChanged.connect(self._rebuild_cards)
        tb.addWidget(self._filter_combo)

        self._refresh_sel_btn = QPushButton("Refresh Selected")
        self._refresh_sel_btn.setCursor(Qt.PointingHandCursor)
        self._refresh_sel_btn.setEnabled(False)
        self._refresh_sel_btn.clicked.connect(self._on_refresh_selected)
        tb.addWidget(self._refresh_sel_btn)

        self._refresh_all_btn = QPushButton("Refresh All")
        self._refresh_all_btn.setProperty("variant", "primary")
        self._refresh_all_btn.setCursor(Qt.PointingHandCursor)
        self._refresh_all_btn.clicked.connect(self.refresh_all_requested.emit)
        tb.addWidget(self._refresh_all_btn)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setProperty("variant", "danger")
        self._cancel_btn.setCursor(Qt.PointingHandCursor)
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.clicked.connect(self.cancel_requested.emit)
        tb.addWidget(self._cancel_btn)
        root.addWidget(toolbar_card)

        # Inline progress strip
        self._busy_frame = QFrame()
        self._busy_frame.setObjectName("StatusBanner")
        self._busy_frame.setProperty("tone", "info")
        self._busy_frame.setVisible(False)
        bl = QVBoxLayout(self._busy_frame)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(6)
        self._busy_label = QLabel("")
        self._busy_label.setObjectName("MutedLabel")
        bl.addWidget(self._busy_label)
        self._busy_bar = QProgressBar()
        self._busy_bar.setObjectName("InlineBusyBar")
        self._busy_bar.setTextVisible(False)
        self._busy_bar.setRange(0, 0)
        bl.addWidget(self._busy_bar)
        root.addWidget(self._busy_frame)

        # Scroll area for squad groups
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll_content = QWidget()
        self._scroll_content.setObjectName("ScrollContent")
        self._cards_layout = QVBoxLayout(self._scroll_content)
        self._cards_layout.setContentsMargins(0, 2, 6, 12)
        self._cards_layout.setSpacing(16)
        self._scroll.setWidget(self._scroll_content)
        root.addWidget(self._scroll, 1)

        self._update_kpis()
        self._rebuild_cards()

    # ------------------------------------------------------------------
    # Public API (ARCH_CONTRACT.md)
    # ------------------------------------------------------------------

    def set_data(
        self,
        records: list[AccountRecord],
        kpis: dict[str, Any],
        updated_at_iso: str,
        unlinked_chrome: list[ChromeProfile] | None = None,
    ) -> None:
        """Populate account cards, KPI summary, timestamp, and unlinked Chrome profiles."""
        self._records = list(records or [])
        self._kpis = dict(kpis or {})
        self._updated_at_iso = (updated_at_iso or "").strip()
        self._unlinked = list(unlinked_chrome or [])

        valid_roles = {r.role for r in self._records}
        if self._selected_role not in valid_roles:
            self._selected_role = self._records[0].role if self._records else ""
        self._refresh_sel_btn.setEnabled(bool(self._selected_role) and not self._busy)

        if self._updated_at_iso:
            disp = self._updated_at_iso.replace("T", " ")[:19]
            self._updated_pill.setText(f"Updated {disp}")
        else:
            self._updated_pill.setText("No report yet")

        self._update_kpis()
        self._rebuild_cards()

    def set_busy(self, busy: bool, message: str = "") -> None:
        """Toggle busy state with inline progress bar and action locking."""
        self._busy = bool(busy)
        self._refresh_all_btn.setEnabled(not self._busy)
        self._refresh_sel_btn.setEnabled((not self._busy) and bool(self._selected_role))
        self._cancel_btn.setEnabled(self._busy)
        for card in self._cards_by_role.values():
            card.set_busy(self._busy)

        clean_msg = redact_secrets(message).strip()
        if self._busy:
            self._busy_bar.setRange(0, 0)
            self._busy_label.setText(clean_msg or "Checking accounts and quotas...")
            self._busy_frame.setProperty("tone", "info")
            repolish(self._busy_frame)
            self._busy_frame.setVisible(True)
        elif clean_msg:
            self._busy_bar.setRange(0, 100)
            self._busy_bar.setValue(100)
            self._busy_label.setText(clean_msg)
            self._busy_frame.setProperty("tone", "success")
            repolish(self._busy_frame)
            self._busy_frame.setVisible(True)
        else:
            self._busy_frame.setVisible(False)

    def selected_role(self) -> str:
        """Return currently selected role name or empty string."""
        return self._selected_role

    def apply_theme(self, mode: str) -> None:
        """Refresh dynamic inline colors for dark or light mode."""
        self._mode = normalize_mode(mode)
        self._update_kpis()
        for card in self._cards_by_role.values():
            card.apply_theme(self._mode)
        self._rebuild_cards()

    # ------------------------------------------------------------------
    # Internal layout helpers
    # ------------------------------------------------------------------

    def _compute_columns(self) -> int:
        vp = self._scroll.viewport()
        width = vp.width() if vp is not None and vp.width() > 200 else self.width()
        return 2 if width >= 760 else 1

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        cols = self._compute_columns()
        if cols != self._current_cols:
            self._current_cols = cols
            self._reflow_grids()

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        cols = self._compute_columns()
        if cols != self._current_cols:
            self._current_cols = cols
            self._reflow_grids()

    def _reflow_grids(self) -> None:
        cols = max(1, self._current_cols)
        for grid, widgets in self._squad_grids:
            for w in widgets:
                grid.removeWidget(w)
            for idx, w in enumerate(widgets):
                grid.addWidget(w, idx // cols, idx % cols)
            for c in range(2):
                grid.setColumnStretch(c, 1 if c < cols else 0)

    def _on_card_clicked(self, role: str) -> None:
        self._selected_role = role
        for r_key, card in self._cards_by_role.items():
            card.set_selected(r_key == role)
        self._refresh_sel_btn.setEnabled(bool(self._selected_role) and not self._busy)

    def _on_refresh_selected(self) -> None:
        if self._selected_role:
            self.refresh_role_requested.emit(self._selected_role)

    def _update_kpis(self) -> None:
        p = get_palette(self._mode)
        total = int(self._kpis.get("total", len(self._records)))
        active = int(
            self._kpis.get("active", sum(1 for r in self._records if r.state == "active"))
        )
        paid = int(self._kpis.get("paid", 0))
        free = int(self._kpis.get("free", 0))
        needs_v = int(
            self._kpis.get(
                "needs_verification",
                sum(1 for r in self._records if r.state == "needs_verification"),
            )
        )
        unlinked_n = int(self._kpis.get("unlinked_chrome", len(self._unlinked)))
        raw_avg = self._kpis.get("avg_weekly_quota")

        self._kpi_total.set_metric(
            str(total),
            f"{unlinked_n} unlinked Chrome" if unlinked_n else "All profiles mapped",
            p["accent"],
        )
        verify_lbl = "1 needs verification" if needs_v == 1 else f"{needs_v} need verification"
        self._kpi_active.set_metric(
            str(active),
            verify_lbl if needs_v else "Ready to dispatch",
            p["success"],
        )
        self._kpi_paid.set_metric(str(paid), "Full model access", p["purple"])
        self._kpi_free.set_metric(str(free), "Base model access", p["accent"])

        if raw_avg is None or (isinstance(raw_avg, (int, float)) and raw_avg < 0):
            avg_pct: int | None = None
            vals = [r.gemini_weekly.percent for r in self._records if r.gemini_weekly.available]
            if vals:
                avg_pct = round(sum(vals) / len(vals))
        else:
            avg_pct = max(0, min(100, round(float(raw_avg))))

        if avg_pct is None:
            self._kpi_avg.set_metric("—", "No quota data", p["text_muted"], None)
        else:
            color = p["success"] if avg_pct >= 50 else (p["warning"] if avg_pct >= 20 else p["danger"])
            self._kpi_avg.set_metric(f"{avg_pct}%", "Gemini weekly average", color, avg_pct)

        alerts: list[str] = []
        if needs_v:
            alerts.append(f"{needs_v} needs verification")
        if unlinked_n:
            alerts.append(f"{unlinked_n} unlinked Chrome")
        if alerts:
            self._alert_pill.setText(" · ".join(alerts))
            self._alert_pill.setProperty("tone", "warning" if needs_v else "info")
            repolish(self._alert_pill)
            self._alert_pill.setVisible(True)
        else:
            self._alert_pill.setVisible(False)

    def _matches_filter(self, record: AccountRecord, query: str, state_filter: str) -> bool:
        if state_filter == "unlinked_chrome":
            return False
        if state_filter != "all" and record.state != state_filter:
            return False
        if not query:
            return True
        hay = " ".join(
            [
                record.role,
                record.email,
                record.squad,
                record.tier,
                " ".join(record.model_families),
            ]
        ).lower()
        return query in hay

    def _rebuild_cards(self) -> None:
        self._cards_by_role.clear()
        self._squad_grids.clear()
        _clear_layout(self._cards_layout)

        query = self._search_input.text().strip().lower()
        state_filter = str(self._filter_combo.currentData() or "all")
        self._current_cols = self._compute_columns()

        # Group matching records by squad order
        grouped: dict[str, list[AccountRecord]] = {}
        for rec in self._records:
            if self._matches_filter(rec, query, state_filter):
                squad_name = rec.squad or get_squad_for_role(rec.role)
                grouped.setdefault(squad_name, []).append(rec)

        ordered_squads = [name for name, _ in SQUADS if name in grouped]
        for extra in grouped:
            if extra not in ordered_squads:
                ordered_squads.append(extra)

        shown_any = False
        for squad_name in ordered_squads:
            recs = grouped[squad_name]
            if not recs:
                continue
            shown_any = True
            self._cards_layout.addWidget(self._build_squad_section(squad_name, recs))

        # Unlinked Chrome section
        matching_unlinked = [
            cp
            for cp in self._unlinked
            if state_filter in ("all", "unlinked_chrome")
            and (
                not query
                or query in f"{cp.display_name} {cp.email} {cp.profile_dir} {cp.gaia_name}".lower()
            )
        ]
        if matching_unlinked:
            shown_any = True
            self._cards_layout.addWidget(self._build_unlinked_section(matching_unlinked))

        if not shown_any:
            empty = QFrame()
            empty.setObjectName("EmptyCard")
            el = QVBoxLayout(empty)
            el.setContentsMargins(24, 34, 24, 34)
            el.setSpacing(6)
            el.setAlignment(Qt.AlignCenter)
            msg = (
                "No accounts match the active search or state filter."
                if (self._records or self._unlinked)
                else "No accounts loaded yet. Click Refresh All or link a Chrome profile."
            )
            lbl = QLabel(msg)
            lbl.setObjectName("MutedLabel")
            lbl.setAlignment(Qt.AlignCenter)
            el.addWidget(lbl)
            self._cards_layout.addWidget(empty)

        self._cards_layout.addStretch(1)

    def _build_squad_section(self, squad_name: str, recs: list[AccountRecord]) -> QWidget:
        wrapper = QWidget()
        vlay = QVBoxLayout(wrapper)
        vlay.setContentsMargins(0, 0, 0, 0)
        vlay.setSpacing(8)

        hdr = QFrame()
        hdr.setObjectName("SquadHeader")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(2, 0, 2, 0)
        hl.setSpacing(8)

        accent = squad_accent_color(squad_name, self._mode)
        dot = QLabel()
        dot.setFixedSize(9, 9)
        dot.setStyleSheet(f"background-color: {accent}; border-radius: 4px;")
        hl.addWidget(dot)

        title = QLabel(squad_name.upper())
        title.setObjectName("SectionTitle")
        hl.addWidget(title)

        count_pill = QLabel(f"{len(recs)} member" if len(recs) == 1 else f"{len(recs)} members")
        count_pill.setStyleSheet(
            pill_qss(accent, hex_to_rgba(accent, 0.14), hex_to_rgba(accent, 0.40))
        )
        hl.addWidget(count_pill)

        active_n = sum(1 for r in recs if r.state == "active")
        if active_n:
            act_pill = QLabel(f"{active_n} active")
            act_pill.setObjectName("BadgePill")
            act_pill.setProperty("tone", "success")
            hl.addWidget(act_pill)
        hl.addStretch(1)
        vlay.addWidget(hdr)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        card_widgets: list[QWidget] = []
        for idx, rec in enumerate(recs):
            card = _AccountCard(rec, self._mode, selected=(rec.role == self._selected_role))
            card.set_busy(self._busy)
            card.clicked.connect(self._on_card_clicked)
            card.refresh_clicked.connect(self.refresh_role_requested.emit)
            card.models_clicked.connect(self.open_models_requested.emit)
            card.verify_clicked.connect(self.verify_account_requested.emit)
            self._cards_by_role[rec.role] = card
            card_widgets.append(card)
            grid.addWidget(card, idx // self._current_cols, idx % self._current_cols)

        for c in range(2):
            grid.setColumnStretch(c, 1 if c < self._current_cols else 0)
        self._squad_grids.append((grid, card_widgets))
        vlay.addLayout(grid)
        return wrapper

    def _build_unlinked_section(self, profiles: list[ChromeProfile]) -> QWidget:
        wrapper = QWidget()
        vlay = QVBoxLayout(wrapper)
        vlay.setContentsMargins(0, 4, 0, 0)
        vlay.setSpacing(8)

        hdr = QFrame()
        hdr.setObjectName("SquadHeader")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(2, 0, 2, 0)
        hl.setSpacing(8)

        p = get_palette(self._mode)
        dot = QLabel()
        dot.setFixedSize(9, 9)
        dot.setStyleSheet(f"background-color: {p['accent']}; border-radius: 4px;")
        hl.addWidget(dot)

        title = QLabel("UNLINKED CHROME ACCOUNTS")
        title.setObjectName("SectionTitle")
        hl.addWidget(title)

        badge = QLabel(f"{len(profiles)} discovered")
        badge.setObjectName("BadgePill")
        badge.setProperty("tone", "info")
        hl.addWidget(badge)
        hl.addStretch(1)
        vlay.addWidget(hdr)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        cards: list[QWidget] = []
        for idx, cp in enumerate(profiles):
            card = _UnlinkedChromeCard(cp, self._mode)
            card.link_clicked.connect(self.link_chrome_requested.emit)
            cards.append(card)
            grid.addWidget(card, idx // self._current_cols, idx % self._current_cols)

        for c in range(2):
            grid.setColumnStretch(c, 1 if c < self._current_cols else 0)
        self._squad_grids.append((grid, cards))
        vlay.addLayout(grid)
        return wrapper

    @staticmethod
    def _squad_label(role: str) -> str:
        return get_squad_for_role(role) or OTHER_SQUAD_NAME
