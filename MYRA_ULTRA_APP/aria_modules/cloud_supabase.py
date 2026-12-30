import json
import threading
import time
from pathlib import Path

import requests

from .cloud_config import load_cloud_config


class SupabaseError(Exception):
    pass


class SupabaseCloud:
    """Small REST client for Supabase Auth and PostgREST. Anon/publishable key only."""

    def __init__(self):
        self.url, self.key = load_cloud_config()
        self._lock = threading.RLock()
        self.session = self._load_session()

    @property
    def configured(self):
        return bool(self.url and self.key)

    def _session_path(self):
        directory = Path.home() / ".aria"
        directory.mkdir(parents=True, exist_ok=True)
        return directory / "supabase_session.json"

    def _load_session(self):
        try:
            data = json.loads(self._session_path().read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_session(self):
        try:
            self._session_path().write_text(json.dumps(self.session, indent=2), encoding="utf-8")
        except Exception:
            pass

    def clear_session(self):
        self.session = {}
        try:
            self._session_path().unlink(missing_ok=True)
        except Exception:
            pass

    def _headers(self, access_token=None):
        token = access_token or self.session.get("access_token")
        return {
            "apikey": self.key,
            "Authorization": "Bearer " + (token or self.key),
            "Content-Type": "application/json",
        }

    def _request(self, method, path, access_token=None, data=None, params=None, prefer=None):
        if not self.configured:
            raise SupabaseError("Supabase is not configured.")
        if path not in ("/auth/v1/token?grant_type=password", "/auth/v1/token?grant_type=refresh_token", "/auth/v1/signup", "/auth/v1/recover"):
            if self.session and not self.refresh_if_needed():
                raise SupabaseError("Your session expired. Sign in again.")
        headers = self._headers(access_token)
        if prefer:
            headers["Prefer"] = prefer
        response = requests.request(
            method,
            self.url + path,
            headers=headers,
            json=data,
            params=params,
            timeout=20,
        )
        if response.status_code >= 400:
            try:
                payload = response.json()
                message = payload.get("msg") or payload.get("message") or payload.get("error_description") or str(payload)
            except Exception:
                message = response.text.strip() or "Supabase request failed."
            raise SupabaseError(message)
        if not response.content:
            return None
        try:
            return response.json()
        except Exception:
            return response.text

    def sign_up(self, full_name, phone, email, password):
        payload = {
            "email": email,
            "password": password,
            "data": {"full_name": full_name.strip(), "phone": phone.strip()},
        }
        result = self._request("POST", "/auth/v1/signup", data=payload)
        if isinstance(result, dict) and result.get("access_token"):
            self.session = result
            self._save_session()
        return result

    def sign_in(self, email, password):
        result = self._request(
            "POST",
            "/auth/v1/token?grant_type=password",
            data={"email": email, "password": password},
        )
        if isinstance(result, dict) and result.get("access_token"):
            self.session = result
            self._save_session()
        return result

    def recover_password(self, email):
        return self._request("POST", "/auth/v1/recover", data={"email": email})

    def sign_out(self):
        try:
            self._request("POST", "/auth/v1/logout", prefer="return=minimal")
        finally:
            self.clear_session()

    def refresh_if_needed(self):
        if not self.session:
            return False
        expires_at = self.session.get("expires_at")
        refresh_token = self.session.get("refresh_token")
        if not expires_at or not refresh_token:
            return bool(self.session.get("access_token"))
        if float(expires_at) > time.time() + 60:
            return True
        try:
            result = self._request(
                "POST",
                "/auth/v1/token?grant_type=refresh_token",
                data={"refresh_token": refresh_token},
            )
            if isinstance(result, dict) and result.get("access_token"):
                self.session = result
                self._save_session()
                return True
        except Exception:
            return False
        return False

    def user(self):
        if not self.refresh_if_needed():
            return None
        try:
            return self._request("GET", "/auth/v1/user")
        except Exception:
            return None

    def rest(self, method, table, data=None, params=None, prefer=None):
        return self._request(method, "/rest/v1/" + table, data=data, params=params, prefer=prefer)

    def rpc(self, function_name, params=None):
        return self._request("POST", "/rest/v1/rpc/" + function_name, data=params or {})

    def is_admin(self):
        if not self.refresh_if_needed():
            return False
        try:
            result = self.rpc("myra_is_admin")
            return bool(result is True or (isinstance(result, list) and result and result[0] is True))
        except Exception:
            return False

    def system_settings(self):
        try:
            rpc_result = self.rpc("myra_system_status")
            if isinstance(rpc_result, dict):
                return rpc_result
        except Exception:
            pass
        rows = self.rest("GET", "system_settings", params={"select": "*", "limit": "1"})
        return rows[0] if isinstance(rows, list) and rows else {}

    def latest_update(self):
        rows = self.rest("GET", "myra_updates", params={
            "select": "id,title,description,changelog,version,download_url,sha256,enabled,published_at",
            "enabled": "eq.true",
            "is_draft": "eq.false",
            "order": "published_at.desc",
            "limit": "1",
        })
        return rows[0] if isinstance(rows, list) and rows else None

    def record_update_request(self, current_version):
        user = self.user()
        if not user:
            raise SupabaseError("Sign in before checking for updates.")
        result = self.rpc("myra_request_update", {"p_current_version": current_version})
        if isinstance(result, dict):
            return bool(result.get("first_request"))
        return False
