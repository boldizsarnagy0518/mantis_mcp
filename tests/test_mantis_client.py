from __future__ import annotations

import io
import json
import socket
import sys
import unittest
import urllib.error
from email.message import Message
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mantis_mcp.config import MantisConfig
from mantis_mcp.mantis_client import (
    MantisAuthError,
    MantisClient,
    MantisRestUnavailableError,
    MantisTimeoutError,
    MantisValidationError,
    MantisWritesDisabledError,
)


def config() -> MantisConfig:
    return MantisConfig(
        base_url="https://example.test/mantis",
        auth_mode="token",
        api_token="secret-token",
        page_size_max=25,
        timeout_seconds=5,
    )


def session_config() -> MantisConfig:
    return MantisConfig(
        base_url="https://example.test/mantis",
        auth_mode="session",
        username="alice",
        password="wonderland",
        page_size_max=25,
        timeout_seconds=5,
    )


def write_config() -> MantisConfig:
    return MantisConfig(
        base_url="https://example.test/mantis",
        auth_mode="token",
        api_token="secret-token",
        page_size_max=25,
        enable_writes=True,
        timeout_seconds=5,
    )


class FakeResponse:
    def __init__(
        self,
        body: Any,
        content_type: str = "application/json",
        url: str = "https://example.test/mantis/api/rest/users/me",
    ) -> None:
        if isinstance(body, bytes):
            self.body = body
        elif isinstance(body, str):
            self.body = body.encode("utf-8")
        else:
            self.body = json.dumps(body).encode("utf-8")
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self.url = url

    def read(self) -> bytes:
        return self.body

    def geturl(self) -> str:
        return self.url

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


class FakeOpener:
    def __init__(self, response: Any) -> None:
        self.responses = response if isinstance(response, list) else [response]
        self.requests: list[Any] = []
        self.timeouts: list[float] = []

    def open(self, request: Any, timeout: float) -> FakeResponse:
        self.requests.append(request)
        self.timeouts.append(timeout)
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


