"""Small MantisBT REST client."""

from __future__ import annotations

import json
import http.cookiejar
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, Mapping

from .config import MantisConfig


class MantisError(Exception):
    """Base error for normalized MantisBT failures."""

    code = "mantis_error"

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        details: Any | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
        }
        if self.status_code is not None:
            payload["status_code"] = self.status_code
        if self.details is not None:
            payload["details"] = self.details
        return payload


class MantisAuthError(MantisError):
    code = "authentication_failed"


class MantisPermissionError(MantisError):
    code = "permission_denied"


class MantisNotFoundError(MantisError):
    code = "not_found"


class MantisRestUnavailableError(MantisError):
    code = "rest_api_unavailable"


class MantisTimeoutError(MantisError):
    code = "timeout"


class MantisValidationError(MantisError):
    code = "validation_error"


class MantisWritesDisabledError(MantisError):
    code = "writes_disabled"


_ATTACHMENT_COLLECTION_KEYS = {"attachments", "files"}
_ATTACHMENT_BINARY_KEYS = {"base64", "bytes", "content", "data", "file", "payload"}


@dataclass(frozen=True)
class RequestQuery:
    """Normalized issue-list query parameters."""

    filter_id: str | None = None
    project_id: int | None = None
    page: int = 1
    page_size: int | None = None
    view: str = "important"


@dataclass(frozen=True)
class FormInput:
    name: str
    value: str
    input_type: str
    checked: bool = False


@dataclass(frozen=True)
class HtmlForm:
    action: str
    method: str
    inputs: tuple[FormInput, ...]


class _LoginFormParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.forms: list[HtmlForm] = []
        self._current_action = ""
        self._current_method = "GET"
        self._current_inputs: list[FormInput] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = {
            key.lower(): value or ""
            for key, value in attrs
        }
        if tag.lower() == "form":
            self._current_action = attrs_dict.get("action", "")
            self._current_method = attrs_dict.get("method", "GET").upper() or "GET"
            self._current_inputs = []
            return

        if tag.lower() != "input" or self._current_inputs is None:
            return

        name = attrs_dict.get("name", "")
        if not name:
            return
        self._current_inputs.append(
            FormInput(
                name=name,
                value=attrs_dict.get("value", ""),
                input_type=attrs_dict.get("type", "text").lower() or "text",
                checked="checked" in attrs_dict,
            )
        )

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "form" or self._current_inputs is None:
            return
        self.forms.append(
            HtmlForm(
                action=self._current_action,
                method=self._current_method,
                inputs=tuple(self._current_inputs),
            )
        )
        self._current_action = ""
        self._current_method = "GET"
        self._current_inputs = None


