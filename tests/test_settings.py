from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config.settings as settings


class TestSettings(unittest.TestCase):
    """Tests for environment configuration loading and fallbacks."""

    def test_loaded_settings_have_non_empty_defaults(self) -> None:
        self.assertTrue(settings.APP_NAME)
        self.assertTrue(settings.APP_VERSION)
        self.assertTrue(settings.APP_AUTHOR)
        self.assertIn(settings.LOG_LEVEL, settings.VALID_LOG_LEVELS)
        self.assertEqual(settings.DEFAULT_OPENROUTER_MODEL, "openrouter/free")
        self.assertGreater(settings.OPENROUTER_TIMEOUT, 0)
        self.assertGreater(settings.OPENROUTER_MAX_INPUT_CHARS, 0)

    def test_invalid_openrouter_timeout_falls_back_to_30(self) -> None:
        with patch.dict(
            os.environ,
            {"OPENROUTER_TIMEOUT": "not-a-number", "OPENROUTER_MAX_INPUT_CHARS": "-5"},
            clear=False,
        ):
            reloaded = importlib.reload(settings)
            try:
                self.assertEqual(reloaded.OPENROUTER_TIMEOUT, 30)
                self.assertEqual(reloaded.OPENROUTER_MAX_INPUT_CHARS, 16000)
            finally:
                os.environ.pop("OPENROUTER_TIMEOUT", None)
                os.environ.pop("OPENROUTER_MAX_INPUT_CHARS", None)
                importlib.reload(settings)

    def test_invalid_log_level_falls_back_to_info(self) -> None:
        with patch.dict(os.environ, {"LOG_LEVEL": "VERBOSE"}, clear=False):
            reloaded = importlib.reload(settings)
            try:
                self.assertEqual(reloaded.LOG_LEVEL, "INFO")
                self.assertTrue(reloaded.LOG_LEVEL_INVALID)
            finally:
                os.environ.pop("LOG_LEVEL", None)
                importlib.reload(settings)

    def test_custom_env_values_are_respected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            custom_db = str(Path(tmp_dir) / "custom.db")
            with patch.dict(
                os.environ,
                {
                    "APP_NAME": "TestFalcon",
                    "APP_VERSION": "2.0.0",
                    "APP_AUTHOR": "Tester",
                    "LOG_LEVEL": "debug",
                    "DB_PATH": custom_db,
                },
                clear=False,
            ):
                reloaded = importlib.reload(settings)
                try:
                    self.assertEqual(reloaded.APP_NAME, "TestFalcon")
                    self.assertEqual(reloaded.APP_VERSION, "2.0.0")
                    self.assertEqual(reloaded.APP_AUTHOR, "Tester")
                    self.assertEqual(reloaded.LOG_LEVEL, "DEBUG")
                    self.assertFalse(reloaded.LOG_LEVEL_INVALID)
                    self.assertEqual(reloaded.DB_PATH, Path(custom_db))
                finally:
                    for key in ("APP_NAME", "APP_VERSION", "APP_AUTHOR", "LOG_LEVEL", "DB_PATH"):
                        os.environ.pop(key, None)
                    importlib.reload(settings)

    def test_zssfalcon_home_and_memory_disabled_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            home_path = Path(tmp_dir) / "custom_home"
            with patch.dict(
                os.environ,
                {
                    "ZSSFALCON_HOME": str(home_path),
                    "MEMORY_ENABLED": "false",
                },
                clear=False,
            ):
                reloaded = importlib.reload(settings)
                try:
                    self.assertEqual(reloaded.BASE_DIR, home_path)
                    self.assertEqual(reloaded.DB_PATH, home_path / "database" / "zssfalcon.db")
                    self.assertEqual(reloaded.LOG_DIR, home_path / "logs")
                    self.assertFalse(reloaded.MEMORY_ENABLED)
                finally:
                    os.environ.pop("ZSSFALCON_HOME", None)
                    os.environ.pop("MEMORY_ENABLED", None)
                    importlib.reload(settings)


if __name__ == "__main__":
    unittest.main()
