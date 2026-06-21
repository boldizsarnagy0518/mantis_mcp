from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mantis_mcp.config import ConfigError, MantisConfig


class ConfigTests(unittest.TestCase):
    def test_loads_required_values_from_mapping(self) -> None:
        config = MantisConfig.from_env(
            env_file=None,
            environ={
                "MANTIS_BASE_URL": "https://example.test/mantis/",
                "MANTIS_AUTH_MODE": "token",
                "MANTIS_API_TOKEN": "token",
                "MANTIS_PAGE_SIZE_MAX": "10",
            },
        )

        self.assertEqual(config.base_url, "https://example.test/mantis")
        self.assertEqual(config.auth_mode, "token")
        self.assertEqual(config.api_token, "token")
        self.assertEqual(config.page_size_max, 10)
        self.assertFalse(config.enable_writes)
        self.assertEqual(config.rest_path_prefix, "/api/rest/index.php")
        self.assertEqual(config.default_issue_view, "important")
        self.assertIn(80, config.excluded_status_ids)
        self.assertIn("resolved", config.excluded_status_names)
        self.assertIn(50, config.important_status_ids)
        self.assertIn("assigned", config.important_status_names)
        self.assertEqual(config.auth_header_value, "token")

    def test_auth_header_prefix_is_optional(self) -> None:
        config = MantisConfig.from_env(
            env_file=None,
            environ={
                "MANTIS_BASE_URL": "https://example.test/mantis",
                "MANTIS_API_TOKEN": "token",
                "MANTIS_AUTH_HEADER_PREFIX": "Bearer",
            },
        )

        self.assertEqual(config.auth_header_value, "Bearer token")

    def test_missing_token_is_configuration_error(self) -> None:
        with self.assertRaises(ConfigError):
            MantisConfig.from_env(
                env_file=None,
                environ={"MANTIS_BASE_URL": "https://example.test/mantis"},
            )

    def test_session_mode_uses_username_and_password(self) -> None:
        config = MantisConfig.from_env(
            env_file=None,
            environ={
                "MANTIS_BASE_URL": "https://example.test/mantis",
                "MANTIS_AUTH_MODE": "session",
                "MANTIS_USERNAME": "alice",
                "MANTIS_PASSWORD": "secret",
                "MANTIS_ENABLE_WRITES": "true",
                "MANTIS_REST_PATH_PREFIX": "api/rest",
                "MANTIS_DEFAULT_ISSUE_VIEW": "actionable",
                "MANTIS_EXCLUDED_STATUS_IDS": "80,90",
                "MANTIS_IMPORTANT_STATUS_NAMES": "assigned,feedback",
            },
        )

        self.assertEqual(config.auth_mode, "session")
        self.assertEqual(config.username, "alice")
        self.assertEqual(config.password, "secret")
        self.assertTrue(config.enable_writes)
        self.assertEqual(config.rest_path_prefix, "/api/rest")
        self.assertEqual(config.default_issue_view, "actionable")
        self.assertEqual(config.excluded_status_ids, frozenset({80, 90}))
        self.assertEqual(config.important_status_names, frozenset({"assigned", "feedback"}))
        self.assertEqual(config.session_login_path, "/login_page.php")

    def test_rejects_unknown_default_issue_view(self) -> None:
        with self.assertRaises(ConfigError):
            MantisConfig.from_env(
                env_file=None,
                environ={
                    "MANTIS_BASE_URL": "https://example.test/mantis",
                    "MANTIS_API_TOKEN": "token",
                    "MANTIS_DEFAULT_ISSUE_VIEW": "weird",
                },
            )

    def test_session_mode_requires_password(self) -> None:
        with self.assertRaises(ConfigError):
            MantisConfig.from_env(
                env_file=None,
                environ={
                    "MANTIS_BASE_URL": "https://example.test/mantis",
                    "MANTIS_AUTH_MODE": "session",
                    "MANTIS_USERNAME": "alice",
                },
            )


if __name__ == "__main__":
    unittest.main()