class MantisClient:
    """Small wrapper around the MantisBT REST API."""

    def __init__(
        self,
        config: MantisConfig,
        opener: urllib.request.OpenerDirector | None = None,
    ) -> None:
        self.config = config
        self._cookie_jar = http.cookiejar.CookieJar()
        if opener is None and self.config.auth_mode == "session":
            self._opener = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(self._cookie_jar)
            )
        else:
            self._opener = opener or urllib.request.build_opener()
        self._session_authenticated = False

    def get_current_user(self) -> Any:
        return self._get(self._api_path("/users/me"))

    def list_projects(self) -> Any:
        return self._get(self._api_path("/projects/"))

    def list_filters(self) -> Any:
        return self._get(self._api_path("/filters"))

    def get_config_options(
        self,
        options: list[str],
        *,
        project_id: int | None = None,
        user_id: int | None = None,
    ) -> Any:
        cleaned_options = [option.strip() for option in options if option.strip()]
        if not cleaned_options:
            raise MantisValidationError("At least one config option is required")

        query: dict[str, Any] = {"option": cleaned_options}
        if project_id is not None:
            if project_id < 1:
                raise MantisValidationError("project_id must be greater than zero")
            query["project_id"] = project_id
        if user_id is not None:
            if user_id < 1:
                raise MantisValidationError("user_id must be greater than zero")
            query["user_id"] = user_id
        return self._get(self._api_path("/config"), query=query)

    def list_issues(
        self,
        *,
        filter_id: str | None = None,
        project_id: int | None = None,
        page: int = 1,
        page_size: int | None = None,
        view: str | None = None,
        assigned_to_me: bool = False,
    ) -> Any:
        normalized_view = (view or self.config.default_issue_view).strip().lower()
        if normalized_view not in {"important", "actionable", "all"}:
            raise MantisValidationError("view must be important, actionable, or all")
        query = self._issue_query(
            RequestQuery(
                filter_id=filter_id,
                project_id=project_id,
                page=page,
                page_size=page_size,
                view=normalized_view,
            )
        )
        current_user_id = None
        if assigned_to_me:
            current_user_id = _user_id(self.get_current_user())

        if normalized_view == "all" and not assigned_to_me:
            return self._strip_attachment_payloads(
                self._get(self._api_path("/issues"), query=query)
            )

        return self._strip_attachment_payloads(
            self._list_filtered_issues(
                query,
                view=normalized_view,
                assigned_to_user_id=current_user_id,
            )
        )

    def get_issue(self, issue_id: int) -> Any:
        if issue_id < 1:
            raise MantisValidationError("issue_id must be greater than zero")
        return self._strip_attachment_payloads(
            self._get(self._api_path(f"/issues/{issue_id}"))
        )

    def create_issue(
        self,
        *,
        summary: str,
        description: str,
        project_name: str | None = None,
        project_id: int | None = None,
        category_name: str | None = None,
        category_id: int | None = None,
        handler_name: str | None = None,
        handler_id: int | None = None,
        priority_name: str | None = None,
        priority_id: int | None = None,
        severity_name: str | None = None,
        severity_id: int | None = None,
        reproducibility_name: str | None = None,
        reproducibility_id: int | None = None,
        additional_information: str | None = None,
        steps_to_reproduce: str | None = None,
        private: bool = False,
    ) -> Any:
        self._require_writes_enabled()
        summary = summary.strip()
        description = description.strip()
        if not summary:
            raise MantisValidationError("summary must not be empty")
        if not description:
            raise MantisValidationError("description must not be empty")

        payload: dict[str, Any] = {
            "summary": summary,
            "description": description,
            "project": _object_ref("project", name=project_name, object_id=project_id),
            "category": _object_ref("category", name=category_name, object_id=category_id),
        }

        if handler_name or handler_id is not None:
            payload["handler"] = _account_ref(
                "handler",
                name=handler_name,
                account_id=handler_id,
            )
        if priority_name or priority_id is not None:
            payload["priority"] = _enum_ref(
                "priority",
                name=priority_name,
                enum_id=priority_id,
            )
        if severity_name or severity_id is not None:
            payload["severity"] = _enum_ref(
                "severity",
                name=severity_name,
                enum_id=severity_id,
            )
        if reproducibility_name or reproducibility_id is not None:
            payload["reproducibility"] = _enum_ref(
                "reproducibility",
                name=reproducibility_name,
                enum_id=reproducibility_id,
            )
        if additional_information:
            payload["additional_information"] = additional_information.strip()
        if steps_to_reproduce:
            payload["steps_to_reproduce"] = steps_to_reproduce.strip()
        if private:
            payload["view_state"] = {"name": "private"}

        return self._strip_attachment_payloads(
            self._post(self._api_path("/issues"), body=payload)
        )

    def add_issue_comment(
        self,
        issue_id: int,
        text: str,
        *,
        private: bool = False,
    ) -> Any:
        self._require_writes_enabled()
        self._validate_issue_id(issue_id)
        text = text.strip()
        if not text:
            raise MantisValidationError("comment text must not be empty")

        payload: dict[str, Any] = {"text": text}
        if private:
            payload["view_state"] = {"name": "private"}
        return self._strip_attachment_payloads(
            self._post(self._api_path(f"/issues/{issue_id}/notes"), body=payload)
        )

    def assign_issue(
        self,
        issue_id: int,
        *,
        assignee_name: str | None = None,
        assignee_id: int | None = None,
    ) -> Any:
        self._require_writes_enabled()
        self._validate_issue_id(issue_id)
        handler = _account_ref("assignee", name=assignee_name, account_id=assignee_id)
        return self._strip_attachment_payloads(
            self._patch(self._api_path(f"/issues/{issue_id}"), body={"handler": handler})
        )

    def change_issue_status(
        self,
        issue_id: int,
        *,
        status_name: str | None = None,
        status_id: int | None = None,
        resolution_name: str | None = None,
        resolution_id: int | None = None,
    ) -> Any:
        self._require_writes_enabled()
        self._validate_issue_id(issue_id)
        status = _enum_ref("status", name=status_name, enum_id=status_id)
        payload: dict[str, Any] = {"status": status}
        if resolution_name or resolution_id is not None:
            payload["resolution"] = _enum_ref(
                "resolution",
                name=resolution_name,
                enum_id=resolution_id,
            )
        return self._strip_attachment_payloads(
            self._patch(self._api_path(f"/issues/{issue_id}"), body=payload)
        )

    def close_issue(
        self,
        issue_id: int,
        *,
        resolution_name: str | None = "fixed",
        resolution_id: int | None = None,
    ) -> Any:
        return self.change_issue_status(
            issue_id,
            status_name="closed",
            resolution_name=resolution_name,
            resolution_id=resolution_id,
        )

    def _api_path(self, path: str) -> str:
        suffix = path if path.startswith("/") else f"/{path}"
        return f"{self.config.rest_path_prefix}{suffix}"

    def _list_filtered_issues(
        self,
        query: dict[str, Any],
        *,
        view: str,
        assigned_to_user_id: int | None,
    ) -> Any:
        target_size = int(query["page_size"])
        start_page = int(query["page"])
        collected: list[Any] = []
        last_payload: Any = {"issues": []}

        for offset in range(self.config.issue_scan_pages):
            request_query = dict(query)
            request_query["page"] = start_page + offset
            payload = self._get(self._api_path("/issues"), query=request_query)
            last_payload = payload
            issues = payload.get("issues", []) if isinstance(payload, dict) else []
            if not issues:
                break

            for issue in issues:
                if not isinstance(issue, dict):
                    continue
                if not _issue_matches_view(issue, self.config, view=view):
                    continue
                if assigned_to_user_id is not None and _handler_id(issue) != assigned_to_user_id:
                    continue
                collected.append(issue)
                if len(collected) >= target_size:
                    break
            if len(collected) >= target_size:
                break
            if len(issues) < int(request_query["page_size"]):
                break

        if isinstance(last_payload, dict):
            result = dict(last_payload)
            result["issues"] = collected
        else:
            result = {"issues": collected}
        result["mcp_filter"] = {
            "view": view,
            "assigned_to_me": assigned_to_user_id is not None,
            "excluded_statuses": sorted(self.config.excluded_status_names),
            "important_statuses": sorted(self.config.important_status_names),
            "scan_pages": self.config.issue_scan_pages,
        }
        return result

    def _issue_query(self, query: RequestQuery) -> dict[str, Any]:
        if query.page < 1:
            raise MantisValidationError("page must be greater than zero")

        page_size = query.page_size
        if page_size is None:
            page_size = self.config.page_size_max
        if page_size < 1:
            raise MantisValidationError("page_size must be greater than zero")

        page_size = min(page_size, self.config.page_size_max)

        values: dict[str, Any] = {
            "page": query.page,
            "page_size": page_size,
        }
        if query.filter_id:
            values["filter_id"] = query.filter_id
        if query.project_id is not None:
            if query.project_id < 1:
                raise MantisValidationError("project_id must be greater than zero")
            values["project_id"] = query.project_id
        return values

    def _get(self, path: str, *, query: Mapping[str, Any] | None = None) -> Any:
        return self._request("GET", path, query=query)

    def _post(self, path: str, *, body: Mapping[str, Any]) -> Any:
        return self._request("POST", path, body=body)

    def _patch(self, path: str, *, body: Mapping[str, Any]) -> Any:
        return self._request("PATCH", path, body=body)

    def _request(
        self,
        method: str,
        path: str,
        *,
        query: Mapping[str, Any] | None = None,
        body: Mapping[str, Any] | None = None,
        ensure_auth: bool = True,
        retry_session: bool = True,
    ) -> Any:
        if ensure_auth and self.config.auth_mode == "session":
            self._ensure_session_authenticated()

        url = self._build_url(path, query)
        request_body = None
        headers = self._headers()
        if body is not None:
            request_body = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            url,
            data=request_body,
            method=method,
            headers=headers,
        )

        try:
            with self._opener.open(request, timeout=self.config.timeout_seconds) as response:
                raw = response.read()
                if not raw:
                    return None
                return self._decode_json(raw, response.headers.get("Content-Type", ""), url)
        except urllib.error.HTTPError as exc:
            error = self._http_error(exc)
            if (
                retry_session
                and self.config.auth_mode == "session"
                and exc.code in {401, 403}
            ):
                self._session_authenticated = False
                self._ensure_session_authenticated()
                return self._request(
                    method,
                    path,
                    query=query,
                    body=body,
                    ensure_auth=False,
                    retry_session=False,
                )
            raise error from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, socket.timeout):
                raise MantisTimeoutError("Mantis REST request timed out") from exc
            raise MantisError(
                "Mantis REST request failed",
                details=str(reason or exc),
            ) from exc
        except (TimeoutError, socket.timeout) as exc:
            raise MantisTimeoutError("Mantis REST request timed out") from exc

    def _build_url(self, path: str, query: Mapping[str, Any] | None = None) -> str:
        normalized_path = path if path.startswith("/") else f"/{path}"
        url = f"{self.config.base_url}{normalized_path}"
        if not query:
            return url

        filtered = {
            key: value
            for key, value in query.items()
            if value is not None and value != ""
        }
        if not filtered:
            return url
        return f"{url}?{urllib.parse.urlencode(filtered, doseq=True)}"

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "User-Agent": self.config.user_agent,
        }
        if self.config.auth_mode == "token":
            headers[self.config.auth_header_name] = self.config.auth_header_value
        return headers

    def _ensure_session_authenticated(self) -> None:
        if self._session_authenticated:
            return

        self._login_with_session()
        self._session_authenticated = True
        try:
            self._request(
                "GET",
                self._api_path("/users/me"),
                ensure_auth=False,
                retry_session=False,
            )
        except MantisError as exc:
            self._session_authenticated = False
            raise MantisAuthError(
                "Mantis web login failed or REST cookie authentication is unavailable",
                details=exc.to_dict(),
            ) from exc

    def _login_with_session(self) -> None:
        if not self.config.username or not self.config.password:
            raise MantisAuthError("Session auth requires a username and password")

        login_url = self._build_url(self.config.session_login_path)
        html, current_url = self._open_html("GET", login_url)
        first_form = _select_login_form(_parse_forms(html), require_password=False)
        if first_form is None:
            raise MantisAuthError("Could not find a Mantis login form")

        if _form_has_password(first_form):
            self._submit_form(
                current_url,
                first_form,
                username=self.config.username,
                password=self.config.password,
            )
            return

        html, current_url = self._submit_form(
            current_url,
            first_form,
            username=self.config.username,
        )
        password_form = _select_login_form(_parse_forms(html), require_password=True)
        if password_form is None:
            raise MantisAuthError("Could not find a Mantis password form")

        self._submit_form(
            current_url,
            password_form,
            username=self.config.username,
            password=self.config.password,
        )

    def _open_html(
        self,
        method: str,
        url: str,
        *,
        fields: Mapping[str, str] | None = None,
    ) -> tuple[str, str]:
        body = None
        headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "User-Agent": self.config.user_agent,
        }
        if fields is not None:
            body = urllib.parse.urlencode(fields).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"

        request = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with self._opener.open(request, timeout=self.config.timeout_seconds) as response:
                raw = response.read()
                charset = response.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace"), response.geturl()
        except urllib.error.HTTPError as exc:
            raise MantisAuthError(
                "Mantis web login request failed",
                status_code=exc.code,
                details=_json_or_text(exc.read().decode("utf-8", errors="replace")),
            ) from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, socket.timeout):
                raise MantisTimeoutError("Mantis web login request timed out") from exc
            raise MantisAuthError(
                "Mantis web login request failed",
                details=str(reason or exc),
            ) from exc
        except (TimeoutError, socket.timeout) as exc:
            raise MantisTimeoutError("Mantis web login request timed out") from exc

    def _submit_form(
        self,
        page_url: str,
        form: HtmlForm,
        *,
        username: str | None = None,
        password: str | None = None,
    ) -> tuple[str, str]:
        target_url = urllib.parse.urljoin(page_url, form.action or page_url)
        payload = _form_payload(form, username=username, password=password)
        method = "POST" if form.method == "POST" else "GET"
        if method == "GET":
            separator = "&" if urllib.parse.urlparse(target_url).query else "?"
            target_url = f"{target_url}{separator}{urllib.parse.urlencode(payload)}"
            return self._open_html(method, target_url)
        return self._open_html(method, target_url, fields=payload)

    def _decode_json(self, raw: bytes, content_type: str, url: str) -> Any:
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            if "api/rest" in url and "html" in content_type.lower():
                raise MantisRestUnavailableError(
                    "Mantis REST endpoint did not return JSON; the REST API may be disabled or unavailable"
                ) from exc
            raise MantisError("Mantis REST returned invalid JSON") from exc

    def _http_error(self, exc: urllib.error.HTTPError) -> MantisError:
        body = exc.read()
        text = body.decode("utf-8", errors="replace") if body else ""
        content_type = exc.headers.get("Content-Type", "") if exc.headers else ""
        details = _json_or_text(text)

        if exc.code == 401:
            return MantisAuthError(
                "Mantis REST authentication failed; check credentials",
                status_code=exc.code,
                details=details,
            )
        if exc.code == 403:
            return MantisPermissionError(
                "Mantis REST permission denied for this user",
                status_code=exc.code,
                details=details,
            )
        if exc.code == 404 and "html" in content_type.lower():
            return MantisRestUnavailableError(
                "Mantis REST endpoint was not found; check MANTIS_BASE_URL and REST API availability",
                status_code=exc.code,
                details=details,
            )
        if exc.code == 404:
            return MantisNotFoundError(
                "Mantis object or endpoint was not found",
                status_code=exc.code,
                details=details,
            )

        return MantisError(
            f"Mantis REST request failed with HTTP {exc.code}",
            status_code=exc.code,
            details=details,
        )

    def _strip_attachment_payloads(self, value: Any) -> Any:
        if isinstance(value, list):
            return [self._strip_attachment_payloads(item) for item in value]
        if not isinstance(value, dict):
            return value

        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_lower = str(key).lower()
            if key_lower in _ATTACHMENT_COLLECTION_KEYS and isinstance(item, list):
                sanitized[key] = [
                    _sanitize_attachment_dict(attachment)
                    for attachment in item
                ]
            else:
                sanitized[key] = self._strip_attachment_payloads(item)
        return sanitized

    def _require_writes_enabled(self) -> None:
        if not self.config.enable_writes:
            raise MantisWritesDisabledError(
                "Write tools are disabled. Set MANTIS_ENABLE_WRITES=true to enable them."
            )

    def _validate_issue_id(self, issue_id: int) -> None:
        if issue_id < 1:
            raise MantisValidationError("issue_id must be greater than zero")


