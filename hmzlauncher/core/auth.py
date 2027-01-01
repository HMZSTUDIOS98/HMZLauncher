"""Authentication backends: Offline (Bedava), Ely.by (+ authlib-injector), and Microsoft OAuth."""

from __future__ import annotations

import base64
import hashlib
import html
import http.server
import re
import secrets
import threading
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import minecraft_launcher_lib as mll
import requests

from hmzlauncher.core.accounts import Account
from hmzlauncher.core.config import get_default_app_dir


ELYBY_AUTH_URL = "https://authserver.ely.by/auth/authenticate"
ELYBY_OAUTH_AUTH_URL = "https://account.ely.by/oauth2/v1"
ELYBY_OAUTH_TOKEN_URL = "https://account.ely.by/api/oauth2/v1/token"
ELYBY_ACCOUNT_INFO_URL = "https://account.ely.by/api/account/v1/info"
ELYBY_CLIENT_ID = "hmzlauncher"
ELYBY_REDIRECT_PORT = 25586
ELYBY_OAUTH_SCOPES = "account_info offline_access minecraft_server_session"

AUTHLIB_INJECTOR_LATEST_URL = "https://authlib-injector.yushi.moe/artifact/latest.json"
MINECRAFT_STORE_URL = "https://www.minecraft.net/store/minecraft-java-bedrock-edition-pc"
MS_DEFAULT_CLIENT_ID = "fa91fa9f-ef3b-4514-a20d-2bdbd4cee1e8"
MS_REDIRECT_PORT = 25585
MS_REDIRECT_URI = "https://hmzstudios98.github.io/HMZLauncher/auth-callback.html"

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")


class AuthError(Exception):
    """Generic authentication error with a user-facing Turkish message."""


class TwoFactorRequiredError(AuthError):
    """Raised when an Ely.by account requires a 2FA TOTP code."""


