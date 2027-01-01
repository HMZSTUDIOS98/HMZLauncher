"""Offline unit tests for Modrinth/CurseForge mod manager and local mods/ toggle."""

from __future__ import annotations

import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from hmzlauncher.core import mods


def _resp(payload: object, *, status_code: int = 200) -> MagicMock:
    r = MagicMock()
    r.status_code = status_code
    r.ok = 200 <= status_code < 300
    r.json.return_value = payload
    return r


def _stream_resp(
    data: bytes | list[bytes],
    *,
    status_code: int = 200,
    url: str = "https://cdn.example.com/mod.jar",
    headers: dict[str, str] | None = None,
) -> MagicMock:
    r = MagicMock()
    r.status_code = status_code
    r.ok = 200 <= status_code < 300
    r.url = url
    r.headers = headers or {}
    r.iter_content.return_value = [data] if isinstance(data, bytes) else list(data)
    r.__enter__.return_value = r
    r.__exit__.return_value = False
    return r


class TestModrinthManager(unittest.TestCase):
    def test_search_modrinth_filters_and_parses_results(self) -> None:
        payload = {
            "hits": [
                {
                    "project_id": "AANobbMI",
                    "slug": "sodium",
                    "title": "Sodium",
                    "author": "jellysquid3",
                    "description": "Fast rendering engine",
                    "downloads": 50_000_000,
                    "categories": ["fabric", "neoforge", "optimization"],
                    "versions": ["1.21.4"],
                }
            ]
        }
        with patch("hmzlauncher.core.mods.requests.get", return_value=_resp(payload)) as mock_get:
            results = mods.search_modrinth("sodium", game_version="1.21.4", loader="fabric")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].source, "modrinth")
        self.assertEqual(results[0].title, "Sodium")
        self.assertIn("fabric", results[0].loaders)
        params = mock_get.call_args.kwargs["params"]
        self.assertIn("versions:1.21.4", params["facets"])
        self.assertIn("categories:fabric", params["facets"])

    def test_install_modrinth_with_required_dependency_and_hash_check(self) -> None:
        main_bytes = b"PK\x03\x04main-mod"
        dep_bytes = b"PK\x03\x04dep-mod"
        main_sha1 = hashlib.sha1(main_bytes).hexdigest()
        dep_sha1 = hashlib.sha1(dep_bytes).hexdigest()

        def fake_get(url: str, **kwargs):
            if url.endswith("/project/mainmod/version"):
                return _resp(
                    [
                        {
                            "version_type": "release",
                            "date_published": "2026-01-02T00:00:00Z",
                            "game_versions": ["1.21.4"],
                            "loaders": ["fabric"],
                            "files": [
                                {
                                    "primary": True,
                                    "filename": "sodium-1.21.4.jar",
                                    "url": "https://cdn.modrinth.com/data/main/sodium-1.21.4.jar",
                                    "hashes": {"sha1": main_sha1},
                                }
                            ],
                            "dependencies": [
                                {"dependency_type": "required", "project_id": "depmod"}
                            ],
                        }
                    ]
                )
            if url.endswith("/project/depmod/version"):
                return _resp(
                    [
                        {
                            "version_type": "release",
                            "date_published": "2026-01-01T00:00:00Z",
                            "game_versions": ["1.21.4"],
                            "loaders": ["fabric"],
                            "files": [
                                {
                                    "primary": True,
                                    "filename": "fabric-api.jar",
                                    "url": "https://cdn.modrinth.com/data/dep/fabric-api.jar",
                                    "hashes": {"sha1": dep_sha1},
                                }
                            ],
                            "dependencies": [],
                        }
                    ]
                )
            if "sodium-1.21.4.jar" in url:
                return _stream_resp(main_bytes)
            if "fabric-api.jar" in url:
                return _stream_resp(dep_bytes)
            raise AssertionError(f"Unexpected URL: {url}")

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("hmzlauncher.core.mods.requests.get", side_effect=fake_get):
                installed = mods.install_modrinth_mod(
                    "mainmod", tmpdir, game_version="1.21.4", loader="fabric"
                )
            self.assertEqual([p.name for p in installed], ["sodium-1.21.4.jar", "fabric-api.jar"])
            for p in installed:
                self.assertTrue(p.exists())

    def test_install_modrinth_rejects_hash_mismatch(self) -> None:
        def fake_get(url: str, **kwargs):
            if url.endswith("/version"):
                return _resp(
                    [
                        {
                            "version_type": "release",
                            "date_published": "2026-01-02T00:00:00Z",
                            "game_versions": ["1.21.4"],
                            "loaders": ["fabric"],
                            "files": [
                                {
                                    "primary": True,
                                    "filename": "bad.jar",
                                    "url": "https://cdn.modrinth.com/bad.jar",
                                    "hashes": {"sha1": "0" * 40},
                                }
                            ],
                            "dependencies": [],
                        }
                    ]
                )
            return _stream_resp(b"corrupted-data")

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("hmzlauncher.core.mods.requests.get", side_effect=fake_get):
                with self.assertRaises(mods.ModManagerError):
                    mods.install_modrinth_mod("bad", tmpdir, game_version="1.21.4", loader="fabric")
            self.assertEqual(list((Path(tmpdir) / "mods").iterdir()), [])

    def test_install_modrinth_raises_when_required_dependency_fails(self) -> None:
        main_bytes = b"PK\x03\x04main-mod"
        main_sha1 = hashlib.sha1(main_bytes).hexdigest()

        def fake_get(url: str, **kwargs):
            if url.endswith("/project/mainmod/version"):
                return _resp(
                    [
                        {
                            "version_type": "release",
                            "date_published": "2026-01-02T00:00:00Z",
                            "game_versions": ["1.21.4"],
                            "loaders": ["fabric"],
                            "files": [
                                {
                                    "primary": True,
                                    "filename": "sodium-1.21.4.jar",
                                    "url": "https://cdn.modrinth.com/data/main/sodium-1.21.4.jar",
                                    "hashes": {"sha1": main_sha1},
                                }
                            ],
                            "dependencies": [
                                {"dependency_type": "required", "project_id": "missing-dep"}
                            ],
                        }
                    ]
                )
            if url.endswith("/project/missing-dep/version"):
                return _resp({}, status_code=404)
            if "sodium-1.21.4.jar" in url:
                return _stream_resp(main_bytes)
            raise AssertionError(f"Unexpected URL: {url}")

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("hmzlauncher.core.mods.requests.get", side_effect=fake_get):
                with self.assertRaises(mods.ModManagerError) as ctx:
                    mods.install_modrinth_mod(
                        "mainmod", tmpdir, game_version="1.21.4", loader="fabric"
                    )
        self.assertIn("Gerekli bağımlılık", str(ctx.exception))