class MantisClientTests(unittest.TestCase):
    def test_build_url_filters_empty_query_values(self) -> None:
        client = MantisClient(config())

        url = client._build_url(
            "/api/rest/issues",
            {"filter_id": "assigned", "empty": None, "page": 2},
        )

        self.assertEqual(
            url,
            "https://example.test/mantis/api/rest/issues?filter_id=assigned&page=2",
        )

    def test_auth_header_and_timeout_are_used(self) -> None:
        opener = FakeOpener(FakeResponse({"user": {"id": 1}}))
        client = MantisClient(config(), opener=opener)

        result = client.get_current_user()

        self.assertEqual(result, {"user": {"id": 1}})
        self.assertEqual(opener.requests[0].get_header("Authorization"), "secret-token")
        self.assertEqual(opener.requests[0].get_header("Accept"), "application/json")
        self.assertEqual(opener.timeouts[0], 5)

    def test_list_issues_caps_page_size(self) -> None:
        opener = FakeOpener(FakeResponse({"issues": []}))
        client = MantisClient(config(), opener=opener)

        client.list_issues(filter_id="reported", page=3, page_size=500, view="all")

        self.assertEqual(
            opener.requests[0].full_url,
            "https://example.test/mantis/api/rest/index.php/issues?page=3&page_size=25&filter_id=reported",
        )

    def test_default_list_issues_returns_only_important_non_closed_statuses(self) -> None:
        opener = FakeOpener(
            FakeResponse(
                {
                    "issues": [
                        issue(1, 80, "resolved", "megoldva"),
                        issue(2, 50, "assigned", "hozzarendelve"),
                        issue(3, 90, "closed", "lezarva"),
                        issue(4, 20, "feedback", "visszajelzes"),
                        issue(5, 10, "new", "uj"),
                    ]
                }
            )
        )
        client = MantisClient(config(), opener=opener)

        result = client.list_issues(page_size=10)

        self.assertEqual([item["id"] for item in result["issues"]], [2, 4])
        self.assertEqual(result["mcp_filter"]["view"], "important")

    def test_actionable_view_keeps_all_non_closed_statuses(self) -> None:
        opener = FakeOpener(
            FakeResponse(
                {
                    "issues": [
                        issue(1, 80, "resolved", "megoldva"),
                        issue(2, 50, "assigned", "hozzarendelve"),
                        issue(3, 10, "new", "uj"),
                    ]
                }
            )
        )
        client = MantisClient(config(), opener=opener)

        result = client.list_issues(page_size=10, view="actionable")

        self.assertEqual([item["id"] for item in result["issues"]], [2, 3])

    def test_all_view_keeps_resolved_and_closed_statuses(self) -> None:
        opener = FakeOpener(
            FakeResponse(
                {
                    "issues": [
                        issue(1, 80, "resolved", "megoldva"),
                        issue(2, 90, "closed", "lezarva"),
                    ]
                }
            )
        )
        client = MantisClient(config(), opener=opener)

        result = client.list_issues(page_size=10, view="all")

        self.assertEqual([item["id"] for item in result["issues"]], [1, 2])
        self.assertNotIn("mcp_filter", result)

    def test_assigned_to_me_filters_by_current_user(self) -> None:
        opener = FakeOpener(
            [
                FakeResponse({"id": 338, "name": "me"}),
                FakeResponse(
                    {
                        "issues": [
                            issue(1, 50, "assigned", "hozzarendelve", handler_id=338),
                            issue(2, 50, "assigned", "hozzarendelve", handler_id=999),
                        ]
                    }
                ),
            ]
        )
        client = MantisClient(config(), opener=opener)

        result = client.list_issues(page_size=10, assigned_to_me=True)

        self.assertEqual([item["id"] for item in result["issues"]], [1])

    def test_invalid_pagination_raises_validation_error(self) -> None:
        client = MantisClient(config())

        with self.assertRaises(MantisValidationError):
            client.list_issues(page=0)

        with self.assertRaises(MantisValidationError):
            client.list_issues(project_id=0)

    def test_attachment_binary_payloads_are_removed(self) -> None:
        opener = FakeOpener(
            FakeResponse(
                {
                    "issue": {
                        "id": 123,
                        "description": "keep me",
                        "attachments": [
                            {
                                "id": 7,
                                "filename": "secret.txt",
                                "content_type": "text/plain",
                                "content": "secret",
                            }
                        ],
                    }
                }
            )
        )
        client = MantisClient(config(), opener=opener)

        result = client.get_issue(123)

        attachment = result["issue"]["attachments"][0]
        self.assertEqual(result["issue"]["description"], "keep me")
        self.assertEqual(attachment["filename"], "secret.txt")
        self.assertEqual(attachment["content_type"], "text/plain")
        self.assertTrue(attachment["content_omitted"])
        self.assertNotIn("content", attachment)

    def test_401_maps_to_auth_error(self) -> None:
        opener = FakeOpener(http_error(401, {"message": "bad token"}))
        client = MantisClient(config(), opener=opener)

        with self.assertRaises(MantisAuthError) as ctx:
            client.get_current_user()

        self.assertEqual(ctx.exception.to_dict()["code"], "authentication_failed")
        self.assertEqual(ctx.exception.status_code, 401)

    def test_html_404_maps_to_rest_unavailable(self) -> None:
        opener = FakeOpener(http_error(404, "<html>missing</html>", "text/html"))
        client = MantisClient(config(), opener=opener)

        with self.assertRaises(MantisRestUnavailableError):
            client.get_current_user()

    def test_timeout_maps_to_timeout_error(self) -> None:
        opener = FakeOpener(urllib.error.URLError(socket.timeout("timed out")))
        client = MantisClient(config(), opener=opener)

        with self.assertRaises(MantisTimeoutError):
            client.get_current_user()

    def test_write_tools_are_disabled_without_explicit_flag(self) -> None:
        client = MantisClient(config())

        with self.assertRaises(MantisWritesDisabledError):
            client.add_issue_comment(123, "hello")

        with self.assertRaises(MantisWritesDisabledError):
            client.create_issue(
                summary="hello",
                description="body",
                project_id=107,
                category_name="tartalom",
            )

    def test_get_config_options_uses_repeated_option_query(self) -> None:
        opener = FakeOpener(FakeResponse({"configs": []}))
        client = MantisClient(config(), opener=opener)

        client.get_config_options(["status_enum_string", "status_enum_workflow"])

        self.assertEqual(
            opener.requests[0].full_url,
            "https://example.test/mantis/api/rest/index.php/config?option=status_enum_string&option=status_enum_workflow",
        )

    def test_add_issue_comment_posts_note_payload(self) -> None:
        opener = FakeOpener(FakeResponse({"note": {"id": 9}}))
        client = MantisClient(write_config(), opener=opener)

        result = client.add_issue_comment(123, "hello", private=True)

        self.assertEqual(result, {"note": {"id": 9}})
        self.assertEqual(opener.requests[0].get_method(), "POST")
        self.assertEqual(
            opener.requests[0].full_url,
            "https://example.test/mantis/api/rest/index.php/issues/123/notes",
        )
        self.assertEqual(opener.requests[0].get_header("Content-type"), "application/json")
        self.assertEqual(
            json.loads(opener.requests[0].data.decode("utf-8")),
            {"text": "hello", "view_state": {"name": "private"}},
        )

    def test_create_issue_posts_required_payload_and_optional_handler(self) -> None:
        opener = FakeOpener(FakeResponse({"issue": {"id": 321}}))
        client = MantisClient(write_config(), opener=opener)

        result = client.create_issue(
            summary="New issue",
            description="Issue body",
            project_id=107,
            category_name="tartalom",
            handler_name="example.user",
            priority_name="normal",
            severity_name="minor",
            private=True,
        )

        self.assertEqual(result, {"issue": {"id": 321}})
        self.assertEqual(opener.requests[0].get_method(), "POST")
        self.assertEqual(
            opener.requests[0].full_url,
            "https://example.test/mantis/api/rest/index.php/issues",
        )
        self.assertEqual(
            json.loads(opener.requests[0].data.decode("utf-8")),
            {
                "summary": "New issue",
                "description": "Issue body",
                "project": {"id": 107},
                "category": {"name": "tartalom"},
                "handler": {"name": "example.user"},
                "priority": {"name": "normal"},
                "severity": {"name": "minor"},
                "view_state": {"name": "private"},
            },
        )

    def test_create_issue_requires_project_and_category(self) -> None:
        client = MantisClient(write_config())

        with self.assertRaises(MantisValidationError):
            client.create_issue(
                summary="New issue",
                description="Issue body",
                project_id=107,
            )

    def test_assign_issue_patches_handler_by_name(self) -> None:
        opener = FakeOpener(FakeResponse({"issues": [{"id": 123}]}))
        client = MantisClient(write_config(), opener=opener)

        client.assign_issue(123, assignee_name="xy")

        self.assertEqual(opener.requests[0].get_method(), "PATCH")
        self.assertEqual(
            opener.requests[0].full_url,
            "https://example.test/mantis/api/rest/index.php/issues/123",
        )
        self.assertEqual(
            json.loads(opener.requests[0].data.decode("utf-8")),
            {"handler": {"name": "xy"}},
        )

    def test_change_issue_status_patches_status_and_resolution_by_id(self) -> None:
        opener = FakeOpener(FakeResponse({"issues": [{"id": 123}]}))
        client = MantisClient(write_config(), opener=opener)

        client.change_issue_status(123, status_id=50, resolution_id=20)

        self.assertEqual(opener.requests[0].get_method(), "PATCH")
        self.assertEqual(
            json.loads(opener.requests[0].data.decode("utf-8")),
            {"status": {"id": 50}, "resolution": {"id": 20}},
        )

    def test_close_issue_sets_closed_status_and_fixed_resolution(self) -> None:
        opener = FakeOpener(FakeResponse({"issues": [{"id": 123}]}))
        client = MantisClient(write_config(), opener=opener)

        client.close_issue(123)

        self.assertEqual(opener.requests[0].get_method(), "PATCH")
        self.assertEqual(
            json.loads(opener.requests[0].data.decode("utf-8")),
            {"status": {"name": "closed"}, "resolution": {"name": "fixed"}},
        )

    def test_session_auth_performs_two_step_login_and_uses_cookie_request(self) -> None:
        opener = FakeOpener(
            [
                FakeResponse(
                    """
                    <form action="/mantis/login_password_page.php" method="post">
                      <input type="hidden" name="return" value="index.php">
                      <input type="text" name="username">
                    </form>
                    """,
                    content_type="text/html",
                    url="https://example.test/mantis/login_page.php",
                ),
                FakeResponse(
                    """
                    <form action="/mantis/login.php" method="post">
                      <input type="hidden" name="username" value="alice">
                      <input type="password" name="password">
                    </form>
                    """,
                    content_type="text/html",
                    url="https://example.test/mantis/login_password_page.php",
                ),
                FakeResponse(
                    "<html>logged in</html>",
                    content_type="text/html",
                    url="https://example.test/mantis/my_view_page.php",
                ),
                FakeResponse({"user": {"name": "alice"}}),
                FakeResponse({"projects": []}),
            ]
        )
        client = MantisClient(session_config(), opener=opener)

        result = client.list_projects()

        self.assertEqual(result, {"projects": []})
        self.assertEqual(opener.requests[0].full_url, "https://example.test/mantis/login_page.php")
        self.assertEqual(opener.requests[1].full_url, "https://example.test/mantis/login_password_page.php")
        self.assertEqual(opener.requests[2].full_url, "https://example.test/mantis/login.php")
        self.assertEqual(opener.requests[3].full_url, "https://example.test/mantis/api/rest/index.php/users/me")
        self.assertEqual(opener.requests[4].full_url, "https://example.test/mantis/api/rest/index.php/projects/")
        self.assertIsNone(opener.requests[4].get_header("Authorization"))


def http_error(status: int, body: Any, content_type: str = "application/json") -> urllib.error.HTTPError:
    headers = Message()
    headers["Content-Type"] = content_type
    if isinstance(body, str):
        raw = body.encode("utf-8")
    else:
        raw = json.dumps(body).encode("utf-8")
    return urllib.error.HTTPError(
        "https://example.test/mantis/api/rest/users/me",
        status,
        "error",
        headers,
        io.BytesIO(raw),
    )


def issue(
    issue_id: int,
    status_id: int,
    status_name: str,
    status_label: str,
    *,
    handler_id: int = 338,
) -> dict[str, Any]:
    return {
        "id": issue_id,
        "summary": f"Issue {issue_id}",
        "handler": {"id": handler_id, "name": f"user-{handler_id}"},
        "status": {
            "id": status_id,
            "name": status_name,
            "label": status_label,
        },
    }


if __name__ == "__main__":
    unittest.main()
