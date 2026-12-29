"""Portable XDG settings, appearance, polling, and AI Commander defaults view."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PyQt5.QtCore import QLocale, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from tonytak_cc.core.interfaces import (
    ALLOWED_EFFORTS,
    CANONICAL_MODELS,
    EFFORT_HINTS,
    AppSettings,
    redact_secrets,
)
from tonytak_cc.ui.theme import normalize_mode, repolish

CHAT_SENDERS: tuple[str, ...] = ("admin", "owner", "user")


class SettingsView(QWidget):
    """Settings page for paths, binaries, dark/light theme, polling interval, and AI defaults."""

    settings_saved = pyqtSignal(dict)
    theme_changed = pyqtSignal(str)
    auto_detect_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None, theme_mode: str = "dark") -> None:
        super().__init__(parent)
        self.setObjectName("PageRoot")
        self._mode = normalize_mode(theme_mode)
        self._config_dir = ""
        self._data_dir = ""
        self._chat_db_path = ""

        self._build_ui()
        self.apply_theme(self._mode)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 14)
        outer.setSpacing(14)

        # Header
        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(2)
        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        titles.addWidget(title)
        sub = QLabel(
            "Configure portable XDG paths, CLI binaries, appearance, polling interval, and AI Commander defaults."
        )
        sub.setObjectName("PageSubtitle")
        titles.addWidget(sub)
        outer.addLayout(titles)

        # Scroll area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("ScrollContent")
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 0, 6, 12)
        body.setSpacing(12)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        body.addWidget(self._build_paths_card())
        body.addWidget(self._build_appearance_card())
        body.addWidget(self._build_ai_card())
        body.addStretch(1)

        # Action footer card
        footer = QFrame()
        footer.setObjectName("FooterBar")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(14, 10, 14, 10)
        fl.setSpacing(10)

        self._status_lbl = QLabel("")
        self._status_lbl.setObjectName("MutedLabel")
        self._status_lbl.setWordWrap(True)
        fl.addWidget(self._status_lbl, 1)

        self._detect_btn = QPushButton("Auto-Detect Binaries")
        self._detect_btn.setCursor(Qt.PointingHandCursor)
        self._detect_btn.clicked.connect(self.auto_detect_requested.emit)
        fl.addWidget(self._detect_btn)

        self._save_btn = QPushButton("Save Settings")
        self._save_btn.setProperty("variant", "primary")
        self._save_btn.setCursor(Qt.PointingHandCursor)
        self._save_btn.clicked.connect(self._on_save)
        fl.addWidget(self._save_btn)
        outer.addWidget(footer)

    def _build_paths_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SettingsCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 15, 16, 15)
        lay.setSpacing(10)

        head = QHBoxLayout()
        t = QLabel("Paths & Binaries")
        t.setObjectName("CardTitle")
        head.addWidget(t)
        head.addStretch(1)
        detect_inline = QPushButton("Auto-Detect")
        detect_inline.setProperty("size", "compact")
        detect_inline.setCursor(Qt.PointingHandCursor)
        detect_inline.clicked.connect(self.auto_detect_requested.emit)
        head.addWidget(detect_inline)
        lay.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(9)

        self._profiles_dir_edit = self._add_path_row(grid, 0, "Profiles Directory", "dir")
        self._agy_bin_edit = self._add_path_row(grid, 1, "agy Binary", "file")
        self._chrome_cfg_edit = self._add_path_row(grid, 2, "Chrome Config Dir", "dir")
        self._chrome_bin_edit = self._add_path_row(grid, 3, "Chrome Binary", "file")
        self._group_bin_edit = self._add_path_row(grid, 4, "group Binary", "file")

        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        div = QFrame()
        div.setObjectName("SubtleDivider")
        lay.addWidget(div)

        ro_grid = QGridLayout()
        ro_grid.setHorizontalSpacing(10)
        ro_grid.setVerticalSpacing(6)
        self._xdg_cfg_edit = self._add_readonly_row(ro_grid, 0, "XDG Config Dir")
        self._xdg_data_edit = self._add_readonly_row(ro_grid, 1, "XDG Data Dir")
        self._chat_db_edit = self._add_readonly_row(ro_grid, 2, "team_bus.db")
        ro_grid.setColumnStretch(1, 1)
        lay.addLayout(ro_grid)
        return card

    def _add_path_row(self, grid: QGridLayout, row: int, label: str, kind: str) -> QLineEdit:
        lbl = QLabel(label)
        lbl.setObjectName("MutedLabel")
        lbl.setMinimumWidth(140)
        grid.addWidget(lbl, row, 0)

        edit = QLineEdit()
        grid.addWidget(edit, row, 1)

        browse = QPushButton("Browse…")
        browse.setProperty("size", "compact")
        browse.setCursor(Qt.PointingHandCursor)
        browse.clicked.connect(lambda: self._browse_path(edit, label, kind))
        grid.addWidget(browse, row, 2)
        return edit

    def _add_readonly_row(self, grid: QGridLayout, row: int, label: str) -> QLineEdit:
        lbl = QLabel(label)
        lbl.setObjectName("HintLabel")
        lbl.setMinimumWidth(140)
        grid.addWidget(lbl, row, 0)

        edit = QLineEdit()
        edit.setReadOnly(True)
        edit.setProperty("readonly", True)
        grid.addWidget(edit, row, 1)
        return edit

    def _build_appearance_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SettingsCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 15, 16, 15)
        lay.setSpacing(12)

        t = QLabel("Appearance & Polling")
        t.setObjectName("CardTitle")
        lay.addWidget(t)

        # Theme toggle
        theme_row = QHBoxLayout()
        theme_row.setSpacing(10)
        tl = QLabel("Theme")
        tl.setObjectName("MutedLabel")
        tl.setMinimumWidth(140)
        theme_row.addWidget(tl)

        self._dark_btn = QPushButton("Dark")
        self._dark_btn.setObjectName("SegmentBtn")
        self._dark_btn.setCheckable(True)
        self._dark_btn.setCursor(Qt.PointingHandCursor)
        self._dark_btn.clicked.connect(lambda: self._select_theme("dark", emit=True))
        theme_row.addWidget(self._dark_btn)

        self._light_btn = QPushButton("Light")
        self._light_btn.setObjectName("SegmentBtn")
        self._light_btn.setCheckable(True)
        self._light_btn.setCursor(Qt.PointingHandCursor)
        self._light_btn.clicked.connect(lambda: self._select_theme("light", emit=True))
        theme_row.addWidget(self._light_btn)
        theme_row.addStretch(1)
        lay.addLayout(theme_row)

        # Poll interval slider + spinbox
        poll_row = QHBoxLayout()
        poll_row.setSpacing(10)
        pl = QLabel("Poll Interval")
        pl.setObjectName("MutedLabel")
        pl.setMinimumWidth(140)
        poll_row.addWidget(pl)

        self._poll_slider = QSlider(Qt.Horizontal)
        self._poll_slider.setRange(500, 15000)
        self._poll_slider.setSingleStep(250)
        self._poll_slider.setPageStep(1000)
        poll_row.addWidget(self._poll_slider, 1)

        self._poll_spin = QSpinBox()
        self._poll_spin.setLocale(QLocale(QLocale.C))
        self._poll_spin.setRange(500, 15000)
        self._poll_spin.setSingleStep(250)
        self._poll_spin.setSuffix(" ms")
        self._poll_spin.setMinimumWidth(105)
        poll_row.addWidget(self._poll_spin)

        self._poll_hint = QLabel("2.5s refresh")
        self._poll_hint.setObjectName("HintLabel")
        self._poll_hint.setMinimumWidth(85)
        poll_row.addWidget(self._poll_hint)

        self._poll_slider.valueChanged.connect(self._on_poll_slider_changed)
        self._poll_spin.valueChanged.connect(self._on_poll_spin_changed)
        self._poll_spin.setValue(2500)
        lay.addLayout(poll_row)
        return card

    def _build_ai_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SettingsCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 15, 16, 15)
        lay.setSpacing(10)

        t = QLabel("AI Commander Defaults")
        t.setObjectName("CardTitle")
        lay.addWidget(t)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        s_lbl = QLabel("Default Chat Sender")
        s_lbl.setObjectName("MutedLabel")
        s_lbl.setMinimumWidth(140)
        grid.addWidget(s_lbl, 0, 0)
        self._sender_combo = QComboBox()
        for sender in CHAT_SENDERS:
            self._sender_combo.addItem(sender, sender)
        grid.addWidget(self._sender_combo, 0, 1)

        m_lbl = QLabel("Default AI Model")
        m_lbl.setObjectName("MutedLabel")
        grid.addWidget(m_lbl, 1, 0)
        self._model_combo = QComboBox()
        for model in CANONICAL_MODELS:
            self._model_combo.addItem(model, model)
        grid.addWidget(self._model_combo, 1, 1)

        e_lbl = QLabel("Thinking Level")
        e_lbl.setObjectName("MutedLabel")
        grid.addWidget(e_lbl, 2, 0)
        effort_wrap = QVBoxLayout()
        effort_wrap.setSpacing(4)
        self._effort_combo = QComboBox()
        for level in ALLOWED_EFFORTS:
            self._effort_combo.addItem(level, level)
        self._effort_combo.currentIndexChanged.connect(self._update_effort_hint)
        effort_wrap.addWidget(self._effort_combo)
        self._effort_hint = QLabel("")
        self._effort_hint.setObjectName("HintLabel")
        effort_wrap.addWidget(self._effort_hint)
        grid.addLayout(effort_wrap, 2, 1)

        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        self._update_effort_hint()
        return card

    # ------------------------------------------------------------------
    # Public API (ARCH_CONTRACT.md)
    # ------------------------------------------------------------------

    def load_from_settings(self, settings: AppSettings) -> None:
        """Populate form fields from an AppSettings instance."""
        self._profiles_dir_edit.setText(str(settings.profiles_dir))
        self._agy_bin_edit.setText(str(settings.agy_bin or ""))
        self._chrome_cfg_edit.setText(str(settings.chrome_config_dir))
        self._chrome_bin_edit.setText(str(settings.chrome_bin or ""))
        self._group_bin_edit.setText(str(settings.group_bin or ""))

        self._config_dir = str(settings.config_dir)
        self._data_dir = str(settings.data_dir)
        self._chat_db_path = str(settings.chat_db_path)
        self._xdg_cfg_edit.setText(self._config_dir)
        self._xdg_data_edit.setText(self._data_dir)
        self._chat_db_edit.setText(self._chat_db_path)

        self._select_theme(settings.theme, emit=False)
        clamped = max(500, min(15000, int(settings.poll_interval_ms or 2500)))
        self._poll_spin.setValue(clamped)

        s_idx = self._sender_combo.findData(settings.default_chat_sender)
        self._sender_combo.setCurrentIndex(s_idx if s_idx >= 0 else 0)

        m_idx = self._model_combo.findData(settings.default_ai_model)
        if m_idx < 0 and settings.default_ai_model:
            self._model_combo.addItem(settings.default_ai_model, settings.default_ai_model)
            m_idx = self._model_combo.count() - 1
        self._model_combo.setCurrentIndex(m_idx if m_idx >= 0 else 0)

        e_idx = self._effort_combo.findData(settings.default_ai_effort)
        self._effort_combo.setCurrentIndex(e_idx if e_idx >= 0 else 2)
        self._update_effort_hint()

    def to_settings_dict(self) -> dict[str, Any]:
        """Serialize current UI state into a JSON-safe dictionary compatible with AppSettings."""
        return {
            "profiles_dir": self._profiles_dir_edit.text().strip(),
            "agy_bin": self._agy_bin_edit.text().strip(),
            "chrome_config_dir": self._chrome_cfg_edit.text().strip(),
            "chrome_bin": self._chrome_bin_edit.text().strip(),
            "group_bin": self._group_bin_edit.text().strip(),
            "config_dir": self._config_dir or self._xdg_cfg_edit.text().strip(),
            "data_dir": self._data_dir or self._xdg_data_edit.text().strip(),
            "theme": self._mode,
            "poll_interval_ms": int(self._poll_spin.value()),
            "default_chat_sender": str(self._sender_combo.currentData() or "admin"),
            "default_ai_model": str(self._model_combo.currentData() or CANONICAL_MODELS[2]),
            "default_ai_effort": str(self._effort_combo.currentData() or "High"),
        }

    def set_status(self, message: str, is_error: bool = False) -> None:
        """Display inline status feedback in the footer bar."""
        clean = redact_secrets(message).strip()
        self._status_lbl.setText(clean)
        color = "#ef4444" if is_error else ("#059669" if self._mode == "light" else "#34d399")
        if not clean:
            self._status_lbl.setStyleSheet("")
        else:
            self._status_lbl.setStyleSheet(f"color: {color}; font-weight: 600; font-size: 12px;")

    def apply_theme(self, mode: str) -> None:
        """Synchronize Dark/Light toggle buttons without re-emitting theme_changed."""
        self._select_theme(mode, emit=False)

    # ------------------------------------------------------------------
    # Internal handlers
    # ------------------------------------------------------------------

    def _browse_path(self, target: QLineEdit, title: str, kind: str) -> None:
        start = target.text().strip() or str(Path.home())
        if kind == "dir":
            chosen = QFileDialog.getExistingDirectory(self, f"Select {title}", start)
        else:
            chosen, _ = QFileDialog.getOpenFileName(self, f"Select {title}", start)
        if chosen:
            target.setText(chosen)

    def _select_theme(self, mode: str, emit: bool) -> None:
        norm = normalize_mode(mode)
        changed = norm != self._mode
        self._mode = norm
        self._dark_btn.blockSignals(True)
        self._light_btn.blockSignals(True)
        self._dark_btn.setChecked(norm == "dark")
        self._light_btn.setChecked(norm == "light")
        self._dark_btn.blockSignals(False)
        self._light_btn.blockSignals(False)
        repolish(self._dark_btn)
        repolish(self._light_btn)
        if emit and changed:
            self.theme_changed.emit(norm)

    def _on_poll_slider_changed(self, value: int) -> None:
        self._poll_spin.blockSignals(True)
        self._poll_spin.setValue(value)
        self._poll_spin.blockSignals(False)
        self._poll_hint.setText(f"{value / 1000:.1f}s refresh")

    def _on_poll_spin_changed(self, value: int) -> None:
        self._poll_slider.blockSignals(True)
        self._poll_slider.setValue(value)
        self._poll_slider.blockSignals(False)
        self._poll_hint.setText(f"{value / 1000:.1f}s refresh")

    def _update_effort_hint(self) -> None:
        level = str(self._effort_combo.currentData() or "High")
        self._effort_hint.setText(EFFORT_HINTS.get(level, ""))

    def _on_save(self) -> None:
        self.settings_saved.emit(self.to_settings_dict())