def _sanitize_attachment_dict(value: Any) -> Any:
    if not isinstance(value, dict):
        return value

    sanitized: dict[str, Any] = {}
    omitted = False
    for key, item in value.items():
        if str(key).lower() in _ATTACHMENT_BINARY_KEYS:
            omitted = True
            continue
        sanitized[key] = item
    if omitted:
        sanitized["content_omitted"] = True
    return sanitized


def _json_or_text(text: str) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text[:1000]


def _issue_matches_view(issue: Mapping[str, Any], config: MantisConfig, *, view: str) -> bool:
    if view == "all":
        return True
    if _status_matches(
        issue,
        ids=config.excluded_status_ids,
        names=config.excluded_status_names,
    ):
        return False
    if view == "actionable":
        return True
    return _status_matches(
        issue,
        ids=config.important_status_ids,
        names=config.important_status_names,
    )


def _status_matches(
    issue: Mapping[str, Any],
    *,
    ids: frozenset[int],
    names: frozenset[str],
) -> bool:
    status = issue.get("status")
    if not isinstance(status, Mapping):
        return False

    status_id = status.get("id")
    if isinstance(status_id, int) and status_id in ids:
        return True

    for key in ("name", "label"):
        value = status.get(key)
        if isinstance(value, str) and value.strip().lower() in names:
            return True
    return False