def generate_offline_uuid(username: str) -> str:
    """Compute Minecraft's standard OfflinePlayer UUIDv3."""
    digest = bytearray(hashlib.md5(f"OfflinePlayer:{username}".encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30  # version 3
    digest[8] = (digest[8] & 0x3F) | 0x80  # RFC 4122 variant
    return str(uuid.UUID(bytes=bytes(digest)))


def create_offline_account(username: str) -> Account:
    """Create a local passwordless (offline) account."""
    clean = username.strip()
    if not _USERNAME_RE.match(clean):
        raise AuthError(
            "Kullanıcı adı 3-16 karakter olmalı ve sadece harf, rakam veya alt çizgi (_) içermelidir."
        )
    return Account(
        account_type="offline",
        username=clean,
        uuid=generate_offline_uuid(clean),
        access_token="0",
    )


def authenticate_elyby(login: str, password: str, totp_code: str = "") -> Account:
    """Authenticate against Ely.by Yggdrasil authserver."""
    clean_login = login.strip()
    if not clean_login or not password:
        raise AuthError("Ely.by e-posta/kullanıcı adı ve şifre gereklidir.")

    effective_password = f"{password}:{totp_code.strip()}" if totp_code.strip() else password
    client_token = uuid.uuid4().hex
    payload = {
        "username": clean_login,
        "password": effective_password,
        "clientToken": client_token,
        "requestUser": True,
    }
    try:
        resp = requests.post(ELYBY_AUTH_URL, json=payload, timeout=15)
    except requests.RequestException as exc:
        raise AuthError(f"Ely.by sunucusuna bağlanılamadı: {exc}") from exc

    try:
        data: dict[str, Any] = resp.json()
    except ValueError as exc:
        raise AuthError(f"Ely.by beklenmeyen yanıt döndürdü (HTTP {resp.status_code}).") from exc

    if resp.status_code != 200:
        err_msg = str(data.get("errorMessage", ""))
        if "two factor" in err_msg.lower() or "totp" in err_msg.lower():
            raise TwoFactorRequiredError(
                "Bu Ely.by hesabı 2 aşamalı doğrulama (2FA) ile korunuyor. Lütfen 6 haneli doğrulama kodunu girin."
            )
        raise AuthError(f"Ely.by giriş başarısız: {err_msg or resp.status_code}")

    profile = data.get("selectedProfile") or {}
    username = profile.get("name") or clean_login
    raw_uuid = str(profile.get("id", ""))
    formatted_uuid = str(uuid.UUID(raw_uuid)) if len(raw_uuid) == 32 else raw_uuid
    access_token = str(data.get("accessToken", ""))

    if not access_token or not formatted_uuid:
        raise AuthError("Ely.by yanıtında profil veya erişim anahtarı eksik.")

    return Account(
        account_type="elyby",
        username=username,
        uuid=formatted_uuid,
        access_token=access_token,
        client_token=str(data.get("clientToken", client_token)),
        email=clean_login if "@" in clean_login else "",
    )


class ElyByOAuthSession:
    """Official Ely.by OAuth2 + PKCE public launcher authentication flow (client_id='hmzlauncher')."""

    def __init__(self, client_id: str = ELYBY_CLIENT_ID) -> None:
        self.client_id = client_id
        self.state = secrets.token_urlsafe(24)
        self.code_verifier = secrets.token_urlsafe(64)
        challenge_digest = hashlib.sha256(self.code_verifier.encode("ascii")).digest()
        self.code_challenge = base64.urlsafe_b64encode(challenge_digest).rstrip(b"=").decode("ascii")

        self._server: http.server.HTTPServer | None = None
        self._port: int = ELYBY_REDIRECT_PORT
        self.redirect_uri: str = f"http://127.0.0.1:{self._port}/elyby/callback"
        self.login_url: str = ""
        self._auth_code: str | None = None
        self._oauth_error: str | None = None
        self._event = threading.Event()

    def start_local_server(self) -> str:
        """Bind local loopback callback server (25586 or OS-assigned free port) and build login_url."""
        session = self

        class _ElyHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                if parsed.path != "/elyby/callback":
                    self.send_response(404)
                    self.end_headers()
                    return

                qs = parse_qs(parsed.query)
                err = qs.get("error", [""])[0]
                returned_state = qs.get("state", [""])[0]
                code = qs.get("code", [""])[0]

                if returned_state != session.state:
                    self.send_response(400)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(
                        (
                            "<html><head><title>HMZLauncher — Ely.by</title></head>"
                            "<body style='background:#181b1f;color:#e6eaee;font-family:Segoe UI,sans-serif;"
                            "display:flex;align-items:center;justify-content:center;height:100vh;margin:0;'>"
                            "<div style='text-align:center;padding:32px 38px;background:#2b2f33;"
                            "border:1px solid #9c27b0;border-radius:6px;max-width:440px;'>"
                            "<h2 style='color:#f87171;margin-top:0;'>Geçersiz state parametresi</h2>"
                            "<p>Oturum doğrulaması eşleşmedi. Bekleyen giriş penceresi aktif kalacaktır.</p>"
                            "</div></body></html>"
                        ).encode("utf-8")
                    )
                    return

                if session._event.is_set():
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(
                        (
                            "<html><head><title>HMZLauncher — Ely.by</title></head>"
                            "<body style='background:#181b1f;color:#e6eaee;font-family:Segoe UI,sans-serif;"
                            "display:flex;align-items:center;justify-content:center;height:100vh;margin:0;'>"
                            "<div style='text-align:center;padding:32px 38px;background:#2b2f33;"
                            "border:1px solid #9c27b0;border-radius:6px;max-width:440px;'>"
                            "<h2 style='color:#d8b4fe;margin-top:0;'>Oturum Zaten Tamamlandı</h2>"
                            "<p>Bu sekmeyi kapatıp HMZLauncher'a dönebilirsiniz.</p>"
                            "</div></body></html>"
                        ).encode("utf-8")
                    )
                    return

                if err:
                    desc = qs.get("error_description", [err])[0]
                    safe_desc = html.escape(str(desc))
                    session._oauth_error = f"Ely.by yetkilendirmesi reddedildi: {desc}"
                    ok_html = (
                        "<h2 style='color:#f87171;margin-top:0;'>Giriş İptal Edildi</h2>"
                        f"<p>{safe_desc}</p>"
                    )
                elif not code:
                    session._oauth_error = "Geçersiz OAuth2 yanıtı (yetkilendirme kodu eksik)."
                    ok_html = (
                        "<h2 style='color:#f87171;margin-top:0;'>Doğrulama Hatası</h2>"
                        "<p>Yetkilendirme kodu alınamadı. Lütfen tekrar deneyin.</p>"
                    )
                else:
                    session._auth_code = code
                    ok_html = (
                        "<h2 style='color:#d8b4fe;margin-top:0;'>HMZLauncher — Ely.by Girişi Başarılı</h2>"
                        "<p>Hesabınız bağlandı. Bu sekmeyi kapatıp HMZLauncher'a dönebilirsiniz.</p>"
                    )

                session._event.set()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    (
                        "<html><head><title>HMZLauncher — Ely.by</title></head>"
                        "<body style='background:#181b1f;color:#e6eaee;font-family:Segoe UI,sans-serif;"
                        "display:flex;align-items:center;justify-content:center;height:100vh;margin:0;'>"
                        "<div style='text-align:center;padding:32px 38px;background:#2b2f33;"
                        "border:1px solid #9c27b0;border-radius:6px;max-width:440px;'>"
                        f"{ok_html}</div></body></html>"
                    ).encode("utf-8")
                )

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        try:
            self._server = http.server.HTTPServer(("127.0.0.1", ELYBY_REDIRECT_PORT), _ElyHandler)
            self._port = ELYBY_REDIRECT_PORT
        except OSError:
            self._server = http.server.HTTPServer(("127.0.0.1", 0), _ElyHandler)
            self._port = int(self._server.server_address[1])

        self.redirect_uri = f"http://127.0.0.1:{self._port}/elyby/callback"
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": ELYBY_OAUTH_SCOPES,
            "state": self.state,
            "code_challenge": self.code_challenge,
            "code_challenge_method": "S256",
        }
        self.login_url = f"{ELYBY_OAUTH_AUTH_URL}?{urlencode(params)}"

        thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        thread.start()
        return self.login_url

    def wait_and_complete(self, timeout: float = 180.0) -> Account:
        """Wait for browser authorization and exchange code + PKCE verifier for Ely.by account."""
        try:
            got = self._event.wait(timeout=timeout)
            if not got:
                raise AuthError("Ely.by tarayıcı girişi zaman aşımına uğradı.")
            if self._oauth_error:
                raise AuthError(self._oauth_error)
            if not self._auth_code:
                raise AuthError("Ely.by yetkilendirme kodu alınamadı.")
        finally:
            self.stop_local_server()

        # Exchange code for access_token & refresh_token using PKCE code_verifier
        try:
            token_resp = requests.post(
                ELYBY_OAUTH_TOKEN_URL,
                data={
                    "client_id": self.client_id,
                    "grant_type": "authorization_code",
                    "code": self._auth_code,
                    "redirect_uri": self.redirect_uri,
                    "code_verifier": self.code_verifier,
                },
                timeout=15,
            )
        except requests.RequestException as exc:
            raise AuthError(f"Ely.by OAuth sunucusuna bağlanılamadı: {exc}") from exc

        try:
            token_data: dict[str, Any] = token_resp.json()
        except ValueError as exc:
            raise AuthError(f"Ely.by geçersiz token yanıtı döndürdü (HTTP {token_resp.status_code}).") from exc

        if token_resp.status_code != 200 or "access_token" not in token_data:
            err_desc = token_data.get("error_description") or token_data.get("error") or token_resp.status_code
            raise AuthError(f"Ely.by token alınamadı: {err_desc}")

        access_token = str(token_data["access_token"])
        refresh_token = str(token_data.get("refresh_token", ""))

        # Fetch player profile (username + Minecraft UUID)
        try:
            info_resp = requests.get(
                ELYBY_ACCOUNT_INFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=15,
            )
            info_resp.raise_for_status()
            info: dict[str, Any] = info_resp.json()
        except Exception as exc:
            raise AuthError(f"Ely.by hesap profili alınamadı: {exc}") from exc

        username = str(info.get("username", "")).strip()
        raw_uuid = str(info.get("uuid", "")).strip().replace("-", "")
        if not username or len(raw_uuid) != 32:
            raise AuthError("Ely.by hesap yanıtında kullanıcı adı veya UUID eksik.")

        return Account(
            account_type="elyby",
            username=username,
            uuid=str(uuid.UUID(raw_uuid)),
            access_token=access_token,
            refresh_token=refresh_token,
            email=str(info.get("email", "")),
        )

    def stop_local_server(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None


def refresh_elyby_account(account: Account) -> Account:
    """Refresh an Ely.by OAuth2 token automatically before game launch."""
    if not account.refresh_token:
        return account
    try:
        resp = requests.post(
            ELYBY_OAUTH_TOKEN_URL,
            data={
                "client_id": ELYBY_CLIENT_ID,
                "grant_type": "refresh_token",
                "refresh_token": account.refresh_token,
            },
            timeout=12,
        )
        if resp.status_code == 200:
            data = resp.json()
            if data.get("access_token"):
                account.access_token = str(data["access_token"])
            if data.get("refresh_token"):
                account.refresh_token = str(data["refresh_token"])
            # Also sync latest Ely.by username if changed
            info_resp = requests.get(
                ELYBY_ACCOUNT_INFO_URL,
                headers={"Authorization": f"Bearer {account.access_token}"},
                timeout=10,
            )
            if info_resp.status_code == 200:
                info = info_resp.json()
                if info.get("username"):
                    account.username = str(info["username"])
    except Exception:
        pass
    return account


def ensure_authlib_injector() -> Path:
    """Ensure authlib-injector.jar is downloaded and SHA-256 verified for Ely.by skin/auth support."""
    cache_dir = get_default_app_dir() / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    jar_path = cache_dir / "authlib-injector.jar"
    if jar_path.exists() and jar_path.stat().st_size > 100_000:
        return jar_path

    meta_resp = requests.get(AUTHLIB_INJECTOR_LATEST_URL, timeout=15)
    meta_resp.raise_for_status()
    meta = meta_resp.json()
    download_url = str(meta.get("download_url", ""))
    expected_sha256 = str((meta.get("checksums") or {}).get("sha256", "")).strip().lower()

    if not download_url.startswith("https://"):
        raise AuthError("authlib-injector indirme adresi güvenli (HTTPS) değil.")

    hasher = hashlib.sha256()
    with requests.get(download_url, stream=True, timeout=60) as r:
        r.raise_for_status()
        tmp_path = jar_path.with_suffix(".tmp")
        with tmp_path.open("wb") as fh:
            for chunk in r.iter_content(chunk_size=65536):
                if chunk:
                    hasher.update(chunk)
                    fh.write(chunk)

    if expected_sha256 and hasher.hexdigest().lower() != expected_sha256:
        tmp_path.unlink(missing_ok=True)
        raise AuthError("authlib-injector.jar SHA-256 bütünlük doğrulaması başarısız oldu!")

    tmp_path.replace(jar_path)
    return jar_path


class MicrosoftLoginSession:
    """Manages PKCE Microsoft OAuth flow via custom HMZLauncher web callback -> local loopback receiver."""

    def __init__(self, client_id: str = "", redirect_uri: str = MS_REDIRECT_URI) -> None:
        self.client_id = client_id.strip() or MS_DEFAULT_CLIENT_ID
        self.redirect_uri = redirect_uri
        self.login_url, self.state, self.code_verifier = mll.microsoft_account.get_secure_login_data(
            self.client_id, self.redirect_uri
        )
        self._callback_url: str | None = None
        self._server: http.server.HTTPServer | None = None
        self._event = threading.Event()

    def start_local_server(self) -> None:
        """Start a one-shot local HTTP server to capture the OAuth redirect."""
        session = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                if parsed.path != "/callback":
                    self.send_response(404)
                    self.end_headers()
                    return

                qs = parse_qs(parsed.query)
                returned_state = qs.get("state", [""])[0]
                if returned_state != session.state:
                    self.send_response(400)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(
                        (
                            "<html><body style='background:#0f172a;color:#e2e8f0;font-family:Segoe UI,sans-serif;"
                            "display:flex;align-items:center;justify-content:center;height:100vh;margin:0;'>"
                            "<div style='text-align:center;padding:32px;background:#1e293b;border-radius:12px;'>"
                            "<h2 style='color:#f87171;margin-top:0;'>Geçersiz state parametresi</h2>"
                            "<p>Oturum doğrulaması eşleşmedi. Bekleyen giriş penceresi aktif kalacaktır.</p>"
                            "</div></body></html>"
                        ).encode("utf-8")
                    )
                    return

                if session._event.is_set():
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(
                        (
                            "<html><body style='background:#0f172a;color:#e2e8f0;font-family:Segoe UI,sans-serif;"
                            "display:flex;align-items:center;justify-content:center;height:100vh;margin:0;'>"
                            "<div style='text-align:center;padding:32px;background:#1e293b;border-radius:12px;'>"
                            "<h2 style='color:#22c55e;margin-top:0;'>Oturum Zaten Tamamlandı</h2>"
                            "<p>Bu sekmeyi kapatıp HMZLauncher'a dönebilirsiniz.</p>"
                            "</div></body></html>"
                        ).encode("utf-8")
                    )
                    return

                session._callback_url = f"http://localhost:{MS_REDIRECT_PORT}{self.path}"
                session._event.set()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    (
                        "<html><body style='background:#0f172a;color:#e2e8f0;font-family:Segoe UI,sans-serif;"
                        "display:flex;align-items:center;justify-content:center;height:100vh;margin:0;'>"
                        "<div style='text-align:center;padding:32px;background:#1e293b;border-radius:12px;'>"
                        "<h2 style='color:#22c55e;margin-top:0;'>HMZLauncher Giriş Başarılı</h2>"
                        "<p>Bu sekmeyi kapatıp HMZLauncher'a dönebilirsiniz.</p>"
                        "</div></body></html>"
                    ).encode("utf-8")
                )

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        self._server = http.server.HTTPServer(("127.0.0.1", MS_REDIRECT_PORT), _Handler)
        thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        thread.start()

    def wait_for_callback(self, timeout: float = 180.0) -> str:
        """Block until the browser hits the local callback URL or times out."""
        try:
            got = self._event.wait(timeout=timeout)
            if not got or not self._callback_url:
                raise AuthError("Microsoft girişi zaman aşımına uğradı.")
            return self._callback_url
        finally:
            self.stop_local_server()

    def stop_local_server(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None

    def complete_from_url(self, redirect_url: str) -> Account:
        """Exchange the authorization code in redirect_url for a Minecraft account with clear error reporting."""
        try:
            auth_code = mll.microsoft_account.parse_auth_code_url(redirect_url, self.state)
            token_resp = mll.microsoft_account.get_authorization_token(
                self.client_id,
                None,
                self.redirect_uri,
                auth_code,
                self.code_verifier,
            )
            if "access_token" not in token_resp:
                err_desc = token_resp.get("error_description") or token_resp.get("error") or str(token_resp)
                raise AuthError(f"Microsoft token reddedildi: {err_desc}")

            token = token_resp["access_token"]
            refresh_token = token_resp.get("refresh_token", "")
            xbl = mll.microsoft_account.authenticate_with_xbl(token)
            xbl_token = xbl["Token"]
            userhash = xbl["DisplayClaims"]["xui"][0]["uhs"]
            xsts = mll.microsoft_account.authenticate_with_xsts(xbl_token)
            mc_auth = mll.microsoft_account.authenticate_with_minecraft(userhash, xsts["Token"])
            if "access_token" not in mc_auth:
                mc_err = mc_auth.get("errorMessage") or mc_auth.get("error") or "Mojang API onayı (aka.ms/mce-reviewappid) gerekiyor."
                raise AuthError(f"Minecraft oturumu alınamadı: {mc_err}")

            profile = mll.microsoft_account.get_profile(mc_auth["access_token"])
            if "error" in profile or "id" not in profile:
                raise AuthError("Bu Microsoft hesabında Minecraft Java Edition sahipliği bulunamadı.")
        except AuthError:
            raise
        except mll.microsoft_account.AccountNotOwnMinecraft as exc:
            raise AuthError("Bu Microsoft hesabında Minecraft Java Edition sahipliği bulunamadı.") from exc
        except mll.microsoft_account.AzureAppNotPermitted as exc:
            raise AuthError("Bu Azure Client ID henüz Mojang tarafından onaylanmamış (aka.ms/mce-reviewappid).") from exc
        except Exception as exc:
            raise AuthError(f"Microsoft girişi tamamlanamadı: {exc}") from exc

        return Account(
            account_type="microsoft",
            username=profile["name"],
            uuid=profile["id"],
            access_token=mc_auth["access_token"],
            refresh_token=refresh_token,
        )


def refresh_microsoft_account(account: Account, client_id: str = "") -> Account:
    """Refresh an expired Microsoft account token before launching."""
    effective_cid = client_id.strip() or MS_DEFAULT_CLIENT_ID
    if not account.refresh_token or not effective_cid:
        return account
    try:
        refreshed = mll.microsoft_account.complete_refresh(
            effective_cid, None, MS_REDIRECT_URI, account.refresh_token
        )
        account.username = refreshed["name"]
        account.uuid = refreshed["id"]
        account.access_token = refreshed["access_token"]
        account.refresh_token = refreshed["refresh_token"]
    except Exception:
        # Keep existing token if offline; game launch will report if expired
        pass
    return account
