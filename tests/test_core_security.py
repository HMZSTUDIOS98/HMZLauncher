"""Security and core regression tests for config, accounts, launcher redaction, OAuth state, and patch notes UA."""

from __future__ import annotations

import concurrent.futures
import json
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from hmzlauncher import APP_NAME, APP_VERSION
from hmzlauncher.core import accounts, auth, config, launcher, patch_notes


REPO_ROOT = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestConfigSecurity(unittest.TestCase):
    def test_no_local_secrets_import_or_artifact(self) -> None:
        config_src = (REPO_ROOT / "hmzlauncher" / "core" / "config.py").read_text(encoding="utf-8")
        self.assertNotIn("_local_secrets", config_src)
        core_dir = REPO_ROOT / "hmzlauncher" / "core"
        self.assertFalse((core_dir / "_local_secrets.py").exists())
        pycache = core_dir / "__pycache__"
        if pycache.exists():
            self.assertEqual(list(pycache.glob("_local_secrets*.pyc")), [])

    def test_env_curseforge_key_never_persisted_to_disk_or_config_field(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            mc_dir = Path(tmpdir) / "mc"
            with patch.dict(os.environ, {"HMZ_CURSEFORGE_API_KEY": "env-secret-cf-key"}, clear=False):
                cfg = config.LauncherConfig(game_directory=str(mc_dir))
                self.assertEqual(cfg.curseforge_api_key, "")
                self.assertEqual(cfg.get_effective_curseforge_api_key(), "env-secret-cf-key")

                cfg.save(cfg_path)
                raw_saved = json.loads(cfg_path.read_text(encoding="utf-8"))
                self.assertEqual(raw_saved["curseforge_api_key"], "")

                loaded = config.LauncherConfig.load(cfg_path)
                self.assertEqual(loaded.curseforge_api_key, "")
                self.assertEqual(loaded.get_effective_curseforge_api_key(), "env-secret-cf-key")

                # Defense-in-depth: even if assigned to field, env value is stripped before saving
                loaded.curseforge_api_key = "env-secret-cf-key"
                loaded.save(cfg_path)
                raw_saved_2 = json.loads(cfg_path.read_text(encoding="utf-8"))
                self.assertEqual(raw_saved_2["curseforge_api_key"], "")

    def test_dpapi_encrypt_decrypt_and_legacy_plaintext_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            mc_dir = Path(tmpdir) / "mc"
            legacy_payload = {
                "game_directory": str(mc_dir),
                "config_version": 3,
                "curseforge_api_key": "legacy-user-cf-key",
            }
            cfg_path.write_text(json.dumps(legacy_payload), encoding="utf-8")

            loaded = config.LauncherConfig.load(cfg_path)
            self.assertEqual(loaded.curseforge_api_key, "legacy-user-cf-key")

            if os.name == "nt":
                persisted = json.loads(cfg_path.read_text(encoding="utf-8"))
                self.assertTrue(str(persisted["curseforge_api_key"]).startswith(accounts._DPAPI_PREFIX))
                self.assertNotIn("legacy-user-cf-key", cfg_path.read_text(encoding="utf-8"))

                reloaded = config.LauncherConfig.load(cfg_path)
                self.assertEqual(reloaded.curseforge_api_key, "legacy-user-cf-key")

    def test_utf8_bom_and_turkish_path_loading(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            turkish_mc_dir = Path(tmpdir) / "Kullanıcılar" / "ÇağrıŞahin" / ".minecraft"
            payload = {
                "game_directory": str(turkish_mc_dir),
                "config_version": 3,
                "show_notices": True,
            }
            # Simulate Inno Setup SaveStringToUTF8File (UTF-8 BOM)
            cfg_path.write_bytes(b"\xef\xbb\xbf" + json.dumps(payload, ensure_ascii=False).encode("utf-8"))

            loaded = config.LauncherConfig.load(cfg_path)
            self.assertEqual(loaded.game_directory, str(turkish_mc_dir))
            self.assertTrue((turkish_mc_dir / "launcher_profiles.json").exists())

    def test_concurrent_config_save_does_not_raise_permission_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            cfg = config.LauncherConfig(game_directory=str(Path(tmpdir) / "mc"), curseforge_api_key="cf-key")
            cfg.save(cfg_path)

            def _writer() -> None:
                for _ in range(25):
                    cfg.save(cfg_path)

            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                futures = [ex.submit(_writer) for _ in range(4)]
                for f in futures:
                    f.result()

            reloaded = config.LauncherConfig.load(cfg_path)
            self.assertEqual(reloaded.curseforge_api_key, "cf-key")


class TestAccountsSecurity(unittest.TestCase):
    def test_protect_secret_fail_closed_on_windows_dpapi_failure(self) -> None:
        with patch.object(accounts.os, "name", "nt"):
            with patch.object(accounts.ctypes.windll.crypt32, "CryptProtectData", return_value=0):
                with self.assertRaises(RuntimeError):
                    accounts._protect_secret("sensitive-token-123")

            with patch.object(
                accounts.ctypes.windll.crypt32,
                "CryptProtectData",
                side_effect=OSError("DPAPI unavailable"),
            ):
                with self.assertRaises(RuntimeError):
                    accounts._protect_secret("sensitive-token-456")

    def test_atomic_save_creates_bak_and_load_recovers_from_corrupt_primary(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            acc_path = Path(tmpdir) / "accounts.json"
            bak_path = acc_path.with_suffix(".json.bak")
            corrupt_path = acc_path.with_suffix(".json.corrupt")

            mgr = accounts.AccountManager(acc_path)
            mgr.add_or_update(
                accounts.Account(
                    account_type="elyby",
                    username="Steve",
                    uuid="00000000-0000-0000-0000-000000000001",
                    access_token="tok-1",
                    refresh_token="ref-1",
                )
            )
            self.assertTrue(acc_path.exists())
            self.assertFalse(bak_path.exists())

            # Second save backs up the valid primary into .bak via os.replace
            mgr.add_or_update(
                accounts.Account(
                    account_type="offline",
                    username="Alex",
                    uuid="00000000-0000-0000-0000-000000000002",
                    access_token="0",
                )
            )
            self.assertTrue(bak_path.exists())

            # Corrupt primary file; reload should recover from .bak and quarantine primary
            acc_path.write_text("{corrupt-json", encoding="utf-8")
            recovered = accounts.AccountManager(acc_path)
            self.assertEqual([a.username for a in recovered.accounts], ["Steve"])
            self.assertTrue(corrupt_path.exists())
            self.assertEqual(corrupt_path.read_text(encoding="utf-8"), "{corrupt-json")

    def test_migration_dpapi_failure_does_not_mark_primary_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            acc_path = Path(tmpdir) / "accounts.json"
            corrupt_path = acc_path.with_suffix(".json.corrupt")
            acc_path.write_text(
                json.dumps(
                    [
                        {
                            "id": "1",
                            "account_type": "elyby",
                            "username": "Player1",
                            "uuid": "00000000-0000-0000-0000-000000000001",
                            "access_token": "plaintext-legacy-token",
                            "refresh_token": "",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            with (
                patch.object(accounts.os, "name", "nt"),
                patch.object(accounts, "_protect_secret", side_effect=RuntimeError("DPAPI fail")),
            ):
                with self.assertRaises(RuntimeError):
                    accounts.AccountManager(acc_path)
            self.assertTrue(acc_path.exists())
            self.assertFalse(corrupt_path.exists())

    def test_concurrent_account_save_and_load_does_not_raise_permission_error_or_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            acc_path = Path(tmpdir) / "accounts.json"
            corrupt_path = acc_path.with_suffix(".json.corrupt")
            mgr = accounts.AccountManager(acc_path)
            mgr.add_or_update(
                accounts.Account(
                    account_type="elyby",
                    username="Player1",
                    uuid="00000000-0000-0000-0000-000000000001",
                    access_token="tok-1",
                    refresh_token="ref-1",
                )
            )

            def _writer() -> None:
                for _ in range(25):
                    mgr.save()

            def _reader() -> None:
                for _ in range(25):
                    loaded = accounts.AccountManager(acc_path)
                    self.assertGreaterEqual(len(loaded.accounts), 1)

            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                futures = [
                    ex.submit(_writer),
                    ex.submit(_writer),
                    ex.submit(_reader),
                    ex.submit(_reader),
                ]
                for f in futures:
                    f.result()

            self.assertFalse(corrupt_path.exists())
            final_mgr = accounts.AccountManager(acc_path)
            self.assertEqual([a.username for a in final_mgr.accounts], ["Player1"])


class TestLauncherRedaction(unittest.TestCase):
    def test_redact_command_for_log_masks_all_secret_forms(self) -> None:
        cmd = [
            "java",
            "-Dauth.password=superpass",
            "-Dmy.Api_Token=tok123",
            "-Xmx4096M",
            "net.minecraft.client.main.Main",
            "--username",
            "HMZPlayer",
            "--accessToken",
            "acc_space_secret",
            "--accessToken=acc_eq_secret",
            "--clientId=cid_secret",
            "--xuid=xuid_secret",
            "--token=tok_eq_secret",
            "--refreshToken=ref_eq_secret",
            "--session=sess_eq_secret",
            "Authorization: Bearer inline_bearer_secret",
            "Bearer",
            "split_bearer_secret",
        ]
        out = launcher.redact_command_for_log(cmd)

        for secret in (
            "superpass",
            "tok123",
            "acc_space_secret",
            "acc_eq_secret",
            "cid_secret",
            "xuid_secret",
            "tok_eq_secret",
            "ref_eq_secret",
            "sess_eq_secret",
            "inline_bearer_secret",
            "split_bearer_secret",
        ):
            self.assertNotIn(secret, out)

        self.assertIn("-Dauth.password=***", out)
        self.assertIn("-Dmy.Api_Token=***", out)
        self.assertIn("--accessToken ***", out)
        self.assertIn("--accessToken=***", out)
        self.assertIn("--clientId=***", out)
        self.assertIn("--xuid=***", out)
        self.assertIn("--token=***", out)
        self.assertIn("--refreshToken=***", out)
        self.assertIn("--session=***", out)
        self.assertIn("Bearer ***", out)
        self.assertIn("--username HMZPlayer", out)


class TestOAuthCallbackStateValidation(unittest.TestCase):
    def test_elyby_callback_rejects_invalid_state_then_accepts_valid_state(self) -> None:
        session = auth.ElyByOAuthSession()
        with patch.object(auth, "ELYBY_REDIRECT_PORT", _free_port()):
            session.start_local_server()
        try:
            bad = requests.get(
                session.redirect_uri,
                params={"code": "forged-code", "state": "invalid-state"},
                timeout=5,
            )
            self.assertEqual(bad.status_code, 400)
            self.assertFalse(session._event.is_set())
            self.assertIsNone(session._auth_code)
            self.assertIsNone(session._oauth_error)

            good = requests.get(
                session.redirect_uri,
                params={"code": "valid-ely-code", "state": session.state},
                timeout=5,
            )
            self.assertEqual(good.status_code, 200)
            self.assertTrue(session._event.is_set())
            self.assertEqual(session._auth_code, "valid-ely-code")
        finally:
            session.stop_local_server()

    def test_microsoft_callback_rejects_invalid_state_then_accepts_valid_state(self) -> None:
        port = _free_port()
        with patch.object(auth, "MS_REDIRECT_PORT", port):
            session = auth.MicrosoftLoginSession()
            session.start_local_server()
            try:
                base_cb = f"http://127.0.0.1:{port}/callback"
                bad = requests.get(
                    base_cb,
                    params={"code": "forged-code", "state": "wrong-state"},
                    timeout=5,
                )
                self.assertEqual(bad.status_code, 400)
                self.assertFalse(session._event.is_set())
                self.assertIsNone(session._callback_url)

                good = requests.get(
                    base_cb,
                    params={"code": "valid-ms-code", "state": session.state},
                    timeout=5,
                )
                self.assertEqual(good.status_code, 200)
                self.assertTrue(session._event.is_set())
                self.assertIsNotNone(session._callback_url)
                self.assertIn("code=valid-ms-code", session._callback_url or "")
            finally:
                session.stop_local_server()


class TestPatchNotesUserAgent(unittest.TestCase):
    def test_user_agent_matches_package_version(self) -> None:
        self.assertIn(f"{APP_NAME}/{APP_VERSION}", patch_notes.USER_AGENT)
        self.assertNotIn("0.1.0-alpha", patch_notes.USER_AGENT)


if __name__ == "__main__":
    unittest.main()
