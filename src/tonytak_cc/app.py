"""Main PyQt5 application window wiring Core, Comms, Onboarding, and Chat views."""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path
from typing import Any

from PyQt5.QtCore import Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QIcon
from PyQt5.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from tonytak_cc import __app_name__, __version__
from tonytak_cc.core.accounts import (
    load_accounts_report,
    merge_single_account,
    run_check_accounts,
)
from tonytak_cc.core.chat_bus import ChatBus
from tonytak_cc.core.chrome_discovery import (
    discover_chrome_profiles,
    link_role_profile,
    open_url_in_chrome,
    unlink_role_profile,
)
from tonytak_cc.core.config import (
    detect_agy_bin,
    detect_chrome_bin,
    detect_group_bin,
    load_settings,
    save_settings,
    settings_from_dict,
)
from tonytak_cc.core.interfaces import (
    CANONICAL_MODELS,
    AccountRecord,
    AppSettings,
    ChromeProfile,
    WorkerStatus,
    redact_secrets,
)
from tonytak_cc.core.mcp_bridge import get_bridge_status
from tonytak_cc.core.models_store import (
    load_models_conf,
    remove_role_from_models_conf,
    save_models_conf,
)
from tonytak_cc.core.orchestrator import (
    read_worker_status,
    run_agy_login,
    run_ai_prompt,
)
from tonytak_cc.ui.accounts_view import AccountsView
from tonytak_cc.ui.chat_view import ChatView
from tonytak_cc.ui.models_view import ModelsView
from tonytak_cc.ui.onboarding_wizard import OnboardingWizard
from tonytak_cc.ui.settings_view import SettingsView
from tonytak_cc.ui.theme import apply_theme, get_palette, hex_to_rgba

_ICON_PATH = Path(__file__).resolve().parent / "resources" / "icon.svg"


