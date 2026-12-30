import hashlib
import os
import re
import subprocess
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QFrame, QTabWidget, QWidget, QTableWidget, QTableWidgetItem,
    QTextEdit, QCheckBox, QMessageBox,
)

from myra_ui import T, F, load_fonts, pill, lift
from .cloud_supabase import SupabaseCloud, SupabaseError


class CloudTask(QThread):
    finished = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, function, *args, **kwargs):
        super().__init__()
        self.function = function
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            self.finished.emit(self.function(*self.args, **self.kwargs))
        except Exception as exc:
            self.failed.emit(str(exc))


class AccountDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        load_fonts()
        self.cloud = SupabaseCloud()
        self.setWindowTitle("MYRA — Account")
        self.setModal(True)
        self.setFixedSize(520, 620)
        self.setStyleSheet("QDialog{background:#07060A;}QLabel{background:transparent;color:#EDEBF0;}"
                           "QLineEdit{background:rgba(255,255,255,0.05);color:#fff;border:1px solid rgba(255,255,255,0.16);"
                           "border-radius:10px;padding:0 12px;font-size:14px;}QLineEdit:focus{border:1px solid #FF2E43;}"
                           "QTextEdit{background:rgba(255,255,255,0.05);color:#fff;border:1px solid rgba(255,255,255,0.16);}")

        root = QVBoxLayout(self)
        root.setContentsMargins(30, 24, 30, 24)
        root.setSpacing(14)
        title = QLabel("MYRA Account")
        title.setStyleSheet(f"color:#fff;{F(800,26)}")
        subtitle = QLabel("Sign in or create your MYRA account.")
        subtitle.setStyleSheet(f"color:{T['muted']};{F(400,13)}")
        root.addWidget(title)
        root.addWidget(subtitle)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("QTabWidget::pane{border:none;}QTabBar::tab{background:#131016;color:#9C99A4;padding:10px 18px;"
                                "border-radius:8px;margin-right:6px;}QTabBar::tab:selected{background:#FF2E43;color:#fff;}")
        self.login_tab = self._build_login()
        self.signup_tab = self._build_signup()
        self.tabs.addTab(self.login_tab, "Login")
        self.tabs.addTab(self.signup_tab, "Create Account")
        root.addWidget(self.tabs, 1)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

    def _field(self, placeholder, password=False):
        field = QLineEdit()
        field.setFixedHeight(46)
        field.setPlaceholderText(placeholder)
        if password:
            field.setEchoMode(QLineEdit.Password)
        return field

    def _build_login(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 18, 0, 0)
        layout.setSpacing(10)
        self.login_email = self._field("Email address")
        self.login_password = self._field("Password", True)
        layout.addWidget(self.login_email)
        layout.addWidget(self.login_password)
        row = QHBoxLayout()
        show = pill("Show", None, "ghost", 42)
        show.clicked.connect(lambda: self._toggle_password(self.login_password, show))
        forgot = pill("Forgot Password", None, "ghost", 42)
        forgot.clicked.connect(self._forgot)
        login = pill("Login", None, "primary", 42)
        login.clicked.connect(self._login)
        row.addWidget(show)
        row.addWidget(forgot, 1)
        row.addWidget(login)
        layout.addLayout(row)
        layout.addStretch()
        return page

    def _build_signup(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 18, 0, 0)
        layout.setSpacing(8)
        self.signup_name = self._field("Full name")
        self.signup_phone = self._field("Phone number")
        self.signup_email = self._field("Email address")
        self.signup_password = self._field("Password", True)
        self.signup_confirm = self._field("Confirm password", True)
        for field in (self.signup_name, self.signup_phone, self.signup_email, self.signup_password, self.signup_confirm):
            layout.addWidget(field)
        row = QHBoxLayout()
        show = pill("Show", None, "ghost", 42)
        show.clicked.connect(lambda: self._toggle_password(self.signup_password, show))
        create = pill("Create Account", None, "primary", 42)
        create.clicked.connect(self._signup)
        row.addWidget(show)
        row.addStretch()
        row.addWidget(create)
        layout.addLayout(row)
        layout.addStretch()
        return page

    def _toggle_password(self, field, button):
        field.setEchoMode(QLineEdit.Normal if field.echoMode() == QLineEdit.Password else QLineEdit.Password)
        button.setText("Hide" if field.echoMode() == QLineEdit.Normal else "Show")

    def _set_busy(self, busy, message=""):
        self.status.setText(message)
        self.tabs.setEnabled(not busy)

    def _login(self):
        email = self.login_email.text().strip()
        password = self.login_password.text()
        if not email or not password:
            self.status.setText("Enter your email and password.")
            return
        self._set_busy(True, "Signing in…")
        self.task = CloudTask(self.cloud.sign_in, email, password)
        self.task.finished.connect(self._accepted)
        self.task.failed.connect(lambda msg: self._set_busy(False, msg))
        self.task.start()

    def _signup(self):
        name = self.signup_name.text().strip()
        phone = self.signup_phone.text().strip()
        email = self.signup_email.text().strip()
        password = self.signup_password.text()
        confirm = self.signup_confirm.text()
        if len(name) < 2:
            self.status.setText("Enter your full name.")
            return
        if len(phone) < 6:
            self.status.setText("Enter a valid phone number.")
            return
        if "@" not in email or "." not in email:
            self.status.setText("Enter a valid email address.")
            return
        if len(password) < 8:
            self.status.setText("Password must contain at least 8 characters.")
            return
        if password != confirm:
            self.status.setText("Passwords do not match.")
            return
        self._set_busy(True, "Creating account…")
        self.task = CloudTask(self.cloud.sign_up, name, phone, email, password)
        self.task.finished.connect(self._signup_done)
        self.task.failed.connect(lambda msg: self._set_busy(False, msg))
        self.task.start()

    def _signup_done(self, result):
        if isinstance(result, dict) and result.get("access_token"):
            self._accepted(result)
            return

        email = self.signup_email.text().strip()
        password = self.signup_password.text()
        self._set_busy(True, "Account created. Signing in…")
        self.login_task = CloudTask(self.cloud.sign_in, email, password)
        self.login_task.finished.connect(self._accepted)
        self.login_task.failed.connect(
            lambda msg: self._set_busy(False, "Account created. Email confirmation is enabled in Supabase; disable it under Authentication > Providers > Email.")
        )
        self.login_task.start()

    def _accepted(self, result):
        self._set_busy(False, "Signed in.")
        self.accept()

    def _forgot(self):
        email = self.login_email.text().strip()
        if "@" not in email:
            self.status.setText("Enter your email first.")
            return
        self._set_busy(True, "Sending reset email…")
        self.task = CloudTask(self.cloud.recover_password, email)
        self.task.finished.connect(lambda _=None: self._set_busy(False, "Password reset email sent."))
        self.task.failed.connect(lambda msg: self._set_busy(False, msg))
        self.task.start()


