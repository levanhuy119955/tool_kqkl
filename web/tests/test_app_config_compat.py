import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app_config


class AppConfigCompatibilityTests(unittest.TestCase):
    def tearDown(self):
        app_config.clear_runtime_overrides()

    def test_desktop_mode_keeps_existing_config_keyring_and_profile_behavior(self):
        with tempfile.TemporaryDirectory(prefix="ppc-app-config-desktop-") as temporary:
            root = Path(temporary)
            config_file = root / "PPC_Tool" / "config.json"
            legacy_file = root / "legacy" / "config.json"
            legacy_file.parent.mkdir()
            legacy_file.write_text(
                json.dumps({"chrome_hidden": False, "legacy_option": "kept"}),
                encoding="utf-8",
            )
            with (
                patch.object(app_config, "CONFIG_FILE", str(config_file)),
                patch.object(app_config, "LEGACY_CONFIG_FILE", str(legacy_file)),
                patch.object(app_config, "_HAS_KEYRING", False),
            ):
                loaded = app_config.read_config()
                self.assertEqual(loaded["legacy_option"], "kept")
                self.assertTrue(config_file.is_file())
                app_config.update_config({"saved_option": 12})
                self.assertEqual(app_config.read_config()["saved_option"], 12)
                self.assertFalse(app_config.chrome_hidden())

                with patch.object(app_config, "_HAS_KEYRING", True):
                    with patch.object(app_config.keyring, "get_password", return_value="keyring-value") as get_password:
                        self.assertEqual(app_config.load_secret("api_key"), "keyring-value")
                        get_password.assert_called_once_with(app_config.KEYRING_SERVICE, "api_key")

                expected_profile = os.path.join(
                    os.path.expanduser("~"),
                    "AppData",
                    "Local",
                    "Google",
                    "Chrome",
                    "User Data PPC",
                )
                self.assertEqual(app_config.chrome_profile_dir("vala"), expected_profile)
                self.assertEqual(
                    app_config.chrome_profile_dir("playwright"),
                    os.path.join(os.path.dirname(expected_profile), "User Data PPC Playwright"),
                )

    def test_runtime_mode_never_reads_or_writes_desktop_files_or_keyring(self):
        with tempfile.TemporaryDirectory(prefix="ppc-app-config-runtime-") as temporary:
            root = Path(temporary)
            output = root / "runs" / "45" / "files"
            output.mkdir(parents=True)
            app_config.set_runtime_overrides(
                {
                    "runtime_value": "web",
                    "chrome_hidden": False,
                    "_ppc_run_id": 45,
                    "_ppc_user_acc": "HuyLV",
                },
                {"api_key": "runtime-secret"},
                str(root / "web-data"),
                str(output),
            )
            with (
                patch("builtins.open", side_effect=AssertionError("unexpected file access")),
                patch.object(app_config, "_migrate_legacy_config", side_effect=AssertionError("desktop migration called")),
                patch.object(app_config.keyring, "get_password", side_effect=AssertionError("keyring read")),
                patch.object(app_config.keyring, "set_password", side_effect=AssertionError("keyring write")),
                patch.object(app_config.keyring, "delete_password", side_effect=AssertionError("keyring delete")),
            ):
                self.assertEqual(app_config.read_config()["runtime_value"], "web")
                self.assertNotIn("_ppc_run_id", app_config.read_config())
                self.assertEqual(app_config.load_secret("api_key"), "runtime-secret")
                self.assertEqual(app_config.get_data_dir(), str(root / "web-data"))
                self.assertEqual(app_config.get_output_dir(), str(output))
                self.assertTrue(app_config.chrome_hidden())
                app_config.update_config({"runtime_saved": True})
                app_config.save_secret("api_key", "new-runtime-secret")
                self.assertEqual(app_config.load_secret("api_key"), "new-runtime-secret")
                self.assertEqual(app_config.chrome_profile_dir("vala"), os.path.join(str(root / "web-data"), "profiles", "HuyLV", "vala"))
                self.assertEqual(app_config.chrome_profile_dir("ccs"), os.path.join(str(root / "web-data"), "profiles", "_tmp", "45"))
                saved_paths = []
                self.assertEqual(
                    app_config.save_output_file(saved_paths.append, str(output / "result.xlsx")),
                    str(output / "result.xlsx"),
                )
                self.assertEqual(saved_paths, [str(output / "result.xlsx")])


if __name__ == "__main__":
    unittest.main()
