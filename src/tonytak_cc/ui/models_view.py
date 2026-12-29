"""Models & Thinking Levels matrix view persisted to models.conf."""

from __future__ import annotations

from typing import Any

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from tonytak_cc.core.interfaces import (
    ALLOWED_EFFORTS,
    EFFORT_HINTS,
    ROLE_COLORS,
    SQUADS,
    AccountRecord,
    ModelAssignment,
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
    tier_badge_colors,
)

_ROLE_LOCKED_DATA = Qt.UserRole + 1


def _clear_layout(layout: QVBoxLayout | QHBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        child = item.layout()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif child is not None:
            _clear_layout(child)


def _extract_assignment(raw: Any) -> tuple[str, str]:
    """Normalize a ModelAssignment, dict, or 'Model|Effort' string into (model, effort)."""
    if isinstance(raw, ModelAssignment):
        model = (raw.model or "").strip()
        effort = (raw.effort or "High").strip()
    elif isinstance(raw, dict):
        model = str(raw.get("model") or "").strip()
        effort = str(raw.get("effort") or "High").strip()
    elif isinstance(raw, str):
        if "|" in raw:
            model, effort = (part.strip() for part in raw.split("|", 1))
        else:
            model, effort = raw.strip(), "High"
    else:
        return ("", "High")

    for allowed in ALLOWED_EFFORTS:
        if effort.lower() == allowed.lower():
            return (model, allowed)
    return (model, "High")


class _ModelRowCard(QFrame):
    """Per-account model & thinking-level row with locked/available differentiation."""

    changed = pyqtSignal()
    save_clicked = pyqtSignal(str, str, str)

    def __init__(
        self,
        record: AccountRecord,
        saved_model: str,
        saved_effort: str,
        mode: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.record = record
        self._mode = normalize_mode(mode)
        self._saved_model = saved_model
        self._saved_effort = saved_effort if saved_effort in ALLOWED_EFFORTS else "High"
        self.setObjectName("ModelRowCard")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setProperty("dirty", False)

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(14)

        # Left column: role + squad + tier + unlocked count
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(5)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(7)

        self._dirty_dot = QLabel()
        self._dirty_dot.setFixedSize(8, 8)
        self._dirty_dot.setToolTip("Unsaved changes")
        title_row.addWidget(self._dirty_dot)

        self._role_color = ROLE_COLORS.get(record.role, squad_accent_color(record.squad, self._mode))
        self._role_dot = QLabel()
        self._role_dot.setFixedSize(9, 9)
        title_row.addWidget(self._role_dot)

        role_lbl = QLabel(record.role)
        role_lbl.setObjectName("CardTitle")
        title_row.addWidget(role_lbl)
        title_row.addStretch(1)
        left.addLayout(title_row)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(5)

        self._squad_pill = QLabel(self._short_squad(record.squad))
        meta_row.addWidget(self._squad_pill)

        self._tier_pill = QLabel(self._short_tier(record.tier))
        self._tier_pill.setToolTip(record.tier or "Not Checked")
        meta_row.addWidget(self._tier_pill)

        self._options = record.model_options(self._saved_model)
        unlocked_n = sum(1 for opt in self._options if opt.available)
        self._avail_chip = QLabel(f"{unlocked_n}/{len(self._options)} unlocked")
        self._avail_chip.setObjectName("ChipLabel")
        self._avail_chip.setToolTip(
            f"{unlocked_n} available, {len(self._options) - unlocked_n} locked (requires Pro/Ultra)"
        )
        meta_row.addWidget(self._avail_chip)
        meta_row.addStretch(1)
        left.addLayout(meta_row)

        left_box = QWidget()
        left_box.setMinimumWidth(235)
        left_box.setMaximumWidth(310)
        left_box.setLayout(left)
        root.addWidget(left_box)

        # Middle column: Model selector + lock warning
        model_col = QVBoxLayout()
        model_col.setContentsMargins(0, 0, 0, 0)
        model_col.setSpacing(4)
        m_lbl = QLabel("MODEL")
        m_lbl.setObjectName("FieldLabel")
        model_col.addWidget(m_lbl)

        self._model_combo = QComboBox()
        self._model_combo.setMinimumWidth(250)
        self._model_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._populate_models()
        self._model_combo.currentIndexChanged.connect(self._on_selection_changed)
        model_col.addWidget(self._model_combo)

        self._lock_hint = QLabel("")
        self._lock_hint.setObjectName("WarnHint")
        self._lock_hint.setWordWrap(True)
        model_col.addWidget(self._lock_hint)
        root.addLayout(model_col, 2)

        # Thinking / Reasoning column
        effort_col = QVBoxLayout()
        effort_col.setContentsMargins(0, 0, 0, 0)
        effort_col.setSpacing(4)
        e_lbl = QLabel("THINKING LEVEL")
        e_lbl.setObjectName("FieldLabel")
        effort_col.addWidget(e_lbl)

        self._effort_combo = QComboBox()
        self._effort_combo.setMinimumWidth(145)
        self._effort_combo.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        for level in ALLOWED_EFFORTS:
            self._effort_combo.addItem(level, level)
        self._set_effort_value(self._saved_effort)
        self._effort_combo.currentIndexChanged.connect(self._on_selection_changed)
        effort_col.addWidget(self._effort_combo)

        self._effort_hint = QLabel(EFFORT_HINTS.get(self._saved_effort, ""))
        self._effort_hint.setObjectName("HintLabel")
        self._effort_hint.setWordWrap(True)
        effort_col.addWidget(self._effort_hint)
        root.addLayout(effort_col, 1)

        # Right column: Save button
        btn_col = QVBoxLayout()
        btn_col.setContentsMargins(0, 14, 0, 0)
        btn_col.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
        self._save_btn = QPushButton("Save")
        self._save_btn.setFixedWidth(78)
        self._save_btn.setCursor(Qt.PointingHandCursor)
        self._save_btn.clicked.connect(self._emit_save)
        btn_col.addWidget(self._save_btn)
        root.addLayout(btn_col)

        self.apply_theme(self._mode)
        self._refresh_row_state()

    @staticmethod
    def _short_squad(squad: str) -> str:
        low = (squad or "").lower()
        if "commander" in low:
            return "Commander"
        if "squad 1" in low:
            return "Squad 1"
        if "squad 2" in low:
            return "Squad 2"
        if "squad 3" in low:
            return "Squad 3"
        return squad or "Other"

    @staticmethod
    def _short_tier(tier: str) -> str:
        low = (tier or "").lower()
        if any(t in low for t in ("paid", "pro", "ultra")):
            return "Pro / Ultra"
        if any(t in low for t in ("free", "plus")):
            return "Free / Plus"
        if "verify" in low or "eligible" in low or "blocked" in low:
            return "Verify"
        if "timeout" in low or "timed out" in low:
            return "Timeout"
        if "error" in low or "unknown" in low:
            return "Error"
        if "sign" in low or "unauth" in low:
            return "Signed Out"
        return tier or "Not Checked"

    def _populate_models(self) -> None:
        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        p = get_palette(self._mode)

        target_idx = 0
        for idx, opt in enumerate(self._options):
            if opt.locked:
                display = f"🔒 {opt.name} — Requires Pro/Ultra"
                tip = opt.reason or "Locked on this account. Requires Paid Pro / Ultra subscription."
                color = QColor(p["text_muted"])
            else:
                display = f"● {opt.name}"
                tip = "Available and unlocked on this account."
                color = QColor(p["text_primary"])
            # Store clean base model name in Qt.UserRole — never emojis or suffixes.
            self._model_combo.addItem(display, opt.name)
            self._model_combo.setItemData(idx, bool(opt.locked), _ROLE_LOCKED_DATA)
            self._model_combo.setItemData(idx, tip, Qt.ToolTipRole)
            self._model_combo.setItemData(idx, color, Qt.ForegroundRole)
            if self._saved_model and opt.name.lower() == self._saved_model.lower():
                target_idx = idx

        if self._model_combo.count() > 0:
            self._model_combo.setCurrentIndex(target_idx)
            if not self._saved_model:
                self._saved_model = str(self._model_combo.currentData(Qt.UserRole) or "")
        self._model_combo.blockSignals(False)

    def _set_effort_value(self, effort: str) -> None:
        self._effort_combo.blockSignals(True)
        idx = self._effort_combo.findData(effort)
        self._effort_combo.setCurrentIndex(idx if idx >= 0 else 2)
        self._effort_combo.blockSignals(False)

    def current_assignment(self) -> tuple[str, str, str]:
        """Return (role, clean_model_name, effort)."""
        model = str(self._model_combo.currentData(Qt.UserRole) or "").strip()
        effort = str(self._effort_combo.currentData() or "High").strip()
        return (self.record.role, model, effort)

    def is_dirty(self) -> bool:
        _, model, effort = self.current_assignment()
        return (model != self._saved_model) or (effort != self._saved_effort)

    def revert(self) -> None:
        self._model_combo.blockSignals(True)
        idx = self._model_combo.findData(self._saved_model, Qt.UserRole)
        if idx >= 0:
            self._model_combo.setCurrentIndex(idx)
        self._model_combo.blockSignals(False)
        self._set_effort_value(self._saved_effort)
        self._refresh_row_state()

    def _on_selection_changed(self) -> None:
        self._refresh_row_state()
        self.changed.emit()

    def _refresh_row_state(self) -> None:
        effort = str(self._effort_combo.currentData() or "High")
        self._effort_hint.setText(EFFORT_HINTS.get(effort, ""))

        is_locked = bool(self._model_combo.currentData(_ROLE_LOCKED_DATA))
        if is_locked:
            self._lock_hint.setText("Locked on this tier — requires Pro/Ultra")
        else:
            self._lock_hint.setText("")

        dirty = self.is_dirty()
        self.setProperty("dirty", dirty)
        p = get_palette(self._mode)
        self._dirty_dot.setStyleSheet(
            f"background-color: {p['warning'] if dirty else 'transparent'}; border-radius: 4px;"
        )
        self._save_btn.setEnabled(dirty)
        self._save_btn.setProperty("variant", "primary" if dirty else "")
        repolish(self._save_btn)
        repolish(self)

    def _emit_save(self) -> None:
        role, model, effort = self.current_assignment()
        self.save_clicked.emit(role, model, effort)

    def apply_theme(self, mode: str) -> None:
        self._mode = normalize_mode(mode)
        p = get_palette(self._mode)

        self._role_dot.setStyleSheet(f"background-color: {self._role_color}; border-radius: 4px;")
        sq_accent = squad_accent_color(self.record.squad, self._mode)
        self._squad_pill.setStyleSheet(
            pill_qss(sq_accent, hex_to_rgba(sq_accent, 0.14), hex_to_rgba(sq_accent, 0.38))
        )
        tfg, tbg, tborder = tier_badge_colors(self.record.tier, self._mode)
        self._tier_pill.setStyleSheet(pill_qss(tfg, tbg, tborder))

        # Re-color combo dropdown items for current mode
        for idx in range(self._model_combo.count()):
            locked = bool(self._model_combo.itemData(idx, _ROLE_LOCKED_DATA))
            color = QColor(p["text_muted"] if locked else p["text_primary"])
            self._model_combo.setItemData(idx, color, Qt.ForegroundRole)

        self._refresh_row_state()


class ModelsView(QWidget):
    """Per-role Model & Thinking-Level configuration matrix."""

    save_single_requested = pyqtSignal(str, str, str)
    save_all_requested = pyqtSignal(list)

    def __init__(self, parent: QWidget | None = None, theme_mode: str = "dark") -> None:
        super().__init__(parent)
        self.setObjectName("PageRoot")
        self._mode = normalize_mode(theme_mode)
        self._records: list[AccountRecord] = []
        self._assignments: dict[str, tuple[str, str]] = {}
        self._rows_by_role: dict[str, _ModelRowCard] = {}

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
        title = QLabel("Models & Thinking Levels")
        title.setObjectName("PageTitle")
        titles.addWidget(title)
        sub = QLabel(
            "Assign default AI model and reasoning effort per role. Locked Pro/Ultra models are clearly marked."
        )
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        titles.addWidget(sub)
        header.addLayout(titles, 1)

        self._dirty_pill = QLabel("All saved")
        self._dirty_pill.setObjectName("BadgePill")
        self._dirty_pill.setProperty("tone", "success")
        header.addWidget(self._dirty_pill, 0, Qt.AlignVCenter)
        root.addLayout(header)

        # Toolbar
        toolbar = QFrame()
        toolbar.setObjectName("ToolbarCard")
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(12, 10, 12, 10)
        tb.setSpacing(10)

        sq_lbl = QLabel("Squad:")
        sq_lbl.setObjectName("MutedLabel")
        tb.addWidget(sq_lbl)

        self._squad_filter = QComboBox()
        self._squad_filter.setMinimumWidth(210)
        self._squad_filter.addItem("All Squads", "all")
        for sq_name, _ in SQUADS:
            self._squad_filter.addItem(sq_name, sq_name)
        self._squad_filter.currentIndexChanged.connect(self._apply_filter)
        tb.addWidget(self._squad_filter)

        tb.addStretch(1)

        self._revert_btn = QPushButton("Revert Unsaved")
        self._revert_btn.setCursor(Qt.PointingHandCursor)
        self._revert_btn.setEnabled(False)
        self._revert_btn.clicked.connect(self._on_revert_all)
        tb.addWidget(self._revert_btn)

        self._save_all_btn = QPushButton("Save All")
        self._save_all_btn.setProperty("variant", "primary")
        self._save_all_btn.setCursor(Qt.PointingHandCursor)
        self._save_all_btn.setEnabled(False)
        self._save_all_btn.clicked.connect(self._on_save_all)
        tb.addWidget(self._save_all_btn)
        root.addWidget(toolbar)

        # Status feedback banner
        self._status_banner = QFrame()
        self._status_banner.setObjectName("StatusBanner")
        self._status_banner.setProperty("tone", "info")
        self._status_banner.setVisible(False)
        sb = QHBoxLayout(self._status_banner)
        sb.setContentsMargins(12, 8, 12, 8)
        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        sb.addWidget(self._status_label, 1)
        close_btn = QPushButton("Dismiss")
        close_btn.setProperty("variant", "ghost")
        close_btn.setProperty("size", "compact")
        close_btn.clicked.connect(lambda: self._status_banner.setVisible(False))
        sb.addWidget(close_btn)
        root.addWidget(self._status_banner)

        # Scrollable rows
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll_content = QWidget()
        self._scroll_content.setObjectName("ScrollContent")
        self._rows_layout = QVBoxLayout(self._scroll_content)
        self._rows_layout.setContentsMargins(0, 2, 6, 12)
        self._rows_layout.setSpacing(10)
        self._scroll.setWidget(self._scroll_content)
        root.addWidget(self._scroll, 1)

        self._squad_headers: dict[str, QLabel] = {}
        self._rebuild_rows()

    # ------------------------------------------------------------------
    # Public API (ARCH_CONTRACT.md)
    # ------------------------------------------------------------------

    def set_data(self, records: list[AccountRecord], assignments: dict[str, Any]) -> None:
        """Populate model matrix rows from account records and saved models.conf assignments."""
        self._records = list(records or [])
        normalized: dict[str, tuple[str, str]] = {}
        for role, raw in (assignments or {}).items():
            normalized[str(role)] = _extract_assignment(raw)
        self._assignments = normalized
        self._rebuild_rows()
        self._update_dirty_summary()

    def set_status(self, message: str, is_error: bool = False) -> None:
        """Show feedback message after save/validation actions."""
        clean = redact_secrets(message).strip()
        if not clean:
            self._status_banner.setVisible(False)
            return
        self._status_label.setText(clean)
        self._status_banner.setProperty("tone", "error" if is_error else "success")
        repolish(self._status_banner)
        self._status_banner.setVisible(True)

    def get_pending_updates(self) -> list[tuple[str, str, str]]:
        """Return list of (role, model, effort) for rows with unsaved changes."""
        pending: list[tuple[str, str, str]] = []
        for row in self._rows_by_role.values():
            if row.is_dirty():
                pending.append(row.current_assignment())
        return pending

    def apply_theme(self, mode: str) -> None:
        """Refresh dynamic inline styling for dark or light mode."""
        self._mode = normalize_mode(mode)
        for row in self._rows_by_role.values():
            row.apply_theme(self._mode)
        self._update_dirty_summary()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _rebuild_rows(self) -> None:
        self._rows_by_role.clear()
        self._squad_headers.clear()
        _clear_layout(self._rows_layout)

        if not self._records:
            empty = QFrame()
            empty.setObjectName("EmptyCard")
            el = QVBoxLayout(empty)
            el.setContentsMargins(24, 34, 24, 34)
            lbl = QLabel("No accounts loaded yet. Load or refresh accounts to configure per-role models.")
            lbl.setObjectName("MutedLabel")
            lbl.setAlignment(Qt.AlignCenter)
            el.addWidget(lbl)
            self._rows_layout.addWidget(empty)
            self._rows_layout.addStretch(1)
            return

        grouped: dict[str, list[AccountRecord]] = {}
        for rec in self._records:
            sq = rec.squad or get_squad_for_role(rec.role)
            grouped.setdefault(sq, []).append(rec)

        ordered_squads = [name for name, _ in SQUADS if name in grouped]
        for extra in grouped:
            if extra not in ordered_squads:
                ordered_squads.append(extra)

        for sq_name in ordered_squads:
            hdr = QLabel(sq_name.upper())
            hdr.setObjectName("SectionTitle")
            accent = squad_accent_color(sq_name, self._mode)
            hdr.setStyleSheet(f"color: {accent}; padding: 6px 2px 0 2px;")
            hdr.setProperty("squad_name", sq_name)
            self._squad_headers[sq_name] = hdr
            self._rows_layout.addWidget(hdr)

            for rec in grouped[sq_name]:
                saved_model, saved_effort = self._assignments.get(rec.role, ("", "High"))
                row = _ModelRowCard(rec, saved_model, saved_effort, self._mode)
                row.changed.connect(self._update_dirty_summary)
                row.save_clicked.connect(self.save_single_requested.emit)
                self._rows_by_role[rec.role] = row
                self._rows_layout.addWidget(row)

        self._rows_layout.addStretch(1)
        self._apply_filter()

    def _apply_filter(self) -> None:
        selected_sq = str(self._squad_filter.currentData() or "all")
        for sq_name, hdr in self._squad_headers.items():
            hdr.setVisible(selected_sq in ("all", sq_name))
        for row in self._rows_by_role.values():
            rec_sq = row.record.squad or get_squad_for_role(row.record.role)
            row.setVisible(selected_sq in ("all", rec_sq))

    def _update_dirty_summary(self) -> None:
        pending = self.get_pending_updates()
        count = len(pending)
        if count > 0:
            label = "1 unsaved change" if count == 1 else f"{count} unsaved changes"
            self._dirty_pill.setText(label)
            self._dirty_pill.setProperty("tone", "warning")
        else:
            self._dirty_pill.setText("All saved")
            self._dirty_pill.setProperty("tone", "success")
        repolish(self._dirty_pill)
        self._save_all_btn.setEnabled(count > 0)
        self._revert_btn.setEnabled(count > 0)

    def _on_save_all(self) -> None:
        pending = self.get_pending_updates()
        if pending:
            self.save_all_requested.emit(pending)

    def _on_revert_all(self) -> None:
        for row in self._rows_by_role.values():
            if row.is_dirty():
                row.revert()
        self._update_dirty_summary()