class AdminLoginDialog(QDialog):
    def __init__(self, parent=None, default_email=""):
        super().__init__(parent)
        load_fonts()
        self.cloud = SupabaseCloud()
        self.setWindowTitle("MYRA — Admin Login")
        self.setModal(True)
        self.setFixedSize(440, 380)
        self.setStyleSheet("QDialog{background:#07060A;}QLabel{background:transparent;color:#EDEBF0;}"
                           "QLineEdit{background:rgba(255,255,255,0.05);color:#fff;border:1px solid rgba(255,255,255,0.16);"
                           "border-radius:10px;padding:0 12px;font-size:14px;}QLineEdit:focus{border:1px solid #FF2E43;}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 28, 30, 24)
        layout.setSpacing(12)
        title = QLabel("MYRA Admin")
        title.setStyleSheet(f"color:#fff;{F(800,26)}")
        layout.addWidget(title)
        self.email = QLineEdit()
        self.email.setFixedHeight(46)
        self.email.setPlaceholderText("Registered admin email")
        self.email.setText(default_email)
        self.password = QLineEdit()
        self.password.setFixedHeight(46)
        self.password.setPlaceholderText("Admin password")
        self.password.setEchoMode(QLineEdit.Password)
        layout.addWidget(self.email)
        layout.addWidget(self.password)
        row = QHBoxLayout()
        show = pill("Show", None, "ghost", 42)
        show.clicked.connect(lambda: self.password.setEchoMode(QLineEdit.Normal if self.password.echoMode() == QLineEdit.Password else QLineEdit.Password))
        login = pill("Admin Login", None, "primary", 42)
        login.clicked.connect(self._login)
        row.addWidget(show)
        row.addStretch()
        row.addWidget(login)
        layout.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

    def _login(self):
        email = self.email.text().strip()
        password = self.password.text()
        if not email or not password:
            self.status.setText("Enter the admin email and password.")
            return
        self.status.setText("Verifying admin role…")
        self.setEnabled(False)
        try:
            self.cloud.sign_in(email, password)
            if not self.cloud.is_admin():
                self.cloud.sign_out()
                raise SupabaseError("This account does not have admin access.")
            self.accept()
        except Exception as exc:
            self.status.setText(str(exc))
            self.setEnabled(True)


class MaintenanceDialog(QDialog):
    def __init__(self, message, parent=None):
        super().__init__(parent)
        self.setModal(True)
        self.setWindowTitle("MYRA — Maintenance")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setWindowModality(Qt.ApplicationModal)
        self.setFixedSize(620, 300)
        self.setStyleSheet("QDialog{background:#07060A;}QLabel{background:transparent;color:#EDEBF0;}"
                           "#maintenance{border:1px solid rgba(255,46,67,0.55);border-radius:12px;background:#0E0C11;}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(50, 40, 50, 40)
        card = QFrame()
        card.setObjectName("maintenance")
        card_layout = QVBoxLayout(card)
        title = QLabel("MYRA IS UNDER MAINTENANCE")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(f"color:#FF2E43;{F(800,24)}")
        body = QLabel(message)
        body.setAlignment(Qt.AlignCenter)
        body.setWordWrap(True)
        body.setStyleSheet(f"color:#EDEBF0;{F(400,14)}")
        card_layout.addWidget(title)
        card_layout.addSpacing(12)
        card_layout.addWidget(body)
        layout.addWidget(card)

        self.body_label = body
        self.cloud = SupabaseCloud()
        self.poll = QTimer(self)
        self.poll.setInterval(3000)
        self.poll.timeout.connect(self._check_status)
        self.poll.start()

    def reject(self):
        try:
            settings = self.cloud.system_settings()
            if settings.get("maintenance_enabled") or not settings.get("system_enabled", True):
                return
        except Exception:
            pass
        super().reject()

    def closeEvent(self, event):
        try:
            settings = self.cloud.system_settings()
            if settings.get("maintenance_enabled") or not settings.get("system_enabled", True):
                event.ignore()
                return
        except Exception:
            event.ignore()
            return
        super().closeEvent(event)

    def _check_status(self):
        try:
            settings = self.cloud.system_settings()
            enabled = bool(settings.get("maintenance_enabled") or not settings.get("system_enabled", True))
            if not enabled:
                self.poll.stop()
                self.accept()
            else:
                message = settings.get("maintenance_message") or "MYRA IS UNDER MAINTENANCE"
                if message != self.body_label.text():
                    self.body_label.setText(message)
        except Exception:
            pass


class UpdateDialog(QDialog):
    def __init__(self, update, current_version, parent=None):
        super().__init__(parent)
        load_fonts()
        self.update = update
        self.setModal(True)
        self.setFixedSize(620, 470)
        self.setWindowTitle("MYRA — Update Available")
        self.setStyleSheet("QDialog{background:#07060A;}QLabel{background:transparent;color:#EDEBF0;}"
                           "QTextEdit{background:#0E0C11;color:#EDEBF0;border:1px solid rgba(255,255,255,0.12);border-radius:8px;}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)
        title = QLabel(update.get("title") or "MYRA Update")
        title.setStyleSheet(f"color:#fff;{F(800,24)}")
        layout.addWidget(title)
        layout.addWidget(QLabel("Current version: " + current_version + "  |  New version: " + str(update.get("version") or "")))
        desc = QLabel(update.get("description") or "")
        desc.setWordWrap(True)
        layout.addWidget(desc)
        layout.addWidget(QLabel("Changelog"))
        changelog = QTextEdit()
        changelog.setReadOnly(True)
        changelog.setPlainText(update.get("changelog") or "No changelog provided.")
        layout.addWidget(changelog, 1)
        row = QHBoxLayout()
        cancel = pill("Later", None, "ghost", 44)
        cancel.clicked.connect(self.reject)
        confirm = pill("Download Update", None, "primary", 44)
        confirm.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addStretch()
        row.addWidget(confirm)
        layout.addLayout(row)


class AdminDashboardDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        load_fonts()
        self.cloud = SupabaseCloud()
        self.setWindowTitle("MYRA — Admin Dashboard")
        self.resize(1100, 720)
        self.setStyleSheet("QDialog{background:#07060A;}QLabel{background:transparent;color:#EDEBF0;}"
                           "QTabWidget::pane{border:none;}QTabBar::tab{background:#131016;color:#9C99A4;padding:10px 14px;"
                           "border-radius:8px;margin-right:5px;}QTabBar::tab:selected{background:#FF2E43;color:#fff;}"
                           "QTableWidget{background:#0E0C11;color:#EDEBF0;gridline-color:rgba(255,255,255,0.08);border:none;}"
                           "QHeaderView::section{background:#131016;color:#fff;border:none;padding:8px;}"
                           "QLineEdit,QTextEdit{background:#0E0C11;color:#fff;border:1px solid rgba(255,255,255,0.12);border-radius:8px;padding:8px;}"
                           "QCheckBox{color:#EDEBF0;}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        title = QLabel("MYRA Admin Dashboard")
        title.setStyleSheet(f"color:#fff;{F(800,24)}")
        layout.addWidget(title)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self._build_overview()
        self._build_users()
        self._build_updates()
        self._build_activity()
        self._build_system()

    def _table(self, columns):
        table = QTableWidget()
        table.setColumnCount(len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.horizontalHeader().setStretchLastSection(True)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.verticalHeader().setVisible(False)
        return table

    def _fill_table(self, table, rows, fields):
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, field in enumerate(fields):
                value = row.get(field, "")
                if value is None:
                    value = ""
                table.setItem(r, c, QTableWidgetItem(str(value)))

    def _build_overview(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.overview = QLabel("Loading overview…")
        self.overview.setWordWrap(True)
        self.overview.setStyleSheet(f"background:#0E0C11;border:1px solid rgba(255,255,255,0.08);border-radius:10px;padding:18px;{F(500,16)}")
        layout.addWidget(self.overview)
        refresh = pill("Refresh", None, "ghost", 42)
        refresh.clicked.connect(self.refresh_all)
        layout.addWidget(refresh, 0, Qt.AlignLeft)
        layout.addStretch()
        self.tabs.addTab(page, "Overview")

    def _build_users(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.users_table = self._table(["Name", "Email", "Phone", "Registered", "Last Activity"])
        self.users_table.cellDoubleClicked.connect(self._open_user_details)
        layout.addWidget(self.users_table)
        self.tabs.addTab(page, "Users")

    def _open_user_details(self, row, _column):
        if row < 0 or row >= self.users_table.rowCount():
            return
        name = self.users_table.item(row, 0).text()
        email = self.users_table.item(row, 1).text()
        phone = self.users_table.item(row, 2).text()
        registered = self.users_table.item(row, 3).text()
        activity = self.users_table.item(row, 4).text()
        detail = QDialog(self)
        detail.setWindowTitle("MYRA — User Details")
        detail.resize(520, 420)
        detail.setStyleSheet("QDialog{background:#07060A;}QLabel{background:transparent;color:#EDEBF0;}"
                             "QTextEdit{background:#0E0C11;color:#fff;border:1px solid rgba(255,255,255,0.12);border-radius:8px;padding:10px;}")
        layout = QVBoxLayout(detail)
        layout.setContentsMargins(24, 20, 24, 20)
        title = QLabel(name or "Registered User")
        title.setStyleSheet(f"color:#fff;{F(800,22)}")
        layout.addWidget(title)
        fields = QTextEdit()
        fields.setReadOnly(True)
        fields.setPlainText(
            f"Name: {name}\nEmail: {email}\nPhone: {phone}\nRegistered: {registered}\nLast Activity: {activity}"
        )
        layout.addWidget(fields, 1)
        close = pill("Close", None, "primary", 42)
        close.clicked.connect(detail.accept)
        layout.addWidget(close, 0, Qt.AlignRight)
        detail.exec_()

    def _build_updates(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFrame()
        form.setStyleSheet("background:#0E0C11;border:1px solid rgba(255,255,255,0.08);border-radius:8px;")
        form_layout = QVBoxLayout(form)
        self.update_title = QLineEdit()
        self.update_title.setPlaceholderText("Update title")
        self.update_version = QLineEdit()
        self.update_version.setPlaceholderText("Version (for example 8.1.0)")
        self.update_description = QTextEdit()
        self.update_description.setPlaceholderText("Update description")
        self.update_description.setMaximumHeight(90)
        self.update_changelog = QTextEdit()
        self.update_changelog.setPlaceholderText("Changelog")
        self.update_changelog.setMaximumHeight(120)
        self.update_download = QLineEdit()
        self.update_download.setPlaceholderText("Signed installer/download URL")
        self.update_sha256 = QLineEdit()
        self.update_sha256.setPlaceholderText("SHA-256 checksum")
        for widget in (self.update_title, self.update_version, self.update_description,
                       self.update_changelog, self.update_download, self.update_sha256):
            form_layout.addWidget(widget)
        row = QHBoxLayout()
        self.update_enabled = QCheckBox("Enabled")
        self.update_enabled.setChecked(True)
        draft = pill("Save Draft", None, "ghost", 42)
        draft.clicked.connect(lambda: self._save_update(True))
        publish = pill("Publish Update", None, "primary", 42)
        publish.clicked.connect(lambda: self._save_update(False))
        row.addWidget(self.update_enabled)
        row.addStretch()
        row.addWidget(draft)
        row.addWidget(publish)
        form_layout.addLayout(row)
        layout.addWidget(form)
        self.updates_table = self._table(["Title", "Version", "Published", "Enabled", "Draft"])
        layout.addWidget(self.updates_table)
        self.tabs.addTab(page, "Updates")

    def _build_activity(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.activity_table = self._table(["Date", "Action", "Registered Name", "Email", "Version"])
        layout.addWidget(self.activity_table)
        self.tabs.addTab(page, "Activity")

    def _build_system(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.maintenance_toggle = QCheckBox("MYRA maintenance mode")
        self.system_toggle = QCheckBox("MYRA system enabled")
        self.maintenance_toggle.setChecked(False)
        self.system_toggle.setChecked(True)
        self.maintenance_message = QTextEdit()
        self.maintenance_message.setPlainText("MYRA IS UNDER MAINTENANCE\n\nSystem temporarily unavailable. Our team is working on improvements. Please try again later.")
        layout.addWidget(self.maintenance_toggle)
        layout.addWidget(self.system_toggle)
        layout.addWidget(QLabel("Maintenance message"))
        layout.addWidget(self.maintenance_message, 1)
        save = pill("Save System Status", None, "primary", 44)
        save.clicked.connect(self._save_system)
        layout.addWidget(save, 0, Qt.AlignRight)
        self.tabs.addTab(page, "System Control")

    def refresh_all(self):
        try:
            profiles = self.cloud.rest("GET", "profiles", params={"select": "id,full_name,email,phone,created_at,last_activity","order": "created_at.desc"})
            requests = self.cloud.rest("GET", "update_requests", params={"select": "registered_name,email,current_version,requested_at","order": "requested_at.desc"})
            updates = self.cloud.rest("GET", "myra_updates", params={"select": "title,version,published_at,enabled,is_draft","order": "created_at.desc","limit": "100"})
            logs = self.cloud.rest("GET", "admin_activity_logs", params={"select": "created_at,action,details","order": "created_at.desc","limit": "200"})
            settings = self.cloud.system_settings()

            total_users = len(profiles) if isinstance(profiles, list) else 0
            latest_update = updates[0] if isinstance(updates, list) and updates else None
            self.overview.setText(
                f"Total registered users: {total_users}\n"
                f"Update requests: {len(requests) if isinstance(requests, list) else 0}\n"
                f"Latest published update: {latest_update.get('version') if latest_update else 'None'}\n"
                f"System status: {'Maintenance' if settings.get('maintenance_enabled') else 'Online'}"
            )

            self._fill_table(self.users_table,
                             profiles if isinstance(profiles, list) else [],
                             ["full_name", "email", "phone", "created_at", "last_activity"])
            self._fill_table(self.updates_table,
                             updates if isinstance(updates, list) else [],
                             ["title", "version", "published_at", "enabled", "is_draft"])

            activity_rows = []
            for log in logs if isinstance(logs, list) else []:
                details = log.get("details") or {}
                activity_rows.append({
                    "created_at": log.get("created_at", ""),
                    "action": log.get("action", ""),
                    "registered_name": details.get("registered_name", ""),
                    "email": details.get("email", ""),
                    "version": details.get("current_version", ""),
                })
            self._fill_table(self.activity_table, activity_rows,
                             ["created_at", "action", "registered_name", "email", "version"])
            self.maintenance_toggle.setChecked(bool(settings.get("maintenance_enabled")))
            self.system_toggle.setChecked(bool(settings.get("system_enabled", True)))
            self.maintenance_message.setPlainText(settings.get("maintenance_message") or "")
        except Exception as exc:
            QMessageBox.critical(self, "MYRA Admin", str(exc))

    def _save_update(self, draft):
        title = self.update_title.text().strip()
        version = self.update_version.text().strip()
        if not title or not version:
            QMessageBox.warning(self, "MYRA Admin", "Title and version are required.")
            return
        user = self.cloud.user() or {}
        row = {
            "title": title,
            "description": self.update_description.toPlainText().strip(),
            "changelog": self.update_changelog.toPlainText().strip(),
            "version": version,
            "download_url": self.update_download.text().strip() or None,
            "sha256": self.update_sha256.text().strip().lower() or None,
            "is_draft": draft,
            "enabled": bool(self.update_enabled.isChecked()),
            "published_at": None if draft else datetime.now(timezone.utc).isoformat(),
            "created_by": user.get("id"),
        }
        try:
            self.cloud.rest("POST", "myra_updates", data=row, prefer="return=representation")
            if not draft:
                self.cloud.rpc("myra_log_admin_activity", {"p_action": "published_update", "p_details": {"title": title, "version": version}})
            QMessageBox.information(self, "MYRA Admin", "Draft saved." if draft else "Update published.")
            self.refresh_all()
        except Exception as exc:
            QMessageBox.critical(self, "MYRA Admin", str(exc))

    def _save_system(self):
        try:
            user = self.cloud.user() or {}
            self.cloud.rest("PATCH", "system_settings", params={"id": "eq.1"}, data={
                "maintenance_enabled": self.maintenance_toggle.isChecked(),
                "system_enabled": self.system_toggle.isChecked(),
                "maintenance_message": self.maintenance_message.toPlainText().strip(),
                "updated_at": "now",
                "updated_by": user.get("id"),
            }, prefer="return=minimal")
            self.cloud.rpc("myra_log_admin_activity", {"p_action": "changed_system_status", "p_details": {
                "maintenance_enabled": self.maintenance_toggle.isChecked(),
                "system_enabled": self.system_toggle.isChecked(),
            }})
            QMessageBox.information(self, "MYRA Admin", "System status saved.")
            self.refresh_all()
        except Exception as exc:
            QMessageBox.critical(self, "MYRA Admin", str(exc))


def open_account(parent=None):
    dialog = AccountDialog(parent)
    return dialog.exec_() == QDialog.Accepted


def open_admin(parent=None, default_email=""):
    login = AdminLoginDialog(parent, default_email)
    if login.exec_() != QDialog.Accepted:
        return False
    dashboard = AdminDashboardDialog(parent)
    dashboard.cloud = login.cloud
    dashboard.refresh_all()
    dashboard.exec_()
    return True


def _version_tuple(value):
    numbers = re.findall(r"\d+", str(value or ""))
    if not numbers:
        return (0,)
    return tuple(int(number) for number in numbers)


def check_update(parent, cloud, current_version):
    try:
        latest = cloud.latest_update()
        if not latest:
            QMessageBox.information(parent, "MYRA Update", "No published update is available.")
            return
        if _version_tuple(latest.get("version", "")) <= _version_tuple(current_version):
            QMessageBox.information(parent, "MYRA Update", "MYRA is already up to date.")
            return
        cloud.record_update_request(current_version)
        dialog = UpdateDialog(latest, current_version, parent)
        if dialog.exec_() != QDialog.Accepted:
            return
        download_url = latest.get("download_url")
        if not download_url:
            QMessageBox.information(parent, "MYRA Update", "The update is published, but no installer download is configured yet.")
            return
        webbrowser.open(download_url)
        QMessageBox.information(parent, "MYRA Update", "The signed installer download has opened. Close MYRA and install the downloaded release.")
    except Exception as exc:
        QMessageBox.critical(parent, "MYRA Update", str(exc))
