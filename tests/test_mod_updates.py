"""Offline black-box acceptance and regression tests for modded version updates (M1/M2/M3)."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import minecraft_launcher_lib as mll
import requests

from hmzlauncher.core import versions
from hmzlauncher.core.config import LauncherConfig


def _create_installed_version(
    game_dir: str | Path,
    version_id: str,
    *,
    inherits_from: str | None = None,
    mtime: float | None = None,
) -> Path:
    ver_dir = Path(game_dir) / "versions" / version_id
    ver_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"id": version_id, "type": "release"}
    if inherits_from is not None:
        payload["inheritsFrom"] = inherits_from
    json_path = ver_dir / f"{version_id}.json"
    json_path.write_text(json.dumps(payload), encoding="utf-8")
    if mtime is not None:
        os.utime(json_path, (mtime, mtime))
        os.utime(ver_dir, (mtime, mtime))
    return ver_dir


def _list_installed_from_disk(game_dir: str | Path) -> list[dict[str, str]]:
    versions_dir = Path(game_dir) / "versions"
    if not versions_dir.exists():
        return []
    result: list[dict[str, str]] = []
    for d in sorted(versions_dir.iterdir()):
        if d.is_dir() and (d / f"{d.name}.json").exists():
            result.append({"id": d.name, "type": "release", "releaseTime": ""})
    return result


def _make_fake_mll_loader(
    loader_id: str,
    *,
    supported_mc: set[str],
    versions_by_mc: dict[str, list[str]],
    installed_id_fn,
    install_side_effect=None,
) -> MagicMock:
    loader = MagicMock()
    loader.get_id.return_value = loader_id
    loader.is_minecraft_version_supported.side_effect = lambda mc: mc in supported_mc
    loader.get_minecraft_versions.side_effect = lambda _stable: sorted(supported_mc, reverse=True)
    loader.get_loader_versions.side_effect = lambda mc, _stable: list(versions_by_mc.get(mc, []))
    loader.get_installed_version.side_effect = installed_id_fn
    if install_side_effect is not None:
        loader.install.side_effect = install_side_effect
    return loader


def _make_http_500_response(body: str = "<html><body>500 Internal Server Error</body></html>") -> requests.Response:
    resp = requests.Response()
    resp.status_code = 500
    resp.url = "https://example.invalid/error"
    resp._content = body.encode("utf-8")
    resp.headers["Content-Type"] = "text/html; charset=utf-8"
    return resp


class _OfflineBaseTestCase(unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        versions._optifine_cache = None
        cache = getattr(getattr(mll, "_helper", None), "_requests_response_cache", None)
        if isinstance(cache, dict):
            cache.clear()
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.game_dir = self.tmp_path / "minecraft"
        self.game_dir.mkdir(parents=True, exist_ok=True)
        self.app_data_dir = self.tmp_path / "app_data"
        self.app_data_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        versions._optifine_cache = None
        cache = getattr(getattr(mll, "_helper", None), "_requests_response_cache", None)
        if isinstance(cache, dict):
            cache.clear()
        self._tmp.cleanup()
        super().tearDown()


class TestVersionParsingAndComparator(_OfflineBaseTestCase):
    def test_get_installed_version_meta_extracts_loader_and_mc_versions(self) -> None:
        cases = [
            ("1.21.4-forge-54.1.22", None, "forge", "1.21.4", "54.1.22"),
            ("1.12.2-forge1.12.2-14.23.5.2860", None, "forge", "1.12.2", "14.23.5.2860"),
            ("1.7.10-Forge10.13.4.1614-1.7.10", None, "forge", "1.7.10", "10.13.4.1614-1.7.10"),
            ("fabric-loader-0.16.10-1.21.4", None, "fabric", "1.21.4", "0.16.10"),
            ("quilt-loader-0.28.0-1.21.4", None, "quilt", "1.21.4", "0.28.0"),
            ("neoforge-21.4.161", None, "neoforge", "1.21.4", "21.4.161"),
            ("neoforge-21.0.1", None, "neoforge", "1.21", "21.0.1"),
            ("1.20.1-neoforge-47.1.106", None, "neoforge", "1.20.1", "47.1.106"),
            ("1.21.4-OptiFine_HD_U_J3", None, "optifine", "1.21.4", "HD_U_J3"),
            ("1.21.4-OptiFine_HD_U_J4_pre2", "1.21.4", "optifine", "1.21.4", "HD_U_J4_pre2"),
        ]
        for version_id, inherits_from, exp_loader, exp_mc, exp_lv in cases:
            with self.subTest(version_id=version_id):
                _create_installed_version(self.game_dir, version_id, inherits_from=inherits_from)
                meta = versions.get_installed_version_meta(str(self.game_dir), version_id)
                self.assertEqual(meta["id"], version_id)
                self.assertEqual(meta["loader_id"], exp_loader)
                self.assertEqual(meta["mc_version"], exp_mc)
                self.assertEqual(meta["loader_version"], exp_lv)

    def test_compare_loader_versions_edge_cases(self) -> None:
        comparisons = [
            ("54.1.22", "54.1.6", 1),
            ("54.1.6", "54.1.22", -1),
            ("54.1.22", "54.1.22", 0),
            ("0.20.1", "0.16.10", 1),
            ("21.4.161", "21.4.120", 1),
            ("21.4.124", "21.4.124-beta", 1),
            ("HD_U_J3", "HD_U_J3_pre15", 1),
            ("HD_U_J4", "HD_U_J3", 1),
            ("HD_U_J4_pre2", "HD_U_J3", 1),
            ("HD_U_J3", "HD_U_J4_pre2", -1),
            ("HD_U_J10", "HD_U_J3", 1),
            ("10.13.4.1614-1.7.10", "10.13.4.1614-1.7.10", 0),
        ]
        for left, right, expected in comparisons:
            with self.subTest(left=left, right=right):
                self.assertEqual(versions._compare_loader_versions(left, right), expected)


class TestModdedVersionUpdates(_OfflineBaseTestCase):
    LOADER_MATRIX = [
        {
            "loader_id": "forge",
            "mc": "1.21.4",
            "old_lv": "54.1.6",
            "new_lv": "54.1.22",
            "old_id": "1.21.4-forge-54.1.6",
            "new_id": "1.21.4-forge-54.1.22",
            "unsorted_remote": ["54.1.6", "54.1.5", "54.1.22"],
            "id_fn": lambda mc, lv: f"{mc}-forge-{lv}",
        },
        {
            "loader_id": "fabric",
            "mc": "1.21.4",
            "old_lv": "0.16.10",
            "new_lv": "0.20.1",
            "old_id": "fabric-loader-0.16.10-1.21.4",
            "new_id": "fabric-loader-0.20.1-1.21.4",
            "unsorted_remote": ["0.20.1", "0.16.10"],
            "id_fn": lambda mc, lv: f"fabric-loader-{lv}-{mc}",
        },
        {
            "loader_id": "neoforge",
            "mc": "1.21.4",
            "old_lv": "21.4.120",
            "new_lv": "21.4.161",
            "old_id": "neoforge-21.4.120",
            "new_id": "neoforge-21.4.161",
            "unsorted_remote": ["21.4.120", "21.4.161"],
            "id_fn": lambda _mc, lv: f"neoforge-{lv}",
        },
        {
            "loader_id": "quilt",
            "mc": "1.21.4",
            "old_lv": "0.28.0",
            "new_lv": "0.30.2",
            "old_id": "quilt-loader-0.28.0-1.21.4",
            "new_id": "quilt-loader-0.30.2-1.21.4",
            "unsorted_remote": ["0.30.2", "0.28.0"],
            "id_fn": lambda mc, lv: f"quilt-loader-{lv}-{mc}",
        },
    ]

    def _optifine_catalog(self, patches: list[tuple[str, str, str]]) -> list[dict[str, str]]:
        return [
            {
                "mcversion": mc,
                "type": otype,
                "patch": patch,
                "filename": f"OptiFine_{mc}_{otype}_{patch}.jar",
            }
            for mc, otype, patch in patches
        ]

    def test_already_up_to_date_skips_install_and_delete_all_five_loaders(self) -> None:
        for case in self.LOADER_MATRIX:
            loader_id = case["loader_id"]
            with self.subTest(loader_id=loader_id):
                latest_id = case["new_id"]
                old_dir = _create_installed_version(
                    self.game_dir, latest_id, inherits_from=case["mc"]
                )
                fake_loader = _make_fake_mll_loader(
                    loader_id,
                    supported_mc={case["mc"]},
                    versions_by_mc={case["mc"]: case["unsorted_remote"]},
                    installed_id_fn=case["id_fn"],
                )
                with (
                    patch("hmzlauncher.core.versions.mll.mod_loader.get_mod_loader", return_value=fake_loader),
                    patch("hmzlauncher.core.versions.mll.utils.get_installed_versions", side_effect=_list_installed_from_disk),
                    patch("hmzlauncher.core.versions.install_modded_version") as mock_install,
                    patch("hmzlauncher.core.versions.install_optifine_version") as mock_of_install,
                    patch("hmzlauncher.core.versions.remove_installed_version") as mock_remove,
                    patch("hmzlauncher.core.versions.subprocess.run") as mock_subproc,
                ):
                    check = versions.check_modded_version_update(latest_id, case["mc"], str(self.game_dir))
                    self.assertFalse(check.update_available)
                    self.assertEqual(check.latest_version_id, latest_id)

                    outcome = versions.perform_modded_version_update(latest_id, case["mc"], str(self.game_dir))
                    self.assertFalse(outcome.updated)
                    self.assertFalse(outcome.removed_old)
                    self.assertEqual(outcome.version_id, latest_id)

                    res_id, removed = versions.update_modded_version(latest_id, case["mc"], str(self.game_dir))
                    self.assertEqual((res_id, removed), (latest_id, False))

                    mock_install.assert_not_called()
                    mock_of_install.assert_not_called()
                    fake_loader.install.assert_not_called()
                    mock_remove.assert_not_called()
                    mock_subproc.assert_not_called()
                    self.assertTrue(old_dir.exists())

        with self.subTest(loader_id="optifine"):
            latest_id = "1.21.4-OptiFine_HD_U_J3"
            old_dir = _create_installed_version(self.game_dir, latest_id, inherits_from="1.21.4")
            of_resp = MagicMock()
            of_resp.json.return_value = self._optifine_catalog(
                [("1.21.4", "HD_U", "I5"), ("1.21.4", "HD_U", "J3")]
            )
            with (
                patch("hmzlauncher.core.versions.requests.get", return_value=of_resp),
                patch("hmzlauncher.core.versions.mll.utils.get_installed_versions", side_effect=_list_installed_from_disk),
                patch("hmzlauncher.core.versions.install_modded_version") as mock_install,
                patch("hmzlauncher.core.versions.install_optifine_version") as mock_of_install,
                patch("hmzlauncher.core.versions.remove_installed_version") as mock_remove,
                patch("hmzlauncher.core.versions.subprocess.run") as mock_subproc,
            ):
                check = versions.check_modded_version_update(latest_id, "1.21.4", str(self.game_dir))
                self.assertFalse(check.update_available)
                self.assertEqual(check.latest_loader_version, "HD_U_J3")

                res_id, removed = versions.update_modded_version(latest_id, "1.21.4", str(self.game_dir))
                self.assertEqual((res_id, removed), (latest_id, False))
                mock_install.assert_not_called()
                mock_of_install.assert_not_called()
                mock_remove.assert_not_called()
                mock_subproc.assert_not_called()
                self.assertTrue(old_dir.exists())

    def test_newer_version_available_same_mc_updates_and_removes_old_all_five_loaders(self) -> None:
        for case in self.LOADER_MATRIX:
            loader_id = case["loader_id"]
            with self.subTest(loader_id=loader_id):
                old_dir = _create_installed_version(
                    self.game_dir, case["old_id"], inherits_from=case["mc"]
                )
                call_order: list[str] = []

                def fake_install(mc_ver, gdir, *, loader_version=None, callback=None, java=None, _c=case):
                    call_order.append("install")
                    self.assertEqual(mc_ver, _c["mc"])
                    self.assertEqual(loader_version, _c["new_lv"])
                    new_id = _c["id_fn"](mc_ver, loader_version)
                    _create_installed_version(gdir, new_id, inherits_from=mc_ver)
                    return new_id

                fake_loader = _make_fake_mll_loader(
                    loader_id,
                    supported_mc={case["mc"]},
                    versions_by_mc={case["mc"]: case["unsorted_remote"]},
                    installed_id_fn=case["id_fn"],
                    install_side_effect=fake_install,
                )

                def track_get_versions(mc, stable):
                    call_order.append("check")
                    return list(case["unsorted_remote"])

                fake_loader.get_loader_versions.side_effect = track_get_versions

                with (
                    patch("hmzlauncher.core.versions.mll.mod_loader.get_mod_loader", return_value=fake_loader),
                    patch("hmzlauncher.core.versions.mll.utils.get_installed_versions", side_effect=_list_installed_from_disk),
                    patch("hmzlauncher.core.versions.ensure_launcher_profiles"),
                ):
                    new_id, removed = versions.update_modded_version(
                        case["old_id"], case["mc"], str(self.game_dir)
                    )
                self.assertEqual(new_id, case["new_id"])
                self.assertTrue(removed)
                self.assertEqual(call_order, ["check", "install"])
                self.assertFalse(old_dir.exists())
                self.assertTrue((self.game_dir / "versions" / case["new_id"]).exists())

        with self.subTest(loader_id="optifine"):
            old_id = "1.21.4-OptiFine_HD_U_I5"
            new_id = "1.21.4-OptiFine_HD_U_J3"
            old_dir = _create_installed_version(self.game_dir, old_id, inherits_from="1.21.4")
            _create_installed_version(self.game_dir, "1.21.4")

            cache_of = self.app_data_dir / "cache" / "optifine"
            cache_of.mkdir(parents=True, exist_ok=True)
            fake_jar = cache_of / "OptiFine_1.21.4_HD_U_J3.jar"
            fake_jar.write_bytes(b"PK" + b"\x00" * 120_000)

            of_resp = MagicMock()
            of_resp.json.return_value = self._optifine_catalog(
                [("1.21.4", "HD_U", "I5"), ("1.21.4", "HD_U", "J3")]
            )

            def fake_subproc(_cmd, check=False):
                _create_installed_version(self.game_dir, new_id, inherits_from="1.21.4")
                return SimpleNamespace(returncode=0)

            with (
                patch("hmzlauncher.core.versions.requests.get", return_value=of_resp),
                patch("hmzlauncher.core.versions.get_default_app_dir", return_value=self.app_data_dir),
                patch("hmzlauncher.core.versions.mll.utils.get_installed_versions", side_effect=_list_installed_from_disk),
                patch("hmzlauncher.core.versions.mll.utils.get_java_executable", return_value="java"),
                patch("hmzlauncher.core.versions.subprocess.run", side_effect=fake_subproc) as mock_run,
            ):
                outcome = versions.perform_modded_version_update(old_id, "1.21.4", str(self.game_dir))
            self.assertTrue(outcome.updated)
            self.assertTrue(outcome.removed_old)
            self.assertEqual(outcome.version_id, new_id)
            self.assertEqual(outcome.check.latest_loader_version, "HD_U_J3")
            mock_run.assert_called_once()
            self.assertFalse(old_dir.exists())
            self.assertTrue((self.game_dir / "versions" / new_id).exists())

    def test_cross_mc_version_update_and_already_installed_target_invariant(self) -> None:
        old_id = "fabric-loader-0.16.10-1.21.4"
        target_id = "fabric-loader-0.20.1-1.21.5"
        old_dir = _create_installed_version(self.game_dir, old_id, inherits_from="1.21.4")

        def fake_install(mc_ver, gdir, *, loader_version=None, callback=None, java=None):
            _create_installed_version(gdir, target_id, inherits_from=mc_ver)
            return target_id

        fake_loader = _make_fake_mll_loader(
            "fabric",
            supported_mc={"1.21.4", "1.21.5"},
            versions_by_mc={"1.21.4": ["0.16.10"], "1.21.5": ["0.20.1", "0.18.0"]},
            installed_id_fn=lambda mc, lv: f"fabric-loader-{lv}-{mc}",
            install_side_effect=fake_install,
        )

        with (
            patch("hmzlauncher.core.versions.mll.mod_loader.get_mod_loader", return_value=fake_loader),
            patch("hmzlauncher.core.versions.mll.utils.get_installed_versions", side_effect=_list_installed_from_disk),
            patch("hmzlauncher.core.versions.ensure_launcher_profiles"),
        ):
            new_id, removed = versions.update_modded_version(old_id, "1.21.5", str(self.game_dir))
            self.assertEqual(new_id, target_id)
            self.assertTrue(removed)
            self.assertFalse(old_dir.exists())
            self.assertTrue((self.game_dir / "versions" / target_id).exists())

            # Now target_id is already installed; updating another 1.21.4 install to 1.21.5 must not reinstall
            other_old = _create_installed_version(self.game_dir, "fabric-loader-0.15.0-1.21.4", inherits_from="1.21.4")
            fake_loader.install.reset_mock()
            check = versions.check_modded_version_update(
                "fabric-loader-0.15.0-1.21.4", "1.21.5", str(self.game_dir)
            )
            self.assertFalse(check.update_available)
            self.assertEqual(check.reason, "latest_already_installed")
            outcome = versions.perform_modded_version_update(
                "fabric-loader-0.15.0-1.21.4", "1.21.5", str(self.game_dir)
            )
            self.assertFalse(outcome.updated)
            fake_loader.install.assert_not_called()
            self.assertTrue(other_old.exists())

    def test_fabric_and_quilt_unsupported_mc_raises_even_if_loader_versions_returned(self) -> None:
        for loader_id, old_id in (
            ("fabric", "fabric-loader-0.16.10-1.21.4"),
            ("quilt", "quilt-loader-0.28.0-1.21.4"),
        ):
            with self.subTest(loader_id=loader_id):
                old_dir = _create_installed_version(self.game_dir, old_id, inherits_from="1.21.4")
                fake_loader = _make_fake_mll_loader(
                    loader_id,
                    supported_mc={"1.21.4"},  # 1.99.9 NOT supported
                    versions_by_mc={"1.99.9": ["0.99.0"]},  # FabricQuiltBase ignores mc_version!
                    installed_id_fn=lambda mc, lv, _lid=loader_id: f"{_lid}-loader-{lv}-{mc}",
                )
                with (
                    patch("hmzlauncher.core.versions.mll.mod_loader.get_mod_loader", return_value=fake_loader),
                    patch("hmzlauncher.core.versions.install_modded_version") as mock_install,
                    patch("hmzlauncher.core.versions.remove_installed_version") as mock_remove,
                ):
                    with self.assertRaises(RuntimeError):
                        versions.update_modded_version(old_id, "1.99.9", str(self.game_dir))
                    mock_install.assert_not_called()
                    mock_remove.assert_not_called()
                    fake_loader.install.assert_not_called()
                    self.assertTrue(old_dir.exists())

    def test_optifine_preview_vs_stable_no_downgrade_and_stable_promotion(self) -> None:
        # 1) Installed HD_U_J3, catalog has HD_U_J3 + HD_U_J4_pre2 -> stable_only prefers HD_U_J3 (up to date)
        j3_id = "1.21.4-OptiFine_HD_U_J3"
        j4_pre_id = "1.21.4-OptiFine_HD_U_J4_pre2"
        _create_installed_version(self.game_dir, j3_id, inherits_from="1.21.4")

        of_resp = MagicMock()
        of_resp.json.return_value = self._optifine_catalog(
            [("1.21.4", "HD_U", "J3_pre15"), ("1.21.4", "HD_U", "J3"), ("1.21.4", "HD_U", "J4_pre2")]
        )
        with (
            patch("hmzlauncher.core.versions.requests.get", return_value=of_resp),
            patch("hmzlauncher.core.versions.mll.utils.get_installed_versions", side_effect=_list_installed_from_disk),
        ):
            chk_j3 = versions.check_modded_version_update(j3_id, "1.21.4", str(self.game_dir))
            self.assertFalse(chk_j3.update_available)
            self.assertEqual(chk_j3.latest_loader_version, "HD_U_J3")

            # 2) Installed HD_U_J4_pre2 -> must NOT downgrade to HD_U_J3
            _create_installed_version(self.game_dir, j4_pre_id, inherits_from="1.21.4")
            chk_pre = versions.check_modded_version_update(j4_pre_id, "1.21.4", str(self.game_dir))
            self.assertFalse(chk_pre.update_available)
            self.assertEqual(chk_pre.reason, "already_up_to_date")

            # 3) Installed HD_U_J3_pre15 (without HD_U_J3 installed yet) -> DOES promote to stable HD_U_J3
            promo_dir = self.tmp_path / "promo_mc"
            j3_pre_id = "1.21.4-OptiFine_HD_U_J3_pre15"
            _create_installed_version(promo_dir, j3_pre_id, inherits_from="1.21.4")
            chk_promo = versions.check_modded_version_update(j3_pre_id, "1.21.4", str(promo_dir))
            self.assertTrue(chk_promo.update_available)
            self.assertEqual(chk_promo.latest_loader_version, "HD_U_J3")

    def test_optifine_gui_cancel_safety_with_existing_game_dir_and_appdata_installs(self) -> None:
        old_id = "1.21.4-OptiFine_HD_U_I5"
        stale_mtime = time.time() - 600.0
        old_dir = _create_installed_version(
            self.game_dir, old_id, inherits_from="1.21.4", mtime=stale_mtime
        )
        _create_installed_version(self.game_dir, "1.21.4", mtime=stale_mtime)

        # Also plant a stale OptiFine inside mocked %APPDATA%/.minecraft
        fake_appdata = self.tmp_path / "appdata_roaming"
        _create_installed_version(
            fake_appdata / ".minecraft",
            "1.21.4-OptiFine_HD_U_I4",
            inherits_from="1.21.4",
            mtime=stale_mtime,
        )

        cache_of = self.app_data_dir / "cache" / "optifine"
        cache_of.mkdir(parents=True, exist_ok=True)
        (cache_of / "OptiFine_1.21.4_HD_U_J3.jar").write_bytes(b"PK" + b"\x00" * 120_000)

        of_resp = MagicMock()
        of_resp.json.return_value = self._optifine_catalog(
            [("1.21.4", "HD_U", "I5"), ("1.21.4", "HD_U", "J3")]
        )

        # User closes OptiFine GUI without installing
        def cancel_gui(_cmd, check=False):
            return SimpleNamespace(returncode=0)

        with (
            patch.dict(os.environ, {"APPDATA": str(fake_appdata)}),
            patch("hmzlauncher.core.versions.requests.get", return_value=of_resp),
            patch("hmzlauncher.core.versions.get_default_app_dir", return_value=self.app_data_dir),
            patch("hmzlauncher.core.versions.mll.utils.get_installed_versions", side_effect=_list_installed_from_disk),
            patch("hmzlauncher.core.versions.mll.utils.get_java_executable", return_value="java"),
            patch("hmzlauncher.core.versions.subprocess.run", side_effect=cancel_gui),
        ):
            with self.assertRaises(RuntimeError):
                versions.install_optifine_version("1.21.4", str(self.game_dir), loader_version="HD_U_J3")
            with self.assertRaises(RuntimeError):
                versions.update_modded_version(old_id, "1.21.4", str(self.game_dir))

        self.assertTrue(old_dir.exists())
        self.assertFalse((self.game_dir / "versions" / "1.21.4-OptiFine_HD_U_J3").exists())
        self.assertFalse((self.game_dir / "versions" / "1.21.4-OptiFine_HD_U_I4").exists())

    def test_error_cases_network_http500_empty_list_and_non_modded(self) -> None:
        old_id = "1.21.4-forge-54.1.6"
        old_dir = _create_installed_version(self.game_dir, old_id, inherits_from="1.21.4")

        # 1) Non-modded version ID
        _create_installed_version(self.game_dir, "1.21.4")
        with self.assertRaises(RuntimeError):
            versions.update_modded_version("1.21.4", "1.21.4", str(self.game_dir))

        # 2) Unknown loader ID
        with self.assertRaises(RuntimeError):
            versions.get_latest_mod_loader_version("unknown_loader", "1.21.4")

        # 3) Network failure (OptiFine & mll loader)
        _create_installed_version(self.game_dir, "1.21.4-OptiFine_HD_U_I5", inherits_from="1.21.4")
        with (
            patch("hmzlauncher.core.versions.requests.get", side_effect=requests.ConnectionError("offline")),
            patch("hmzlauncher.core.versions.install_optifine_version") as mock_of,
            patch("hmzlauncher.core.versions.remove_installed_version") as mock_rm,
        ):
            with self.assertRaises(RuntimeError):
                versions.update_modded_version("1.21.4-OptiFine_HD_U_I5", "1.21.4", str(self.game_dir))
            mock_of.assert_not_called()
            mock_rm.assert_not_called()

        # 4) HTTP 500 HTML/plain-text response through mll._helper.get_requests_response_cache
        #    (verifies real mll loaders when mll omits raise_for_status())
        http500 = _make_http_500_response("<html>500 Bad Gateway</html>")
        for loader_id, vid in (
            ("forge", "1.21.4-forge-54.1.6"),
            ("neoforge", "neoforge-21.4.120"),
            ("fabric", "fabric-loader-0.16.10-1.21.4"),
            ("quilt", "quilt-loader-0.28.0-1.21.4"),
        ):
            with self.subTest(http500_loader=loader_id):
                vdir = _create_installed_version(self.game_dir, vid, inherits_from="1.21.4")
                with (
                    patch("minecraft_launcher_lib._helper.requests.get", return_value=http500),
                    patch("hmzlauncher.core.versions.install_modded_version") as mock_inst,
                    patch("hmzlauncher.core.versions.remove_installed_version") as mock_rm,
                ):
                    with self.assertRaises(RuntimeError):
                        versions.update_modded_version(vid, "1.21.4", str(self.game_dir))
                    mock_inst.assert_not_called()
                    mock_rm.assert_not_called()
                    self.assertTrue(vdir.exists())

        # 5) Empty loader version list
        empty_loader = _make_fake_mll_loader(
            "forge",
            supported_mc={"1.21.4"},
            versions_by_mc={"1.21.4": []},
            installed_id_fn=lambda mc, lv: f"{mc}-forge-{lv}",
        )
        with (
            patch("hmzlauncher.core.versions.mll.mod_loader.get_mod_loader", return_value=empty_loader),
            patch("hmzlauncher.core.versions.install_modded_version") as mock_inst,
            patch("hmzlauncher.core.versions.remove_installed_version") as mock_rm,
        ):
            with self.assertRaises(RuntimeError):
                versions.update_modded_version(old_id, "1.21.4", str(self.game_dir))
            mock_inst.assert_not_called()
            mock_rm.assert_not_called()
            self.assertTrue(old_dir.exists())

    def test_force_refresh_bypasses_optifine_and_mll_caches(self) -> None:
        # Populate _optifine_cache with stale I5, then release J3 remotely
        versions._optifine_cache = self._optifine_catalog([("1.21.4", "HD_U", "I5")])
        of_resp = MagicMock()
        of_resp.json.return_value = self._optifine_catalog(
            [("1.21.4", "HD_U", "I5"), ("1.21.4", "HD_U", "J3")]
        )
        with patch("hmzlauncher.core.versions.requests.get", return_value=of_resp):
            lv_cached, _ = versions.get_latest_mod_loader_version("optifine", "1.21.4", force_refresh=False)
            self.assertEqual(lv_cached, "HD_U_I5")
            lv_fresh, eid_fresh = versions.get_latest_mod_loader_version("optifine", "1.21.4", force_refresh=True)
            self.assertEqual(lv_fresh, "HD_U_J3")
            self.assertEqual(eid_fresh, "1.21.4-OptiFine_HD_U_J3")

        # Populate mll._helper._requests_response_cache with stale entry; force_refresh=True clears it
        import datetime

        stale_resp = requests.Response()
        stale_resp.status_code = 200
        stale_resp._content = json.dumps([{"version": "0.16.10", "stable": True}]).encode("utf-8")
        mll._helper._requests_response_cache["https://meta.fabricmc.net/v2/versions/loader"] = {
            "response": stale_resp,
            "datetime": datetime.datetime.now(),
        }
        fake_fabric = _make_fake_mll_loader(
            "fabric",
            supported_mc={"1.21.4"},
            versions_by_mc={"1.21.4": ["0.20.1", "0.16.10"]},
            installed_id_fn=lambda mc, lv: f"fabric-loader-{lv}-{mc}",
        )
        with patch("hmzlauncher.core.versions.mll.mod_loader.get_mod_loader", return_value=fake_fabric):
            lv, eid = versions.get_latest_mod_loader_version("fabric", "1.21.4", force_refresh=True)
        self.assertEqual(lv, "0.20.1")
        self.assertEqual(eid, "fabric-loader-0.20.1-1.21.4")
        self.assertEqual(mll._helper._requests_response_cache, {})


class TestWorkerAndHeadlessUiContracts(_OfflineBaseTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication

        cls._app = QApplication.instance() or QApplication([])

    def test_update_modded_worker_signals(self) -> None:
        from hmzlauncher.ui.workers import UpdateModdedWorker

        self.assertTrue(hasattr(UpdateModdedWorker, "already_up_to_date"))

        up_to_date_check = versions.ModUpdateCheckResult(
            old_version_id="fabric-loader-0.20.1-1.21.4",
            loader_id="fabric",
            current_mc_version="1.21.4",
            target_mc_version="1.21.4",
            current_loader_version="0.20.1",
            latest_loader_version="0.20.1",
            latest_version_id="fabric-loader-0.20.1-1.21.4",
            update_available=False,
            source="https://meta.fabricmc.net/v2/versions/loader",
            reason="already_up_to_date",
        )
        up_to_date_outcome = versions.ModUpdateOutcome(
            updated=False,
            version_id="fabric-loader-0.20.1-1.21.4",
            old_version_id="fabric-loader-0.20.1-1.21.4",
            removed_old=False,
            check=up_to_date_check,
            message="Fabric zaten güncel (fabric-loader-0.20.1-1.21.4).",
        )
        worker1 = UpdateModdedWorker(str(self.game_dir), "fabric-loader-0.20.1-1.21.4", "1.21.4")
        up_to_date_events: list[tuple[str, str]] = []
        finished_events: list[tuple[str, str, bool]] = []
        failed_events: list[str] = []
        worker1.already_up_to_date.connect(lambda vid, msg: up_to_date_events.append((vid, msg)))
        worker1.finished_update.connect(lambda n, o, r: finished_events.append((n, o, r)))
        worker1.failed.connect(failed_events.append)

        with patch("hmzlauncher.ui.workers.perform_modded_version_update", return_value=up_to_date_outcome):
            worker1.run()

        self.assertEqual(
            up_to_date_events,
            [("fabric-loader-0.20.1-1.21.4", "Fabric zaten güncel (fabric-loader-0.20.1-1.21.4).")],
        )
        self.assertEqual(finished_events, [])
        self.assertEqual(failed_events, [])

        # Updated case
        updated_check = versions.ModUpdateCheckResult(
            old_version_id="1.21.4-forge-54.1.6",
            loader_id="forge",
            current_mc_version="1.21.4",
            target_mc_version="1.21.4",
            current_loader_version="54.1.6",
            latest_loader_version="54.1.22",
            latest_version_id="1.21.4-forge-54.1.22",
            update_available=True,
            source="https://maven.minecraftforge.net/net/minecraftforge/forge/maven-metadata.xml",
            reason="newer_loader_available",
        )
        updated_outcome = versions.ModUpdateOutcome(
            updated=True,
            version_id="1.21.4-forge-54.1.22",
            old_version_id="1.21.4-forge-54.1.6",
            removed_old=True,
            check=updated_check,
            message="Forge güncellendi: 1.21.4-forge-54.1.22",
        )
        worker2 = UpdateModdedWorker(str(self.game_dir), "1.21.4-forge-54.1.6", "1.21.4")
        up_to_date_events.clear()
        finished_events.clear()
        failed_events.clear()
        worker2.already_up_to_date.connect(lambda vid, msg: up_to_date_events.append((vid, msg)))
        worker2.finished_update.connect(lambda n, o, r: finished_events.append((n, o, r)))
        worker2.failed.connect(failed_events.append)

        with patch("hmzlauncher.ui.workers.perform_modded_version_update", return_value=updated_outcome):
            worker2.run()

        self.assertEqual(finished_events, [("1.21.4-forge-54.1.22", "1.21.4-forge-54.1.6", True)])
        self.assertEqual(up_to_date_events, [])
        self.assertEqual(failed_events, [])

        # Failed case
        worker3 = UpdateModdedWorker(str(self.game_dir), "1.21.4-forge-54.1.6", "1.21.4")
        up_to_date_events.clear()
        finished_events.clear()
        failed_events.clear()
        worker3.already_up_to_date.connect(lambda vid, msg: up_to_date_events.append((vid, msg)))
        worker3.finished_update.connect(lambda n, o, r: finished_events.append((n, o, r)))
        worker3.failed.connect(failed_events.append)

        with patch("hmzlauncher.ui.workers.perform_modded_version_update", side_effect=RuntimeError("boom")):
            worker3.run()

        self.assertEqual(failed_events, ["boom"])
        self.assertEqual(finished_events, [])
        self.assertEqual(up_to_date_events, [])

    def test_headless_main_window_smoke_and_m2_ui_contracts(self) -> None:
        import hmzlauncher
        from hmzlauncher import APP_TITLE
        from hmzlauncher.core import accounts, auth, config, launcher, patch_notes, updater
        from hmzlauncher.ui import add_account_dialog, icons, main_window, styles, workers

        self.assertTrue(all([hmzlauncher, accounts, auth, config, launcher, patch_notes, updater]))
        self.assertTrue(all([add_account_dialog, icons, main_window, styles, workers]))

        cfg = LauncherConfig(game_directory=str(self.game_dir), auto_check_updates=False)
        accounts_path = self.app_data_dir / "accounts.json"

        with (
            patch("hmzlauncher.core.config.LauncherConfig.load", return_value=cfg),
            patch("hmzlauncher.core.config.LauncherConfig.save"),
            patch("hmzlauncher.ui.main_window.AccountManager", side_effect=lambda: accounts.AccountManager(accounts_path)),
            patch("hmzlauncher.ui.main_window.MainWindow._refresh_versions"),
            patch("hmzlauncher.ui.main_window.MainWindow._load_mod_loader_mc_versions"),
            patch("hmzlauncher.ui.main_window.MainWindow._load_minecraft_feeds"),
        ):
            win = main_window.MainWindow()
            try:
                self.assertEqual(win.windowTitle(), APP_TITLE)
                if hasattr(win, "_on_update_up_to_date"):
                    with patch("hmzlauncher.ui.main_window.QMessageBox.information") as mock_info:
                        win._on_update_up_to_date(
                            "fabric-loader-0.20.1-1.21.4",
                            "Fabric zaten güncel (fabric-loader-0.20.1-1.21.4).",
                        )
                    self.assertIn("zaten güncel", win.status_label.text())
                    self.assertIn("zaten güncel", win.mod_install_status.text())
                    mock_info.assert_called_once()

                    # Pre-select current_mc in _on_upd_targets_loaded
                    _create_installed_version(self.game_dir, "fabric-loader-0.20.1-1.21.4", inherits_from="1.21.4")
                    win.upd_installed_combo.clear()
                    win.upd_installed_combo.addItem("fabric", "fabric-loader-0.20.1-1.21.4")
                    win._on_upd_targets_loaded("fabric", ["1.21.5", "1.21.4", "1.21.3"], "1.21.4")
                    self.assertEqual(win.upd_target_mc_combo.currentData(), "1.21.4")

                    # Guard against concurrent _update_worker in _start_install_worker
                    fake_running = MagicMock()
                    fake_running.isRunning.return_value = True
                    win._update_worker = fake_running
                    with patch("hmzlauncher.ui.main_window.QMessageBox.warning") as mock_warn:
                        win._start_install_worker("1.21.4", loader_id="")
                    mock_warn.assert_called_once()
                    win._update_worker = None
            finally:
                win.close()


if __name__ == "__main__":
    unittest.main()
