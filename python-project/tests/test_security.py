"""Secrets must never reach source files, logs, CSVs or manifests."""
import os
import unittest
from pathlib import Path
from unittest import mock

import config

PROJECT_DIR = Path(__file__).resolve().parent.parent


class SanitizeErrorTests(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ, {}, clear=False)
        self._env.start()
        os.environ["BPC_SQL_PASSWORD"] = "known-secret-value"

    def tearDown(self):
        self._env.stop()

    def test_masks_connection_string_fields(self):
        text = config.sanitize_error(
            "Login failed;PWD=known-secret-value;UID=workload_user;SERVER=host"
        )
        self.assertNotIn("known-secret-value", text)
        self.assertNotIn("workload_user", text)
        self.assertIn("PWD=***", text)
        self.assertIn("UID=***", text)

    def test_masks_configured_password_anywhere(self):
        text = config.sanitize_error("driver said known-secret-value is wrong")
        self.assertNotIn("known-secret-value", text)
        self.assertIn("***", text)

    def test_masks_url_credentials(self):
        text = config.sanitize_error("failed https://user:pw@example.test/api")
        self.assertNotIn("pw@", text)
        self.assertIn("***", text)

    def test_collapses_whitespace_and_truncates(self):
        text = config.sanitize_error("line one\n\nline two", limit=40)
        self.assertNotIn("\n", text)
        self.assertLessEqual(len(text), 40)

    def test_none_is_empty(self):
        self.assertEqual(config.sanitize_error(None), "")


class RepositoryHygieneTests(unittest.TestCase):
    def test_gitignore_covers_secrets_and_outputs(self):
        text = (PROJECT_DIR / ".gitignore").read_text(encoding="utf-8")
        entries = {line.strip() for line in text.splitlines()}
        for required in (".env", "!.env.example", "results/", "__pycache__/"):
            self.assertIn(required, entries)

    def test_env_example_contains_placeholders_only(self):
        text = (PROJECT_DIR / ".env.example").read_text(encoding="utf-8")
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, _, value = stripped.partition("=")
            if "PASSWORD" in key.upper():
                self.assertEqual(value, "YOUR_TEST_PASSWORD")
            if "USERNAME" in key.upper():
                self.assertEqual(value, "YOUR_TEST_USER")

    def test_source_files_contain_no_hardcoded_sa_login(self):
        offenders = []
        for path in PROJECT_DIR.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "PASSWORD =" in text or 'USERNAME = "sa"' in text:
                offenders.append(path.name)
        self.assertEqual(offenders, [])
