"""Offline black-box acceptance and regression tests for Hotfix Build A114 and self-updater build comparison (M3)."""

from __future__ import annotations

import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from hmzlauncher import (
    APP_BUILD,
    APP_CHANNEL,
    APP_DISPLAY_VERSION,
    APP_NAME,
    APP_TITLE,
    APP_VERSION,
)
from hmzlauncher.core import updater
from hmzlauncher.core.config import LauncherConfig


REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_api_response(
    payload: object,
    *,
    status_code: int = 200,
) -> MagicMock:
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.ok = 200 <= status_code < 300
    resp.json.return_value = payload
    return resp


def _make_release(
    *,
    tag_name: str,
    name: str,
    draft: bool = False,
    prerelease: bool = True,
    body: str = "Hotfix notes",
    installer_name: str = "",
) -> dict[str, object]:
    assets: list[dict[str, str]] = []
    if installer_name:
        base_dl = f"https://github.com/{updater.GITHUB_REPO}/releases/download/{tag_name}"
        assets.append(
            {
                "name": installer_name,
                "browser_download_url": f"{base_dl}/{installer_name}",
            }
        )
        assets.append(
            {
                "name": "SHA256SUMS.txt",
                "browser_download_url": f"{base_dl}/SHA256SUMS.txt",
            }
        )
    return {
        "tag_name": tag_name,
        "name": name,
        "draft": draft,
        "prerelease": prerelease,
        "body": body,
        "html_url": f"https://github.com/{updater.GITHUB_REPO}/releases/tag/{tag_name}",
        "assets": assets,
    }


class TestMetadataConsistency(unittest.TestCase):
    def test_package_constants_match_build_c137(self) -> None:
        self.assertEqual(APP_NAME, "HMZLauncher")
        self.assertEqual(APP_VERSION, "NT 5.2-alpha")
        self.assertEqual(APP_BUILD, "C137")
        self.assertEqual(APP_CHANNEL, "ALPHA")
        self.assertEqual(APP_DISPLAY_VERSION, "NT v5.2-alpha (Build C137)")
        self.assertEqual(APP_TITLE, "HMZLauncher NT v5.2-alpha (Build C137)")

    def test_packaging_scripts_match_build_c137_without_a114(self) -> None:
        build_ps1 = (REPO_ROOT / "build_setup.ps1").read_text(encoding="utf-8")
        iss_script = (REPO_ROOT / "installer" / "hmzlauncher.iss").read_text(encoding="utf-8")

        self.assertIn('$AppVersion = "NT-5.2-alpha-C137"', build_ps1)
        self.assertNotIn("A114", build_ps1)

        self.assertIn('#define MyAppVersion "NT-5.2-alpha-C137"', iss_script)
        self.assertIn('#define MyAppDisplayVersion "NT v5.2-alpha (Build C137)"', iss_script)
        self.assertIn('#define MyAppNumericVersion "5.2.137.0"', iss_script)
        self.assertIn("Build C137", iss_script)
        self.assertNotIn("A114", iss_script)
        self.assertIn("SaveStringToUTF8File(ConfigPath,", iss_script)
        self.assertNotIn("SaveStringToFile(ConfigPath,", iss_script)
        self.assertIn("SaveStringToFile(ProfilesPath,", iss_script)