class TestDownloadVerifiedJarSecurity(unittest.TestCase):
    def test_rejects_http_and_post_redirect_http_and_cleans_tmp(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            mods_dir = Path(tmpdir) / "mods"
            mods_dir.mkdir()

            with self.assertRaises(mods.ModManagerError):
                mods._download_verified_jar("http://cdn.example.com/mod.jar", mods_dir, "mod.jar")

            redirect_http = _stream_resp(b"jar", url="http://insecure.example.com/mod.jar")
            with patch("hmzlauncher.core.mods.requests.get", return_value=redirect_http):
                with self.assertRaises(mods.ModManagerError):
                    mods._download_verified_jar("https://cdn.example.com/mod.jar", mods_dir, "mod.jar")

            self.assertEqual(list(mods_dir.iterdir()), [])

    def test_enforces_max_mod_bytes_header_and_stream_and_deletes_tmp(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            mods_dir = Path(tmpdir) / "mods"
            mods_dir.mkdir()

            with patch.object(mods, "MAX_MOD_BYTES", 1024):
                # Content-Length exceeding MAX_MOD_BYTES
                header_too_big = _stream_resp(
                    b"small",
                    headers={"Content-Length": "2048"},
                )
                with patch("hmzlauncher.core.mods.requests.get", return_value=header_too_big):
                    with self.assertRaises(mods.ModManagerError):
                        mods._download_verified_jar("https://cdn.example.com/big.jar", mods_dir, "big.jar")
                self.assertEqual(list(mods_dir.iterdir()), [])

                # Streamed chunks exceeding MAX_MOD_BYTES without Content-Length
                stream_too_big = _stream_resp([b"a" * 600, b"b" * 600])
                with patch("hmzlauncher.core.mods.requests.get", return_value=stream_too_big):
                    with self.assertRaises(mods.ModManagerError):
                        mods._download_verified_jar("https://cdn.example.com/stream.jar", mods_dir, "stream.jar")
                self.assertEqual(list(mods_dir.iterdir()), [])


class TestCurseForgeManager(unittest.TestCase):
    def test_search_uses_proxy_without_api_key(self) -> None:
        payload = {"data": []}
        with patch("hmzlauncher.core.mods.requests.get", return_value=_resp(payload)) as mock_get:
            mods.search_curseforge("jei", api_key="")
        called_url = mock_get.call_args.args[0]
        called_headers = mock_get.call_args.kwargs["headers"]
        self.assertTrue(called_url.startswith(mods.CURSEFORGE_PROXY_BASE))
        self.assertNotIn("x-api-key", called_headers)

    def test_explicit_api_key_401_403_does_not_fallback_to_proxy(self) -> None:
        for code in (401, 403):
            with self.subTest(status_code=code):
                with patch(
                    "hmzlauncher.core.mods.requests.get",
                    return_value=_resp({"error": "Unauthorized"}, status_code=code),
                ) as mock_get:
                    with self.assertRaises(mods.ModManagerError):
                        mods.search_curseforge_page("jei", api_key="bad-user-key")
                self.assertEqual(mock_get.call_count, 1)
                self.assertTrue(mock_get.call_args.args[0].startswith(mods.CURSEFORGE_API_BASE))

                with tempfile.TemporaryDirectory() as tmpdir:
                    with patch(
                        "hmzlauncher.core.mods.requests.get",
                        return_value=_resp({"error": "Forbidden"}, status_code=code),
                    ) as mock_get_inst:
                        with self.assertRaises(mods.ModManagerError):
                            mods.install_curseforge_mod("12345", api_key="bad-user-key", game_dir=tmpdir)
                    self.assertEqual(mock_get_inst.call_count, 1)
                    self.assertTrue(mock_get_inst.call_args.args[0].startswith(mods.CURSEFORGE_API_BASE))

    def test_pagination_modrinth_and_curseforge(self) -> None:
        mr_payload = {"total_hits": 450, "hits": [{"project_id": "abc", "slug": "abc", "title": "ABC", "downloads": 10}]}
        with patch("hmzlauncher.core.mods.requests.get", return_value=_resp(mr_payload)) as mock_get:
            page = mods.search_modrinth_page("", game_version="1.21.4", loader="fabric", limit=20, offset=40)
        self.assertEqual(page.total_hits, 450)
        self.assertEqual(page.offset, 40)
        self.assertEqual(mock_get.call_args.kwargs["params"]["offset"], 40)

        cf_payload = {"pagination": {"totalCount": 25000}, "data": [{"id": 1, "name": "TestMod", "downloadCount": 5}]}
        with patch("hmzlauncher.core.mods.requests.get", return_value=_resp(cf_payload)) as mock_get:
            cf_page = mods.search_curseforge_page("", api_key="", limit=20, offset=99999)
        # CurseForge enforces index + pageSize <= 10000
        self.assertEqual(mock_get.call_args.kwargs["params"]["index"], 9980)
        self.assertEqual(cf_page.total_hits, 10000)

    def test_install_curseforge_blocked_raises_with_page_url(self) -> None:
        payload = {
            "data": [
                {
                    "releaseType": 1,
                    "fileDate": "2026-01-01T00:00:00Z",
                    "fileName": "blocked-mod.jar",
                    "downloadUrl": None,
                    "hashes": [],
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("hmzlauncher.core.mods.requests.get", return_value=_resp(payload)):
                with self.assertRaises(mods.CurseForgeDownloadBlockedError) as ctx:
                    mods.install_curseforge_mod(
                        "12345",
                        api_key="test-key",
                        game_dir=tmpdir,
                        page_url="https://www.curseforge.com/minecraft/mc-mods/test",
                    )
        self.assertEqual(ctx.exception.page_url, "https://www.curseforge.com/minecraft/mc-mods/test")


class TestLocalModsManager(unittest.TestCase):
    def test_list_toggle_and_remove_local_mods(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            mods_dir = mods.get_mods_dir(tmpdir)
            jar = mods_dir / "sodium.jar"
            jar.write_bytes(b"1234")

            listed = mods.list_installed_mods(tmpdir)
            self.assertEqual(len(listed), 1)
            self.assertTrue(listed[0].enabled)

            disabled = mods.toggle_installed_mod(jar, tmpdir)
            self.assertEqual(disabled.name, "sodium.jar.disabled")

            listed2 = mods.list_installed_mods(tmpdir)
            self.assertFalse(listed2[0].enabled)

            re_enabled = mods.toggle_installed_mod(disabled, tmpdir)
            self.assertEqual(re_enabled.name, "sodium.jar")

            mods.remove_installed_mod(re_enabled, tmpdir)
            self.assertEqual(mods.list_installed_mods(tmpdir), [])

    def test_headless_mods_panel_loads_in_main_window(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from hmzlauncher.core.accounts import AccountManager
        from hmzlauncher.core.config import LauncherConfig
        from hmzlauncher.ui.main_window import MainWindow

        _app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cfg = LauncherConfig(game_directory=str(tmp / "mc"), auto_check_updates=False)
            with (
                patch("hmzlauncher.core.config.LauncherConfig.load", return_value=cfg),
                patch("hmzlauncher.core.config.LauncherConfig.save"),
                patch("hmzlauncher.ui.main_window.AccountManager", side_effect=lambda: AccountManager(tmp / "accounts.json")),
                patch("hmzlauncher.ui.main_window.MainWindow._refresh_versions"),
                patch("hmzlauncher.ui.main_window.MainWindow._load_mod_loader_mc_versions"),
                patch("hmzlauncher.ui.main_window.MainWindow._load_minecraft_feeds"),
            ):
                win = MainWindow()
                try:
                    self.assertEqual(len(win.hub_tab_buttons), 4)
                    self.assertTrue(hasattr(win, "mods_panel"))
                    self.assertTrue(hasattr(win, "cf_api_key_input"))
                finally:
                    win.close()


class TestHeadlessModsAndMainWindowUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication

        cls._app = QApplication.instance() or QApplication([])

    def _create_main_window(self, tmp: Path, *, show_notices: bool = True):
        from hmzlauncher.core.accounts import AccountManager
        from hmzlauncher.core.config import LauncherConfig
        from hmzlauncher.ui.main_window import MainWindow

        cfg = LauncherConfig(
            game_directory=str(tmp / "mc"),
            auto_check_updates=False,
            show_notices=show_notices,
        )
        with (
            patch("hmzlauncher.core.config.LauncherConfig.load", return_value=cfg),
            patch("hmzlauncher.core.config.LauncherConfig.save"),
            patch("hmzlauncher.ui.main_window.AccountManager", side_effect=lambda: AccountManager(tmp / "accounts.json")),
            patch("hmzlauncher.ui.main_window.MainWindow._refresh_versions"),
            patch("hmzlauncher.ui.main_window.MainWindow._load_mod_loader_mc_versions"),
            patch("hmzlauncher.ui.main_window.MainWindow._load_minecraft_feeds"),
        ):
            return MainWindow()

    def test_get_selected_mc_and_loader(self) -> None:
        from hmzlauncher.ui.main_window import INSTALL_VERSION_SENTINEL

        with tempfile.TemporaryDirectory() as tmpdir:
            win = self._create_main_window(Path(tmpdir))
            try:
                win.play_version_combo.clear()
                win.play_version_combo.addItem("Install", INSTALL_VERSION_SENTINEL)
                win.play_version_combo.setCurrentIndex(0)
                self.assertEqual(win._get_selected_mc_and_loader(), ("", ""))

                win.play_version_combo.addItem("Fabric 1.21.4", "fabric-loader-0.16.9-1.21.4")
                win.play_version_combo.setCurrentIndex(1)
                with patch(
                    "hmzlauncher.ui.main_window.get_installed_version_meta",
                    return_value={
                        "id": "fabric-loader-0.16.9-1.21.4",
                        "loader_id": "fabric",
                        "mc_version": "1.21.4",
                        "loader_version": "0.16.9",
                    },
                ):
                    self.assertEqual(win._get_selected_mc_and_loader(), ("1.21.4", "fabric"))

                win.play_version_combo.addItem("Vanilla 1.21.4", "1.21.4")
                win.play_version_combo.setCurrentIndex(2)
                with patch(
                    "hmzlauncher.ui.main_window.get_installed_version_meta",
                    return_value={
                        "id": "1.21.4",
                        "loader_id": "",
                        "mc_version": "1.21.4",
                        "loader_version": "",
                    },
                ):
                    self.assertEqual(win._get_selected_mc_and_loader(), ("1.21.4", ""))
            finally:
                win.close()

    def test_show_notices_false_keeps_core_tabs_accessible(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            win = self._create_main_window(Path(tmpdir), show_notices=True)
            try:
                win._switch_hub_tab(1)
                self.assertEqual(win.hub_stack.currentIndex(), 1)

                win.config.show_notices = False
                win._apply_background_from_config()

                self.assertFalse(win.notices_container.isHidden())
                self.assertFalse(win.hub_tab_buttons[0].isHidden())
                self.assertTrue(win.hub_tab_buttons[1].isHidden())
                self.assertTrue(win.hub_tab_buttons[2].isHidden())
                self.assertFalse(win.hub_tab_buttons[3].isHidden())
                self.assertEqual(win.hub_stack.currentIndex(), 0)

                win._switch_hub_tab(3)
                self.assertEqual(win.hub_stack.currentIndex(), 3)

                win.config.show_notices = True
                win._apply_background_from_config()
                self.assertFalse(win.hub_tab_buttons[1].isHidden())
                self.assertFalse(win.hub_tab_buttons[2].isHidden())
            finally:
                win.close()

    def test_patch_viewer_anchor_clicked_allows_only_https(self) -> None:
        from PyQt6.QtCore import QUrl

        with tempfile.TemporaryDirectory() as tmpdir:
            win = self._create_main_window(Path(tmpdir))
            try:
                self.assertFalse(win.patch_viewer.openExternalLinks())
                self.assertFalse(win.patch_viewer.openLinks())

                with patch("hmzlauncher.ui.main_window.QDesktopServices.openUrl") as mock_open:
                    win.patch_viewer.anchorClicked.emit(QUrl("http://example.com/bad"))
                    win.patch_viewer.anchorClicked.emit(QUrl("javascript:alert(1)"))
                    mock_open.assert_not_called()

                    https_url = QUrl("https://www.minecraft.net/en-us/article/test")
                    win.patch_viewer.anchorClicked.emit(https_url)
                    mock_open.assert_called_once_with(https_url)
            finally:
                win.close()

    def test_mods_panel_deleted_button_safety_and_api_key_change(self) -> None:
        from PyQt6 import sip
        from PyQt6.QtWidgets import QLabel, QPushButton
        from hmzlauncher.ui.mods_panel import ModsPanelWidget

        with tempfile.TemporaryDirectory() as tmpdir:
            key_holder = {"key": "initial-key"}
            panel = ModsPanelWidget(
                get_game_dir=lambda: tmpdir,
                get_curseforge_key=lambda: key_holder["key"],
            )
            try:
                btn1 = QPushButton("Kur")
                btn2 = QPushButton("Kur")
                btn3 = QPushButton("Kur")
                sip.delete(btn1)
                sip.delete(btn2)
                sip.delete(btn3)

                panel._on_mod_installed("Sodium", ["sodium.jar"], btn1)
                panel._on_cf_blocked("BlockedMod", "Blocked", "", btn2)
                panel._on_mod_install_failed("BrokenMod", "HTTP 500", btn3)

                # Unchanged key preserves CurseForge state
                panel._has_loaded_initial_curseforge = True
                panel._clear_layout(panel.cf_cards_layout)
                sentinel_card = QLabel("CF Result Card")
                panel.cf_cards_layout.addWidget(sentinel_card)
                panel.notify_api_key_changed()
                self.assertTrue(panel._has_loaded_initial_curseforge)
                self.assertEqual(panel.cf_cards_layout.itemAt(0).widget(), sentinel_card)

                # Changed key resets CurseForge state
                key_holder["key"] = "updated-key"
                panel.notify_api_key_changed()
                self.assertFalse(panel._has_loaded_initial_curseforge)
                self.assertNotEqual(panel.cf_cards_layout.itemAt(0).widget(), sentinel_card)
            finally:
                panel.stop_all_workers()
                panel.close()

    def test_mods_panel_open_external_and_icon_worker_https_only(self) -> None:
        from hmzlauncher.ui.mods_panel import ModsPanelWidget, _IconFetchWorker

        with patch("hmzlauncher.ui.mods_panel.webbrowser.open") as mock_browser:
            ModsPanelWidget._open_external("http://example.com/mod")
            ModsPanelWidget._open_external("file:///C:/Windows/win.ini")
            ModsPanelWidget._open_external("javascript:alert(1)")
            mock_browser.assert_not_called()

            ModsPanelWidget._open_external("https://modrinth.com/mod/sodium")
            mock_browser.assert_called_once_with("https://modrinth.com/mod/sodium")

        ok_icon = MagicMock()
        ok_icon.ok = True
        ok_icon.content = b"PNGDATA"
        worker = _IconFetchWorker(
            [
                "http://insecure.example/icon.png",
                "file:///C:/icon.png",
                "https://cdn.modrinth.com/icon.png",
            ]
        )
        emitted: list[tuple[str, bytes]] = []
        worker.fetched.connect(lambda u, b: emitted.append((u, b)))
        with patch("hmzlauncher.ui.mods_panel.requests.get", return_value=ok_icon) as mock_get:
            worker.run()
        self.assertEqual(mock_get.call_count, 1)
        self.assertEqual(mock_get.call_args.args[0], "https://cdn.modrinth.com/icon.png")
        self.assertEqual(emitted, [("https://cdn.modrinth.com/icon.png", b"PNGDATA")])


if __name__ == "__main__":
    unittest.main()