class _AccountsRefreshWorker(QThread):
    """Background thread running single-role or full account quota refresh."""

    completed = pyqtSignal(dict, str)  # (result, role)

    def __init__(
        self,
        settings: AppSettings,
        role: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._role = role.strip()
        self.cancel_event = threading.Event()

    def run(self) -> None:
        result = run_check_accounts(
            role=self._role or None,
            script_path=self._settings.check_accounts_script_path,
            report_path=self._settings.accounts_report_path,
            agy_bin=self._settings.agy_bin,
            profiles_dir=self._settings.profiles_dir,
            cancel_event=self.cancel_event,
        )
        self.completed.emit(result, self._role)


class _AiPromptWorker(QThread):
    """Background thread executing `agy -p` with live redacted output streaming."""

    chunk_ready = pyqtSignal(str)
    completed = pyqtSignal(dict, float)  # (result, elapsed_seconds)

    def __init__(
        self,
        settings: AppSettings,
        prompt: str,
        model: str,
        effort: str,
        continue_session: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._prompt = prompt
        self._model = model
        self._effort = effort
        self._continue = continue_session
        self.cancel_event = threading.Event()

    def run(self) -> None:
        started = time.monotonic()

        def _on_line(line: str) -> None:
            safe = redact_secrets(line)
            self.chunk_ready.emit(f"{safe}\n")

        agy_bin = self._settings.agy_bin or detect_agy_bin()
        result = run_ai_prompt(
            agy_bin=agy_bin,
            prompt=self._prompt,
            model=self._model,
            effort=self._effort,
            continue_session=self._continue,
            role="altoy",
            profiles_dir=self._settings.profiles_dir,
            on_line=_on_line,
            cancel_event=self.cancel_event,
            timeout=300,
        )
        elapsed = time.monotonic() - started
        self.completed.emit(result, elapsed)


class _LoginWorker(QThread):
    """Background thread running `agy login` routed to a chosen Chrome profile."""

    log_line = pyqtSignal(str)
    completed = pyqtSignal(dict, str, str)  # (result, role, chrome_profile_dir)

    def __init__(
        self,
        settings: AppSettings,
        role: str,
        chrome_profile_dir: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._role = role.strip()
        self._chrome_profile_dir = chrome_profile_dir.strip() or "Default"
        self.cancel_event = threading.Event()

    def run(self) -> None:
        def _on_line(line: str) -> None:
            self.log_line.emit(redact_secrets(line))

        agy_bin = self._settings.agy_bin or detect_agy_bin()
        chrome_bin = self._settings.chrome_bin or detect_chrome_bin()
        result = run_agy_login(
            agy_bin=agy_bin,
            role=self._role,
            profiles_dir=self._settings.profiles_dir,
            chrome_profile_dir=self._chrome_profile_dir,
            chrome_bin=chrome_bin,
            chrome_config_dir=self._settings.chrome_config_dir,
            on_line=_on_line,
            cancel_event=self.cancel_event,
            timeout=180,
        )
        self.completed.emit(result, self._role, self._chrome_profile_dir)


class MainWindow(QMainWindow):
    """Primary desktop window hosting navigation rail and all five views."""

    _NAV_ITEMS: tuple[tuple[str, str, str], ...] = (
        ("dashboard", "Dashboard", "Accounts, tiers, and live quota telemetry"),
        ("models", "Models & Thinking", "Per-account model selection & reasoning effort"),
        ("chat", "AI & Team Chat", "ChatGPT-style AI Commander & SQLite event bus"),
        ("onboarding", "Onboarding", "Link Chrome profiles & guided Google verification"),
        ("settings", "Settings", "Portable XDG paths, binaries, theme & defaults"),
    )

    def __init__(
        self,
        settings: AppSettings | None = None,
        settings_path: Path | None = None,
        auto_poll: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings_path = settings_path
        self._settings = settings if settings is not None else load_settings(settings_path)
        if not self._settings.agy_bin:
            self._settings.agy_bin = detect_agy_bin()
        if not self._settings.chrome_bin:
            self._settings.chrome_bin = detect_chrome_bin()
        if not self._settings.group_bin:
            self._settings.group_bin = detect_group_bin()

        self._report: dict[str, Any] = {}
        self._records: list[AccountRecord] = []
        self._chrome_profiles: list[ChromeProfile] = []
        self._assignments: dict[str, Any] = {}
        self._chat_bus = self._create_chat_bus(self._settings)

        self._refresh_worker: _AccountsRefreshWorker | None = None
        self._ai_worker: _AiPromptWorker | None = None
        self._login_worker: _LoginWorker | None = None
        self._last_worker_busy: bool = False
        self._last_channel_counts: dict[str, int] = {}

        self.setWindowTitle(f"{__app_name__} v{__version__}")
        self.resize(1380, 860)
        self.setMinimumSize(1120, 720)
        if _ICON_PATH.is_file():
            self.setWindowIcon(QIcon(str(_ICON_PATH)))

        self._build_ui()
        self._wire_signals()
        self.apply_theme_mode(self._settings.theme)
        self.reload_all()

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(max(500, int(self._settings.poll_interval_ms)))
        self._poll_timer.timeout.connect(self._on_poll_tick)
        if auto_poll:
            self._poll_timer.start()

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    @staticmethod
    def _create_chat_bus(settings: AppSettings) -> ChatBus:
        group_bin = Path(settings.group_bin) if settings.group_bin else None
        bus = ChatBus(
            db_path=settings.chat_db_path,
            legacy_log_path=settings.group_chat_log_path,
            legacy_lock_path=settings.group_lock_path,
            group_bin=group_bin,
        )
        bus.init_db()
        return bus

    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("AppRoot")
        self.setCentralWidget(root)

        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- Left Navigation Rail ---
        self._nav_rail = QFrame(root)
        self._nav_rail.setObjectName("NavRail")
        self._nav_rail.setFixedWidth(224)
        rail_layout = QVBoxLayout(self._nav_rail)
        rail_layout.setContentsMargins(14, 18, 14, 16)
        rail_layout.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        icon_lbl = QLabel(self._nav_rail)
        if _ICON_PATH.is_file():
            icon_lbl.setPixmap(QIcon(str(_ICON_PATH)).pixmap(34, 34))
        brand_row.addWidget(icon_lbl)

        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        title_lbl = QLabel("tonytak", self._nav_rail)
        title_lbl.setObjectName("BrandTitle")
        sub_lbl = QLabel(f"Control Center · v{__version__}", self._nav_rail)
        sub_lbl.setObjectName("BrandSubtitle")
        brand_text.addWidget(title_lbl)
        brand_text.addWidget(sub_lbl)
        brand_row.addLayout(brand_text, 1)
        rail_layout.addLayout(brand_row)
        rail_layout.addSpacing(14)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: dict[str, QPushButton] = {}
        for idx, (key, label, tooltip) in enumerate(self._NAV_ITEMS):
            btn = QPushButton(label.replace("&", "&&"), self._nav_rail)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(tooltip)
            btn.setMinimumHeight(38)
            btn.clicked.connect(lambda _checked, i=idx, k=key: self._select_page(i, k))
            self._nav_group.addButton(btn, idx)
            self._nav_buttons[key] = btn
            rail_layout.addWidget(btn)

        rail_layout.addStretch(1)

        # Bottom rail status card
        self._rail_status = QFrame(self._nav_rail)
        self._rail_status.setObjectName("RailStatusCard")
        rs_layout = QVBoxLayout(self._rail_status)
        rs_layout.setContentsMargins(10, 10, 10, 10)
        rs_layout.setSpacing(4)
        self._rail_worker_lbl = QLabel("● Worker: Idle", self._rail_status)
        self._rail_worker_lbl.setWordWrap(True)
        self._rail_bridge_lbl = QLabel("Bus: SQLite WAL", self._rail_status)
        self._rail_bridge_lbl.setWordWrap(True)
        rs_layout.addWidget(self._rail_worker_lbl)
        rs_layout.addWidget(self._rail_bridge_lbl)
        rail_layout.addWidget(self._rail_status)

        outer.addWidget(self._nav_rail)

        # --- Right Content Column ---
        content_col = QWidget(root)
        content_col.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        col_layout = QVBoxLayout(content_col)
        col_layout.setContentsMargins(0, 0, 0, 0)
        col_layout.setSpacing(0)

        # Compact Top Header Bar
        self._topbar = QFrame(content_col)
        self._topbar.setObjectName("TopHeaderBar")
        self._topbar.setFixedHeight(54)
        tb_layout = QHBoxLayout(self._topbar)
        tb_layout.setContentsMargins(20, 0, 20, 0)
        tb_layout.setSpacing(12)

        title_stack = QVBoxLayout()
        title_stack.setSpacing(1)
        self._page_title = QLabel("Dashboard", self._topbar)
        self._page_title.setObjectName("PageTitle")
        self._page_subtitle = QLabel("Accounts, tiers, and live quota telemetry", self._topbar)
        self._page_subtitle.setObjectName("PageSubtitle")
        title_stack.addWidget(self._page_title)
        title_stack.addWidget(self._page_subtitle)
        tb_layout.addLayout(title_stack, 1)

        self._topbar_worker_pill = QLabel("Worker: Idle", self._topbar)
        self._topbar_worker_pill.setObjectName("WorkerPill")
        tb_layout.addWidget(self._topbar_worker_pill)

        self._theme_toggle_btn = QPushButton("Light Mode", self._topbar)
        self._theme_toggle_btn.setObjectName("SecondaryButton")
        self._theme_toggle_btn.setCursor(Qt.PointingHandCursor)
        self._theme_toggle_btn.setMinimumHeight(30)
        self._theme_toggle_btn.clicked.connect(self._toggle_theme)
        tb_layout.addWidget(self._theme_toggle_btn)

        col_layout.addWidget(self._topbar)

        # Stacked Views
        self._stack = QStackedWidget(content_col)
        self.accounts_view = AccountsView(self._stack, theme_mode=self._settings.theme)
        self.models_view = ModelsView(self._stack, theme_mode=self._settings.theme)
        self.chat_view = ChatView(self._stack)
        self.onboarding_wizard = OnboardingWizard(self._stack, theme_mode=self._settings.theme)
        self.settings_view = SettingsView(self._stack, theme_mode=self._settings.theme)

        self._stack.addWidget(self.accounts_view)
        self._stack.addWidget(self.models_view)
        self._stack.addWidget(self.chat_view)
        self._stack.addWidget(self.onboarding_wizard)
        self._stack.addWidget(self.settings_view)
        col_layout.addWidget(self._stack, 1)

        outer.addWidget(content_col, 1)

        self._nav_buttons["dashboard"].setChecked(True)
        self._select_page(0, "dashboard")

    def _wire_signals(self) -> None:
        # Accounts View
        self.accounts_view.refresh_role_requested.connect(self._on_refresh_role)
        self.accounts_view.refresh_all_requested.connect(self._on_refresh_all)
        self.accounts_view.cancel_requested.connect(self._on_cancel_refresh)
        self.accounts_view.verify_account_requested.connect(self._on_verify_account)
        self.accounts_view.link_chrome_requested.connect(self._on_link_chrome_from_dashboard)
        self.accounts_view.open_models_requested.connect(lambda _role: self._select_page(1, "models"))

        # Models View
        self.models_view.save_single_requested.connect(self._on_save_single_model)
        self.models_view.save_all_requested.connect(self._on_save_all_models)

        # Chat View
        self.chat_view.channel_changed.connect(self._on_channel_changed)
        self.chat_view.send_ai_requested.connect(self._on_send_ai)
        self.chat_view.send_team_requested.connect(self._on_send_team)
        self.chat_view.cancel_ai_requested.connect(self._on_cancel_ai)
        self.chat_view.file_link_clicked.connect(self._on_file_link_clicked)

        # Onboarding Wizard
        self.onboarding_wizard.refresh_discovery_requested.connect(self.reload_discovery)
        self.onboarding_wizard.link_requested.connect(self._on_link_account)
        self.onboarding_wizard.open_verification_requested.connect(self._on_open_verification)
        self.onboarding_wizard.retry_signin_requested.connect(self._on_retry_signin)
        self.onboarding_wizard.unlink_requested.connect(self._on_unlink_account)
        self.onboarding_wizard.cancel_login_requested.connect(self._on_cancel_login)

        # Settings View
        self.settings_view.settings_saved.connect(self._on_settings_saved)
        self.settings_view.theme_changed.connect(self._on_theme_changed)
        self.settings_view.auto_detect_requested.connect(self._on_auto_detect_binaries)

    # ------------------------------------------------------------------
    # Navigation & Theme
    # ------------------------------------------------------------------

    def _select_page(self, index: int, key: str) -> None:
        self._stack.setCurrentIndex(index)
        if key in self._nav_buttons:
            self._nav_buttons[key].setChecked(True)
        for item_key, label, desc in self._NAV_ITEMS:
            if item_key == key:
                self._page_title.setText(label)
                self._page_subtitle.setText(desc)
                break

    def _toggle_theme(self) -> None:
        new_mode = "light" if self._settings.theme == "dark" else "dark"
        self._on_theme_changed(new_mode)
        self._settings.theme = new_mode
        self.settings_view.load_from_settings(self._settings)
        try:
            save_settings(self._settings, self._settings_path)
        except OSError:
            pass

    def _on_theme_changed(self, mode: str) -> None:
        self._settings.theme = "light" if str(mode).lower() == "light" else "dark"
        self.apply_theme_mode(self._settings.theme)

    def apply_theme_mode(self, mode: str) -> None:
        """Apply dark/light palette and QSS coherently across window and all views."""
        clean = "light" if str(mode).lower() == "light" else "dark"
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, clean)

        p = get_palette(clean)
        self._nav_rail.setStyleSheet(
            f"#NavRail {{ background: {p['bg_surface']}; border-right: 1px solid {p['border']}; }}"
            f"#BrandTitle {{ color: {p['text_primary']}; font-size: 16px; font-weight: 700; }}"
            f"#BrandSubtitle {{ color: {p['text_muted']}; font-size: 11px; }}"
            f"#NavButton {{ text-align: left; padding: 8px 12px; border-radius: 8px; "
            f"color: {p['text_secondary']}; background: transparent; border: none; font-weight: 600; }}"
            f"#NavButton:hover {{ background: {p['bg_elevated']}; color: {p['text_primary']}; }}"
            f"#NavButton:checked {{ background: {hex_to_rgba(p['accent'], 0.16)}; "
            f"color: {p['accent']}; border-left: 3px solid {p['accent']}; }}"
            f"#RailStatusCard {{ background: {p['bg_base']}; border: 1px solid {p['border']}; border-radius: 10px; }}"
        )
        self._topbar.setStyleSheet(
            f"#TopHeaderBar {{ background: {p['bg_surface']}; border-bottom: 1px solid {p['border']}; }}"
            f"#PageTitle {{ color: {p['text_primary']}; font-size: 16px; font-weight: 700; }}"
            f"#PageSubtitle {{ color: {p['text_muted']}; font-size: 11px; }}"
        )
        self._rail_bridge_lbl.setStyleSheet(f"color: {p['text_muted']}; font-size: 11px;")
        self._theme_toggle_btn.setText("Dark Mode" if clean == "light" else "Light Mode")

        self.accounts_view.apply_theme(clean)
        self.models_view.apply_theme(clean)
        self.chat_view.apply_theme(clean)
        self.onboarding_wizard.apply_theme(clean)
        self.settings_view.apply_theme(clean)
        worker_status = read_worker_status(
            self._settings.worker_lock_path,
            self._settings.worker_meta_path,
        )
        self._update_worker_indicators(worker_status)

    # ------------------------------------------------------------------
    # Data Loading & Polling
    # ------------------------------------------------------------------

    def reload_all(self) -> None:
        """Reload Chrome discovery, accounts report, models.conf, chat, bridge, and settings."""
        self.settings_view.load_from_settings(self._settings)
        self.reload_discovery()
        self.reload_models()
        self._sync_and_refresh_chat(force=True)
        self._update_bridge_and_worker()

    def reload_discovery(self) -> None:
        """Rescan local Chrome Local State and accounts_report.json safely."""
        self._chrome_profiles = discover_chrome_profiles(
            chrome_config_dir=self._settings.chrome_config_dir,
            profiles_dir=self._settings.profiles_dir,
            role_chrome_map=self._settings.role_chrome_map,
        )
        self._report = load_accounts_report(
            report_path=self._settings.accounts_report_path,
            profiles_dir=self._settings.profiles_dir,
            chrome_profiles=self._chrome_profiles,
        )
        self._records = list(self._report.get("records") or [])
        kpis = dict(self._report.get("kpis") or {})
        updated_iso = str(self._report.get("updated_at_iso") or "Not scanned")
        unlinked = list(self._report.get("unlinked_chrome") or [])

        self.accounts_view.set_data(self._records, kpis, updated_iso, unlinked)
        self.onboarding_wizard.set_chrome_profiles(self._chrome_profiles)
        self.onboarding_wizard.set_existing_roles([r.role for r in self._records])
        self._refresh_ai_model_catalog()

    def reload_models(self) -> None:
        """Reload models.conf assignments into ModelsView."""
        self._assignments = load_models_conf(self._settings.models_conf_path)
        self.models_view.set_data(self._records, self._assignments)

    def _refresh_ai_model_catalog(self) -> None:
        models: list[str] = list(CANONICAL_MODELS)
        seen = set(models)
        for rec in self._records:
            for base in rec.available_base_models():
                if base not in seen:
                    seen.add(base)
                    models.append(base)
        self.chat_view.set_available_models(
            models=models,
            selected_model=self._settings.default_ai_model,
            selected_effort=self._settings.default_ai_effort,
        )

    def _update_bridge_and_worker(self) -> None:
        status = read_worker_status(self._settings.worker_lock_path, self._settings.worker_meta_path)
        self._update_worker_indicators(status)
        bridge = get_bridge_status(
            profiles_dir=self._settings.profiles_dir,
            data_dir=self._settings.data_dir,
            lock_path=self._settings.worker_lock_path,
            meta_path=self._settings.worker_meta_path,
        )
        files = bridge.get("files") if isinstance(bridge.get("files"), dict) else {}
        db_info = files.get("team_bus_db") if isinstance(files.get("team_bus_db"), dict) else {}
        log_info = files.get("group_chat_log") if isinstance(files.get("group_chat_log"), dict) else {}
        db_flag = "WAL OK" if db_info.get("exists") else "Init"
        legacy_flag = "Legacy OK" if log_info.get("exists") else "No Log"
        self._rail_bridge_lbl.setText(f"Bus: {db_flag} · {legacy_flag}")

    def _update_worker_indicators(self, status: WorkerStatus) -> None:
        p = get_palette(self._settings.theme)
        if status.busy:
            detail = status.role or "worker"
            if status.model:
                detail = f"{detail} ({status.model})"
            short = f"Busy: {detail}"
            fg, bg = p["warning"], hex_to_rgba(p["warning"], 0.16)
        else:
            short = "Worker: Idle"
            fg, bg = p["success"], hex_to_rgba(p["success"], 0.14)

        self._rail_worker_lbl.setText(f"● {short}")
        self._rail_worker_lbl.setStyleSheet(f"color: {fg}; font-size: 11px; font-weight: 700;")
        self._topbar_worker_pill.setText(short)
        self._topbar_worker_pill.setStyleSheet(
            f"color: {fg}; background: {bg}; border: 1px solid {hex_to_rgba(fg, 0.35)}; "
            f"border-radius: 11px; padding: 4px 12px; font-size: 11px; font-weight: 700;"
        )
        self.chat_view.set_worker_status(status)
        self._last_worker_busy = status.busy

    def _sync_and_refresh_chat(self, force: bool = False) -> None:
        imported = self._chat_bus.sync_legacy_log(max_lines=300)
        channels = self._chat_bus.list_channels()
        counts = {str(ch["id"]): int(ch.get("count", 0)) for ch in channels if "id" in ch}
        if force or imported > 0 or counts != self._last_channel_counts:
            self._last_channel_counts = counts
            self.chat_view.set_channel_counts(counts)
            current = self.chat_view.current_channel()
            if force or imported > 0 or current != "ai_commander":
                msgs = self._chat_bus.query(channel=current, limit=200)
                self.chat_view.set_messages(msgs)

    def _on_poll_tick(self) -> None:
        self._update_bridge_and_worker()
        self._sync_and_refresh_chat(force=False)

    # ------------------------------------------------------------------
    # Accounts Refresh Handlers
    # ------------------------------------------------------------------

    def _on_refresh_role(self, role: str) -> None:
        clean = role.strip()
        if not clean or (self._refresh_worker and self._refresh_worker.isRunning()):
            return
        self.accounts_view.set_busy(True, f"Refreshing {clean}...")
        self._refresh_worker = _AccountsRefreshWorker(self._settings, role=clean, parent=self)
        self._refresh_worker.completed.connect(self._on_refresh_completed)
        self._refresh_worker.start()

    def _on_refresh_all(self) -> None:
        if self._refresh_worker and self._refresh_worker.isRunning():
            return
        self.accounts_view.set_busy(True, "Refreshing all accounts...")
        self._refresh_worker = _AccountsRefreshWorker(self._settings, role="", parent=self)
        self._refresh_worker.completed.connect(self._on_refresh_completed)
        self._refresh_worker.start()

    def _on_cancel_refresh(self) -> None:
        if self._refresh_worker and self._refresh_worker.isRunning():
            self._refresh_worker.cancel_event.set()
            self.accounts_view.set_busy(True, "Cancelling refresh...")

    def _on_refresh_completed(self, result: dict[str, Any], role: str) -> None:
        if result.get("cancelled"):
            self.accounts_view.set_busy(False, "Refresh cancelled.")
            return
        if not result.get("ok"):
            err = redact_secrets(str(result.get("error") or "Refresh failed."))
            account_data = result.get("account")
            if isinstance(account_data, dict) and role:
                self._report = merge_single_account(self._report, account_data)
                self._records = list(self._report.get("records") or [])
                self.accounts_view.set_data(
                    self._records,
                    dict(self._report.get("kpis") or {}),
                    str(self._report.get("updated_at_iso") or ""),
                    list(self._report.get("unlinked_chrome") or []),
                )
            self.accounts_view.set_busy(False, f"Error: {err[:160]}")
            return

        if role and isinstance(result.get("account"), dict):
            self._report = merge_single_account(self._report, result["account"])
            self._records = list(self._report.get("records") or [])
            self.accounts_view.set_data(
                self._records,
                dict(self._report.get("kpis") or {}),
                str(self._report.get("updated_at_iso") or ""),
                list(self._report.get("unlinked_chrome") or []),
            )
            self.models_view.set_data(self._records, self._assignments)
            self._refresh_ai_model_catalog()
            self.accounts_view.set_busy(False, f"Refreshed {role}.")
        else:
            self.reload_discovery()
            self.models_view.set_data(self._records, self._assignments)
            self.accounts_view.set_busy(False, "All accounts refreshed.")

    # ------------------------------------------------------------------
    # Models & Thinking Handlers
    # ------------------------------------------------------------------

    def _on_save_single_model(self, role: str, model: str, effort: str) -> None:
        try:
            save_models_conf(
                {role: (model, effort)},
                path=self._settings.models_conf_path,
                lock_path=self._settings.models_lock_path,
            )
        except (OSError, ValueError) as exc:
            self.models_view.set_status(redact_secrets(str(exc)), is_error=True)
            return
        self.reload_models()
        self.models_view.set_status(f"Saved {role} → {model} ({effort}).", is_error=False)

    def _on_save_all_models(self, updates: list[Any]) -> None:
        if not updates:
            self.models_view.set_status("No pending changes to save.", is_error=False)
            return
        try:
            save_models_conf(
                updates,
                path=self._settings.models_conf_path,
                lock_path=self._settings.models_lock_path,
            )
        except (OSError, ValueError) as exc:
            self.models_view.set_status(redact_secrets(str(exc)), is_error=True)
            return
        self.reload_models()
        self.models_view.set_status(f"Saved {len(updates)} model assignments atomically.", is_error=False)

    # ------------------------------------------------------------------
    # ChatGPT-Style AI & Team Chat Handlers
    # ------------------------------------------------------------------

    def _on_channel_changed(self, channel_id: str) -> None:
        msgs = self._chat_bus.query(channel=channel_id, limit=200)
        self.chat_view.set_messages(msgs)

    def _on_send_ai(self, prompt: str, model: str, effort: str, continue_session: bool) -> None:
        clean_prompt = prompt.strip()
        if not clean_prompt or (self._ai_worker and self._ai_worker.isRunning()):
            return
        user_msg = self._chat_bus.post(
            sender="admin",
            recipient="ai_commander",
            content=clean_prompt,
            channel="ai_commander",
            msg_type="chat",
            metadata={"model": model, "effort": effort, "continue_session": continue_session},
            source="ai_commander",
            mirror_to_legacy=False,
        )
        self.chat_view.append_message(user_msg)
        self.chat_view.set_thinking(True, f"AI Commander ({model} · {effort}) thinking...")
        self._ai_worker = _AiPromptWorker(
            settings=self._settings,
            prompt=clean_prompt,
            model=model,
            effort=effort,
            continue_session=continue_session,
            parent=self,
        )
        self._ai_worker.chunk_ready.connect(self.chat_view.append_ai_stream_chunk)
        self._ai_worker.completed.connect(self._on_ai_completed)
        self._ai_worker.start()

    def _on_cancel_ai(self) -> None:
        if self._ai_worker and self._ai_worker.isRunning():
            self._ai_worker.cancel_event.set()
            self.chat_view.set_thinking(True, "Stopping AI Commander...")

    def _on_ai_completed(self, result: dict[str, Any], elapsed: float) -> None:
        self.chat_view.set_thinking(False)
        output = redact_secrets(str(result.get("output") or "").strip())
        err = redact_secrets(str(result.get("error") or "").strip())
        if result.get("cancelled"):
            final_text = output or "_Generation cancelled by user._"
        elif result.get("ok"):
            final_text = output or "_(No response text returned.)_"
        else:
            final_text = output or f"**AI Commander error:** {err or 'Command failed.'}"

        meta = {
            "duration_s": round(elapsed, 2),
            "returncode": result.get("returncode"),
            "cancelled": bool(result.get("cancelled")),
            "timed_out": bool(result.get("timed_out")),
        }
        if err and err != final_text:
            meta["stderr"] = err

        self.chat_view.finalize_ai_response(final_text, metadata=meta)
        self._chat_bus.post(
            sender="ai_commander",
            recipient="admin",
            content=final_text,
            channel="ai_commander",
            msg_type="status" if not result.get("ok") else "chat",
            metadata=meta,
            source="ai_commander",
            mirror_to_legacy=False,
        )
        self._sync_and_refresh_chat(force=False)

    def _on_send_team(
        self,
        sender: str,
        recipient: str,
        channel: str,
        msg_type: str,
        content: str,
        parent_id: object,
    ) -> None:
        clean_parent = parent_id if isinstance(parent_id, int) else None
        try:
            self._chat_bus.post(
                sender=sender,
                recipient=recipient,
                content=content,
                channel=channel,
                msg_type=msg_type,
                parent_id=clean_parent,
                source="bus",
                mirror_to_legacy=True,
            )
        except ValueError as exc:
            self.statusBar().showMessage(redact_secrets(str(exc)), 5000)
            return
        self._sync_and_refresh_chat(force=True)

    def _on_file_link_clicked(self, url: str) -> None:
        if not url.startswith("file://"):
            return
        parsed = QUrl(url)
        local_path = parsed.toLocalFile()
        if local_path and Path(local_path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(local_path))

    # ------------------------------------------------------------------
    # Onboarding & Verification Handlers
    # ------------------------------------------------------------------

    def _on_verify_account(self, role: str, url_or_profile: str) -> None:
        self._select_page(3, "onboarding")
        rec = next((r for r in self._records if r.role == role), None)
        email = rec.email if rec else ""
        chrome_dir = (rec.chrome_profile_dir if rec else "") or self._settings.role_chrome_map.get(role, "Default")
        if url_or_profile.startswith(("http://", "https://")):
            self.onboarding_wizard.show_verification_banner(role, email, url_or_profile, chrome_dir)
            self._on_open_verification(url_or_profile, chrome_dir)
        else:
            target_dir = url_or_profile or chrome_dir
            self._start_login(role, target_dir)

    def _on_link_chrome_from_dashboard(self, _chrome_profile_dir: str) -> None:
        self._select_page(3, "onboarding")
        self.reload_discovery()

    def _on_link_account(self, role: str, _squad: str, chrome_profile_dir: str) -> None:
        clean_role = role.strip()
        if not clean_role:
            return
        try:
            profile_path = link_role_profile(clean_role, self._settings.profiles_dir)
        except (OSError, ValueError) as exc:
            self.onboarding_wizard.append_log(f"Error linking profile: {redact_secrets(str(exc))}")
            return
        self._settings.role_chrome_map[clean_role] = chrome_profile_dir or "Default"
        try:
            save_settings(self._settings, self._settings_path)
        except OSError:
            pass
        self.onboarding_wizard.append_log(
            f"Linked role '{clean_role}' -> {profile_path} (Chrome: {chrome_profile_dir})"
        )
        self._start_login(clean_role, chrome_profile_dir or "Default")

    def _start_login(self, role: str, chrome_profile_dir: str) -> None:
        if self._login_worker and self._login_worker.isRunning():
            return
        self.onboarding_wizard.clear_verification_banner()
        self.onboarding_wizard.set_busy(True, f"Running agy login for {role} via Chrome '{chrome_profile_dir}'...")
        self._login_worker = _LoginWorker(self._settings, role, chrome_profile_dir, parent=self)
        self._login_worker.log_line.connect(self.onboarding_wizard.append_log)
        self._login_worker.completed.connect(self._on_login_completed)
        self._login_worker.start()

    def _on_login_completed(self, result: dict[str, Any], role: str, chrome_profile_dir: str) -> None:
        if result.get("needs_verification") and result.get("verification_url"):
            verify_url = str(result["verification_url"])
            rec = next((r for r in self._records if r.role == role), None)
            email = rec.email if rec else ""
            self.onboarding_wizard.show_verification_banner(role, email, verify_url, chrome_profile_dir)
            self.onboarding_wizard.set_busy(False, f"Google verification required for {role}.")
            return
        if result.get("cancelled"):
            self.onboarding_wizard.set_busy(False, "Sign-in cancelled.")
            return
        if result.get("ok"):
            self.onboarding_wizard.set_busy(False, f"Sign-in completed for {role}.")
            self.reload_discovery()
        else:
            err = redact_secrets(str(result.get("error") or "Sign-in failed."))
            self.onboarding_wizard.append_log(f"Sign-in error: {err}")
            self.onboarding_wizard.set_busy(False, f"Sign-in failed for {role}.")

    def _on_open_verification(self, verify_url: str, chrome_profile_dir: str) -> None:
        res = open_url_in_chrome(
            url=verify_url,
            profile_dir=chrome_profile_dir or "Default",
            chrome_bin=self._settings.chrome_bin,
            chrome_config_dir=self._settings.chrome_config_dir,
        )
        if not res.get("ok"):
            self.onboarding_wizard.append_log(
                f"Unable to open Chrome verification URL: {redact_secrets(str(res.get('error') or 'unknown'))}"
            )
        else:
            self.onboarding_wizard.append_log(f"Opened verification link in Chrome profile '{chrome_profile_dir}'.")

    def _on_retry_signin(self, role: str, chrome_profile_dir: str) -> None:
        self._start_login(role, chrome_profile_dir or "Default")

    def _on_cancel_login(self) -> None:
        if self._login_worker and self._login_worker.isRunning():
            self._login_worker.cancel_event.set()
            self.onboarding_wizard.set_busy(True, "Cancelling sign-in...")

    def _on_unlink_account(self, role: str, delete_files: bool) -> None:
        try:
            res = unlink_role_profile(role, self._settings.profiles_dir, delete_files=delete_files)
            remove_role_from_models_conf(role, self._settings.models_conf_path, self._settings.models_lock_path)
            self._settings.role_chrome_map.pop(role, None)
            save_settings(self._settings, self._settings_path)
        except (OSError, ValueError) as exc:
            self.onboarding_wizard.append_log(f"Unlink failed: {redact_secrets(str(exc))}")
            return
        self.onboarding_wizard.append_log(f"Unlinked '{role}': {res.get('action', 'done')}")
        self.reload_all()

    # ------------------------------------------------------------------
    # Settings Handlers
    # ------------------------------------------------------------------

    def _on_settings_saved(self, data: dict[str, Any]) -> None:
        merged_dict = dict(data)
        merged_dict["role_chrome_map"] = dict(self._settings.role_chrome_map)
        new_settings = settings_from_dict(merged_dict)
        try:
            saved_path = save_settings(new_settings, self._settings_path)
        except OSError as exc:
            self.settings_view.set_status(redact_secrets(str(exc)), is_error=True)
            return

        old_db = self._settings.chat_db_path
        old_log = self._settings.group_chat_log_path
        self._settings = new_settings
        self._poll_timer.setInterval(max(500, int(self._settings.poll_interval_ms)))
        if old_db != new_settings.chat_db_path or old_log != new_settings.group_chat_log_path:
            self._chat_bus.close()
            self._chat_bus = self._create_chat_bus(new_settings)

        self.apply_theme_mode(self._settings.theme)
        self.reload_all()
        self.settings_view.set_status(f"Saved settings to {saved_path}", is_error=False)

    def _on_auto_detect_binaries(self) -> None:
        self._settings.agy_bin = detect_agy_bin()
        self._settings.chrome_bin = detect_chrome_bin()
        self._settings.group_bin = detect_group_bin()
        self.settings_view.load_from_settings(self._settings)
        self.settings_view.set_status("Auto-detected local CLI and browser binaries.", is_error=False)

    # ------------------------------------------------------------------
    # Shutdown
    # ------------------------------------------------------------------

    def closeEvent(self, event: Any) -> None:
        self._poll_timer.stop()
        for worker in (self._refresh_worker, self._ai_worker, self._login_worker):
            if worker is not None and worker.isRunning():
                worker.cancel_event.set()
                worker.wait(1500)
        self._chat_bus.close()
        super().closeEvent(event)


def main(argv: list[str] | None = None) -> int:
    """Launch tonytak Control Center desktop application."""
    parser = argparse.ArgumentParser(description=f"{__app_name__} v{__version__}")
    parser.add_argument("--settings", type=Path, default=None, help="Path to custom settings.json")
    args = parser.parse_args(argv)

    app = QApplication.instance()
    owns_app = app is None
    if app is None:
        app = QApplication(sys.argv[:1])
    if isinstance(app, QApplication):
        app.setApplicationName(__app_name__)
        app.setApplicationVersion(__version__)
        if _ICON_PATH.is_file():
            app.setWindowIcon(QIcon(str(_ICON_PATH)))

    window = MainWindow(settings_path=args.settings)
    window.show()
    if owns_app and isinstance(app, QApplication):
        return app.exec_()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