class TestParseVersionTuple(unittest.TestCase):
    def test_parses_formats_with_and_without_build(self) -> None:
        cases = [
            ("NT 5.1-alpha", (5, 1, 0, 1, 0, 0, 0)),
            ("NT v5.1-alpha", (5, 1, 0, 1, 0, 0, 0)),
            ("NT-v5.1-alpha-A114", (5, 1, 0, 1, 0, 65, 114)),
            ("NT v5.1-alpha (Build A114)", (5, 1, 0, 1, 0, 65, 114)),
            ("HMZLauncher NT v5.1-alpha (Build A114)", (5, 1, 0, 1, 0, 65, 114)),
            ("A113", (0, 0, 0, 0, 0, 65, 113)),
            ("A114", (0, 0, 0, 0, 0, 65, 114)),
            ("Build A114", (0, 0, 0, 0, 0, 65, 114)),
            ("-A114", (0, 0, 0, 0, 0, 65, 114)),
            ("a114", (0, 0, 0, 0, 0, 65, 114)),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                parsed = updater.parse_version_tuple(raw)
                self.assertEqual(len(parsed), 7)
                self.assertEqual(parsed, expected)

    def test_ordering_across_builds_and_channels(self) -> None:
        ordered_pairs = [
            ("A113", "A114"),
            ("NT-v5.1-alpha-A113", "NT-v5.1-alpha-A114"),
            ("NT-v5.1-alpha-A99", "NT-v5.1-alpha-A100"),
            ("NT-v5.1-alpha-A999", "NT-v5.1-alpha-B001"),
            ("NT 5.1-alpha", "NT-v5.1-alpha-A114"),
            ("NT-v5.1-alpha-A114", "5.1-beta"),
            ("5.1-beta", "5.1-rc1"),
            ("NT-v5.1-alpha-A114", "5.1"),
            ("NT-v5.1-alpha-A114", "5.2-alpha"),
            ("5.2", "6.0"),
        ]
        for lower, higher in ordered_pairs:
            with self.subTest(lower=lower, higher=higher):
                self.assertLess(
                    updater.parse_version_tuple(lower),
                    updater.parse_version_tuple(higher),
                )

    def test_does_not_confuse_version_or_channel_tokens_with_build(self) -> None:
        non_build_cases = [
            ("v5.1", (5, 1, 0, 4, 0, 0, 0)),
            ("5.1-alpha2", (5, 1, 0, 1, 2, 0, 0)),
            ("5.1-rc1", (5, 1, 0, 3, 1, 0, 0)),
            ("", (0, 0, 0, 0, 0, 0, 0)),
            ("   ", (0, 0, 0, 0, 0, 0, 0)),
            ("unparseable-tag", (0, 0, 0, 0, 0, 0, 0)),
        ]
        for raw, expected in non_build_cases:
            with self.subTest(raw=raw):
                self.assertEqual(updater.parse_version_tuple(raw), expected)


class TestIsNewerVersion(unittest.TestCase):
    def test_build_comparisons_and_backward_compatibility(self) -> None:
        self.assertTrue(updater.is_newer_version("NT-v5.1-alpha-A114", "NT 5.1-alpha", "A113"))
        self.assertFalse(updater.is_newer_version("NT-v5.1-alpha-A114", "NT 5.1-alpha", "A114"))
        self.assertFalse(updater.is_newer_version("NT-v5.1-alpha-A113", "NT 5.1-alpha", "A114"))

        # 2-arg call with embedded build numbers
        self.assertTrue(updater.is_newer_version("NT-v5.1-alpha-A114", "NT-v5.1-alpha-A113"))
        self.assertFalse(updater.is_newer_version("NT-v5.1-alpha-A114", "NT-v5.1-alpha-A114"))
        self.assertFalse(updater.is_newer_version("NT-v5.1-alpha-A113", "NT-v5.1-alpha-A114"))

        # remote_build keyword argument
        self.assertTrue(
            updater.is_newer_version("NT 5.1-alpha", "NT 5.1-alpha", "A113", remote_build="A114")
        )
        self.assertFalse(
            updater.is_newer_version("NT 5.1-alpha", "NT 5.1-alpha", "A114", remote_build="A114")
        )

        # Higher channel/version without build beats NT-v5.1-alpha-A114
        self.assertTrue(updater.is_newer_version("5.1", "NT 5.1-alpha", "A114"))
        self.assertTrue(updater.is_newer_version("5.2-alpha", "NT 5.1-alpha", "A114"))
        self.assertTrue(updater.is_newer_version("5.1-beta", "NT 5.1-alpha", "A114"))

        # 1-arg call uses default APP_VERSION / APP_BUILD (NT 5.2-alpha / C137)
        self.assertTrue(updater.is_newer_version("NT-v5.2-alpha-C138"))
        self.assertFalse(updater.is_newer_version("NT-v5.2-alpha-C137"))
        self.assertFalse(updater.is_newer_version("NT-v5.1-alpha-A114"))


class TestCheckForUpdates(unittest.TestCase):
    def test_detects_newer_build_via_tag_name(self) -> None:
        release = _make_release(
            tag_name="NT-v5.1-alpha-A115",
            name="HMZLauncher NT v5.1-alpha (Build A115)",
            installer_name="HMZLauncher-Setup-NT-5.1-alpha-A115.exe",
        )
        with patch("hmzlauncher.core.updater.requests.get", return_value=_make_api_response([release])):
            info, msg = updater.check_for_updates("NT 5.1-alpha", "A114")

        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info.tag_name, "NT-v5.1-alpha-A115")
        self.assertIn("A115", info.version)
        self.assertEqual(info.installer_name, "HMZLauncher-Setup-NT-5.1-alpha-A115.exe")
        self.assertTrue(info.installer_url.endswith("HMZLauncher-Setup-NT-5.1-alpha-A115.exe"))
        self.assertTrue(info.sha256_url.endswith("SHA256SUMS.txt"))
        self.assertTrue(msg.startswith("Yeni sürüm bulundu: v"))
        self.assertIn("A115", msg)

    def test_detects_newer_build_via_release_name_fallback(self) -> None:
        release = _make_release(
            tag_name="NT-v5.1-alpha",
            name="HMZLauncher NT v5.1-alpha (Build A115)",
            installer_name="HMZLauncher-Setup-NT-5.1-alpha-A115.exe",
        )
        with patch("hmzlauncher.core.updater.requests.get", return_value=_make_api_response([release])):
            info, msg = updater.check_for_updates("NT 5.1-alpha", "A114")

        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info.tag_name, "NT-v5.1-alpha")
        self.assertIn("A115", info.version)
        self.assertIn("A115", msg)

    def test_ignores_drafts_and_picks_highest_version_and_build(self) -> None:
        releases = [
            _make_release(tag_name="v6.0", name="Draft 6.0", draft=True, prerelease=False),
            _make_release(tag_name="NT-v5.1-alpha-A113", name="Build A113"),
            _make_release(tag_name="NT-v5.1-alpha-A116", name="Build A116"),
            _make_release(tag_name="NT-v5.1-alpha-A115", name="Build A115"),
            _make_release(tag_name="NT-v5.1-alpha-A999", name="Draft A999", draft=True),
        ]
        with patch("hmzlauncher.core.updater.requests.get", return_value=_make_api_response(releases)):
            info, msg = updater.check_for_updates("NT 5.1-alpha", "A114")

        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info.tag_name, "NT-v5.1-alpha-A116")
        self.assertIn("A116", info.version)
        self.assertIn("A116", msg)

    def test_returns_none_with_build_in_status_when_up_to_date_or_older(self) -> None:
        for remote_tag, remote_name in (
            ("NT-v5.1-alpha-A114", "HMZLauncher NT v5.1-alpha (Build A114)"),
            ("NT-v5.1-alpha-A113", "HMZLauncher NT v5.1-alpha (Build A113)"),
        ):
            with self.subTest(remote_tag=remote_tag):
                rel = _make_release(tag_name=remote_tag, name=remote_name)
                with patch("hmzlauncher.core.updater.requests.get", return_value=_make_api_response([rel])):
                    info, msg = updater.check_for_updates("NT 5.1-alpha", "A114")
                self.assertIsNone(info)
                self.assertIn("A114", msg)

        # 404 / empty / all-drafts also report current build A114
        for status_code, payload in (
            (404, {"message": "Not Found"}),
            (200, []),
            (200, [_make_release(tag_name="NT-v5.1-alpha-A999", name="Draft", draft=True)]),
        ):
            with self.subTest(status_code=status_code, payload=payload):
                resp = _make_api_response(payload, status_code=status_code)
                with patch("hmzlauncher.core.updater.requests.get", return_value=resp):
                    info, msg = updater.check_for_updates("NT 5.1-alpha", "A114")
                self.assertIsNone(info)
                self.assertIn("A114", msg)

    def test_zero_arg_call_uses_package_app_version_and_app_build(self) -> None:
        rel_same = _make_release(
            tag_name="NT-v5.2-alpha-C137",
            name="HMZLauncher NT v5.2-alpha (Build C137)",
        )
        with patch("hmzlauncher.core.updater.requests.get", return_value=_make_api_response([rel_same])):
            info, msg = updater.check_for_updates()
        self.assertIsNone(info)
        self.assertIn("C137", msg)

        rel_newer = _make_release(
            tag_name="NT-v5.2-alpha-C138",
            name="HMZLauncher NT v5.2-alpha (Build C138)",
        )
        with patch("hmzlauncher.core.updater.requests.get", return_value=_make_api_response([rel_newer])):
            info2, msg2 = updater.check_for_updates()
        self.assertIsNotNone(info2)
        assert info2 is not None
        self.assertIn("C138", info2.version)
        self.assertIn("C138", msg2)


class TestUpdaterHeadlessQtSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication

        cls._app = QApplication.instance() or QApplication([])

    def test_check_update_worker_emits_update_info_and_status(self) -> None:
        from hmzlauncher.ui.workers import CheckUpdateWorker

        release = _make_release(
            tag_name="NT-v5.2-alpha-C138",
            name="HMZLauncher NT v5.2-alpha (Build C138)",
            installer_name="HMZLauncher-Setup-NT-5.2-alpha-C138.exe",
        )
        worker = CheckUpdateWorker(silent=True)
        events: list[tuple[object, str, bool]] = []
        worker.checked.connect(lambda info, msg, silent: events.append((info, msg, silent)))

        with patch("hmzlauncher.core.updater.requests.get", return_value=_make_api_response([release])):
            worker.run()

        self.assertEqual(len(events), 1)
        info, msg, silent = events[0]
        self.assertIsInstance(info, updater.UpdateInfo)
        assert isinstance(info, updater.UpdateInfo)
        self.assertIn("C138", info.version)
        self.assertIn("C138", msg)
        self.assertTrue(silent)

    def test_main_window_headless_title_shows_build_c137(self) -> None:
        from hmzlauncher.core.accounts import AccountManager
        from hmzlauncher.ui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cfg = LauncherConfig(game_directory=str(tmp / "mc"), auto_check_updates=False)
            accounts_path = tmp / "accounts.json"
            with (
                patch("hmzlauncher.core.config.LauncherConfig.load", return_value=cfg),
                patch("hmzlauncher.core.config.LauncherConfig.save"),
                patch("hmzlauncher.ui.main_window.AccountManager", side_effect=lambda: AccountManager(accounts_path)),
                patch("hmzlauncher.ui.main_window.MainWindow._refresh_versions"),
                patch("hmzlauncher.ui.main_window.MainWindow._load_mod_loader_mc_versions"),
                patch("hmzlauncher.ui.main_window.MainWindow._load_minecraft_feeds"),
            ):
                win = MainWindow()
                try:
                    self.assertEqual(win.windowTitle(), "HMZLauncher NT v5.2-alpha (Build C137)")
                    self.assertEqual(win.windowTitle(), APP_TITLE)
                finally:
                    win.close()