def _handler_id(issue: Mapping[str, Any]) -> int | None:
    handler = issue.get("handler")
    if not isinstance(handler, Mapping):
        return None
    handler_id = handler.get("id")
    return handler_id if isinstance(handler_id, int) else None


def _user_id(value: Any) -> int | None:
    if isinstance(value, Mapping):
        user_id = value.get("id")
        if isinstance(user_id, int):
            return user_id
        user = value.get("user")
        if isinstance(user, Mapping):
            nested_id = user.get("id")
            if isinstance(nested_id, int):
                return nested_id
    return None


def _account_ref(
    field_name: str,
    *,
    name: str | None = None,
    account_id: int | None = None,
) -> dict[str, Any]:
    if account_id is not None:
        if account_id < 1:
            raise MantisValidationError(f"{field_name}_id must be greater than zero")
        return {"id": account_id}

    cleaned_name = (name or "").strip()
    if cleaned_name:
        return {"name": cleaned_name}

    raise MantisValidationError(
        f"Provide either {field_name}_name or {field_name}_id"
    )


def _object_ref(
    field_name: str,
    *,
    name: str | None = None,
    object_id: int | None = None,
) -> dict[str, Any]:
    if object_id is not None:
        if object_id < 1:
            raise MantisValidationError(f"{field_name}_id must be greater than zero")
        return {"id": object_id}

    cleaned_name = (name or "").strip()
    if cleaned_name:
        return {"name": cleaned_name}

    raise MantisValidationError(
        f"Provide either {field_name}_name or {field_name}_id"
    )


