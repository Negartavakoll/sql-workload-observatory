"""Configuration must fail fast and never expose secrets."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config

MISSING_ENV_FILE = Path(tempfile.gettempdir()) / "bpc-analyzer-missing.env"


class ConfigTestCase(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ, {}, clear=False)
        self._env.start()
        for key in config.ENV_KEYS.values():
            os.environ.pop(key, None)
        self._env_file = mock.patch.object(config, "ENV_FILE", MISSING_ENV_FILE)
        self._env_file.start()

    def tearDown(self):
        self._env_file.stop()
        self._env.stop()


class SettingsTests(ConfigTestCase):
    def test_defaults_are_usable_without_credentials(self):
        settings = config.load_settings()
        self.assertEqual(settings.server, "localhost")
        self.assertEqual(settings.database, "RNDB")
        self.assertEqual(settings.auth_mode, "sql")
        self.assertFalse(settings.has_credentials())

    def test_connection_string_requires_credentials(self):
        settings = config.load_settings()
        with self.assertRaises(config.ConfigError) as caught:
            settings.connection_string()
        message = str(caught.exception)
        self.assertIn("BPC_SQL_USERNAME", message)
        self.assertIn("BPC_SQL_PASSWORD", message)

    def test_connection_string_without_credentials_is_explicitly_empty(self):
        text = config.load_settings().connection_string(require_credentials=False)
        self.assertIn("UID={}", text)
        self.assertIn("PWD={}", text)

    def test_connection_string_uses_environment_values(self):
        os.environ["BPC_SQL_SERVER"] = "db-host"
        os.environ["BPC_SQL_DATABASE"] = "TestDb"
        os.environ["BPC_SQL_USERNAME"] = "workload_user"
        os.environ["BPC_SQL_PASSWORD"] = "plain-value"
        text = config.load_settings().connection_string()
        self.assertIn("SERVER=db-host", text)
        self.assertIn("DATABASE=TestDb", text)
        self.assertIn("UID=workload_user", text)
        self.assertIn("PWD=plain-value", text)

    def test_special_characters_are_quoted(self):
        settings = config.Settings(
            server="host", database="db", username="user", password="a;b}c"
        )
        text = settings.connection_string()
        self.assertIn("PWD={a;b}}c}", text)

    def test_windows_auth_uses_trusted_connection_without_credentials(self):
        settings = config.Settings(
            server="host", database="RNDB", auth_mode="windows"
        )
        text = settings.connection_string()
        self.assertIn("Trusted_Connection=yes", text)
        self.assertNotIn("UID=", text)
        self.assertNotIn("PWD=", text)

    def test_encryption_and_trust_are_configurable(self):
        settings = config.Settings(
            server="host",
            database="RNDB",
            username="user",
            password="secret",
            encrypt=True,
            trust_certificate=False,
        )
        text = settings.connection_string()
        self.assertIn("Encrypt=yes", text)
        self.assertIn("TrustServerCertificate=no", text)

    def test_invalid_auth_mode_is_rejected(self):
        os.environ["BPC_SQL_AUTH_MODE"] = "kerberos"
        with self.assertRaises(config.ConfigError):
            config.load_settings()

    def test_repr_hides_the_password(self):
        settings = config.Settings(
            server="host", database="db", username="user", password="super-secret"
        )
        self.assertNotIn("super-secret", repr(settings))
        self.assertNotIn("super-secret", str(settings.describe()))

    def test_invalid_numeric_values(self):
        for value in ("0", "-5", "abc"):
            os.environ["BPC_SQL_CONNECT_TIMEOUT_SECONDS"] = value
            with self.assertRaises(config.ConfigError):
                config.load_settings()

    def test_invalid_boolean(self):
        os.environ["BPC_SQL_TRUST_SERVER_CERTIFICATE"] = "sometimes"
        with self.assertRaises(config.ConfigError):
            config.load_settings()

    def test_live_interval_defaults_to_five_seconds(self):
        self.assertEqual(config.load_settings().live_interval_seconds, 5.0)

    def test_live_interval_is_configurable(self):
        os.environ["BPC_LIVE_INTERVAL_SECONDS"] = "7.5"
        self.assertEqual(config.load_settings().live_interval_seconds, 7.5)

    def test_invalid_live_interval_is_rejected(self):
        for value in ("0", "-1", "abc", "nan", "inf"):
            os.environ["BPC_LIVE_INTERVAL_SECONDS"] = value
            with self.assertRaises(config.ConfigError):
                config.load_settings()
            os.environ.pop("BPC_LIVE_INTERVAL_SECONDS", None)

    def test_invalid_live_publisher(self):
        os.environ["BPC_LIVE_PUBLISHER"] = "redis"
        with self.assertRaises(config.ConfigError):
            config.load_settings()

    def test_dotenv_is_loaded_but_environment_wins(self):
        with tempfile.TemporaryDirectory() as folder:
            env_file = Path(folder) / ".env"
            env_file.write_text(
                "BPC_SQL_SERVER=from-dotenv\nBPC_SQL_DATABASE=dotenv-db\n",
                encoding="utf-8",
            )
            os.environ["BPC_SQL_SERVER"] = "from-environment"
            settings = config.load_settings(env_file=env_file)
            self.assertEqual(settings.server, "from-environment")
            self.assertEqual(settings.database, "dotenv-db")

    def test_legacy_attribute_access(self):
        os.environ["BPC_SQL_SERVER"] = "legacy-host"
        self.assertEqual(config.SERVER, "legacy-host")
        with self.assertRaises(AttributeError):
            config.does_not_exist