class TestDownloadUpdateInstaller(unittest.TestCase):
    def _official_info(self, *, sha256_url: str | None = None) -> updater.UpdateInfo:
        base = f"https://github.com/{updater.GITHUB_REPO}/releases/download/NT-v5.2-alpha-C138"
        return updater.UpdateInfo(
            version="NT-5.2-alpha-C138",
            tag_name="NT-v5.2-alpha-C138",
            title="HMZLauncher NT v5.2-alpha (Build C138)",
            notes="Notes",
            html_url=f"https://github.com/{updater.GITHUB_REPO}/releases/tag/NT-v5.2-alpha-C138",
            installer_url=f"{base}/HMZLauncher-Setup-NT-5.2-alpha-C138.exe",
            installer_name="HMZLauncher-Setup-NT-5.2-alpha-C138.exe",
            sha256_url=f"{base}/SHA256SUMS.txt" if sha256_url is None else sha256_url,
        )

    def _stream_exe_resp(self, payload: bytes, *, url: str | None = None) -> MagicMock:
        r = MagicMock()
        r.url = url or f"https://github.com/{updater.GITHUB_REPO}/releases/download/NT-v5.2-alpha-C138/HMZLauncher-Setup-NT-5.2-alpha-C138.exe"
        r.headers = {"content-length": str(len(payload))}
        r.iter_content.return_value = [payload]
        r.__enter__.return_value = r
        r.__exit__.return_value = False
        return r

    def test_matching_sha256sums_succeeds_and_removes_tmp(self) -> None:
        exe_bytes = b"MZ-dummy-installer-bytes"
        digest = hashlib.sha256(exe_bytes).hexdigest()
        info = self._official_info()

        def fake_get(url: str, **kwargs):
            if url.endswith(".exe"):
                return self._stream_exe_resp(exe_bytes)
            if url.endswith("SHA256SUMS.txt"):
                resp = MagicMock()
                resp.url = url
                resp.text = f"{digest}  HMZLauncher-Setup-NT-5.2-alpha-C138.exe\n"
                return resp
            raise AssertionError(f"Unexpected URL: {url}")

        with tempfile.TemporaryDirectory() as tmpdir:
            with (
                patch("hmzlauncher.core.updater.get_default_app_dir", return_value=Path(tmpdir)),
                patch("hmzlauncher.core.updater.requests.get", side_effect=fake_get),
            ):
                target = updater.download_update_installer(info)
            self.assertTrue(target.exists())
            self.assertEqual(target.read_bytes(), exe_bytes)
            self.assertFalse(target.with_suffix(".tmp").exists())

    def test_fail_closed_sha256_errors_raise_and_cleanup_tmp(self) -> None:
        exe_bytes = b"MZ-dummy-installer-bytes"
        wrong_digest = "0" * 64

        with tempfile.TemporaryDirectory() as tmpdir:
            updates_dir = Path(tmpdir) / "cache" / "updates"

            # 1. Missing sha256_url
            with patch("hmzlauncher.core.updater.get_default_app_dir", return_value=Path(tmpdir)):
                with self.assertRaises(RuntimeError):
                    updater.download_update_installer(self._official_info(sha256_url=""))

            # 2. Non-official sha256_url
            with patch("hmzlauncher.core.updater.get_default_app_dir", return_value=Path(tmpdir)):
                with self.assertRaises(RuntimeError):
                    updater.download_update_installer(
                        self._official_info(sha256_url="https://evil.example.com/SHA256SUMS.txt")
                    )

            # 3. SHA256SUMS.txt HTTP error
            def fake_get_http_err(url: str, **kwargs):
                if url.endswith(".exe"):
                    return self._stream_exe_resp(exe_bytes)
                resp = MagicMock()
                resp.url = url
                resp.raise_for_status.side_effect = requests.HTTPError("500 Server Error")
                return resp

            with (
                patch("hmzlauncher.core.updater.get_default_app_dir", return_value=Path(tmpdir)),
                patch("hmzlauncher.core.updater.requests.get", side_effect=fake_get_http_err),
            ):
                with self.assertRaises(requests.HTTPError):
                    updater.download_update_installer(self._official_info())
            self.assertEqual(list(updates_dir.glob("*.tmp")), [])

            # 4. Missing filename entry in SHA256SUMS.txt
            def fake_get_missing_entry(url: str, **kwargs):
                if url.endswith(".exe"):
                    return self._stream_exe_resp(exe_bytes)
                resp = MagicMock()
                resp.url = url
                resp.text = f"{hashlib.sha256(exe_bytes).hexdigest()}  OtherInstaller.exe\n"
                return resp

            with (
                patch("hmzlauncher.core.updater.get_default_app_dir", return_value=Path(tmpdir)),
                patch("hmzlauncher.core.updater.requests.get", side_effect=fake_get_missing_entry),
            ):
                with self.assertRaises(RuntimeError):
                    updater.download_update_installer(self._official_info())
            self.assertEqual(list(updates_dir.glob("*.tmp")), [])

            # 5. Checksum mismatch
            def fake_get_mismatch(url: str, **kwargs):
                if url.endswith(".exe"):
                    return self._stream_exe_resp(exe_bytes)
                resp = MagicMock()
                resp.url = url
                resp.text = f"{wrong_digest}  HMZLauncher-Setup-NT-5.2-alpha-C138.exe\n"
                return resp

            with (
                patch("hmzlauncher.core.updater.get_default_app_dir", return_value=Path(tmpdir)),
                patch("hmzlauncher.core.updater.requests.get", side_effect=fake_get_mismatch),
            ):
                with self.assertRaises(RuntimeError):
                    updater.download_update_installer(self._official_info())
            self.assertEqual(list(updates_dir.glob("*.tmp")), [])
            self.assertFalse((updates_dir / "HMZLauncher-Setup-NT-5.2-alpha-C138.exe").exists())


if __name__ == "__main__":
    unittest.main()