def _enum_ref(
    field_name: str,
    *,
    name: str | None = None,
    enum_id: int | None = None,
) -> dict[str, Any]:
    if enum_id is not None:
        if enum_id < 1:
            raise MantisValidationError(f"{field_name}_id must be greater than zero")
        return {"id": enum_id}

    cleaned_name = (name or "").strip()
    if cleaned_name:
        return {"name": cleaned_name}

    raise MantisValidationError(
        f"Provide either {field_name}_name or {field_name}_id"
    )


def _parse_forms(html: str) -> list[HtmlForm]:
    parser = _LoginFormParser()
    parser.feed(html)
    return parser.forms


def _select_login_form(forms: list[HtmlForm], *, require_password: bool) -> HtmlForm | None:
    candidates: list[tuple[int, HtmlForm]] = []
    for form in forms:
        if require_password and not _form_has_password(form):
            continue
        if not require_password and not _form_has_username(form):
            continue
        score = 0
        action = form.action.lower()
        if "login" in action:
            score += 10
        if _form_has_username(form):
            score += 5
        if _form_has_password(form):
            score += 5
        candidates.append((score, form))
    if not candidates:
        return None
    return sorted(candidates, key=lambda item: item[0], reverse=True)[0][1]


def _form_has_username(form: HtmlForm) -> bool:
    return any(_is_username_input(item) for item in form.inputs)


def _form_has_password(form: HtmlForm) -> bool:
    return any(_is_password_input(item) for item in form.inputs)


def _form_payload(
    form: HtmlForm,
    *,
    username: str | None = None,
    password: str | None = None,
) -> dict[str, str]:
    payload: dict[str, str] = {}
    username_set = False
    password_set = False

    for item in form.inputs:
        if item.input_type in {"button", "file", "image", "reset", "submit"}:
            continue
        if item.input_type in {"checkbox", "radio"} and not item.checked:
            continue

        if username is not None and _is_username_input(item):
            payload[item.name] = username
            username_set = True
        elif password is not None and _is_password_input(item):
            payload[item.name] = password
            password_set = True
        else:
            payload[item.name] = item.value

    if username is not None and not username_set:
        payload["username"] = username
    if password is not None and not password_set:
        payload["password"] = password
    return payload


def _is_username_input(item: FormInput) -> bool:
    name = item.name.lower()
    return name in {"username", "user", "login"} or name.endswith("[username]")


def _is_password_input(item: FormInput) -> bool:
    return item.input_type == "password" or "password" in item.name.lower()
