"""Configuration loading for the MantisBT MCP server."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


class ConfigError(ValueError):
    """Raised when required configuration is missing or invalid."""


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value

    return values


def _merged_env(env_file: str | Path | None, environ: Mapping[str, str]) -> dict[str, str]:
    values: dict[str, str] = {}
    if env_file is not None:
        values.update(_parse_env_file(_resolve_env_file(Path(env_file))))
    values.update(environ)
    return values


def _resolve_env_file(path: Path) -> Path:
    if path.is_absolute() or path.exists():
        return path

    for parent in Path(__file__).resolve().parents:
        candidate = parent / path
        if candidate.exists():
            return candidate

    return path


def _required(values: Mapping[str, str], key: str) -> str:
    value = values.get(key, "").strip()
    if not value:
        raise ConfigError(f"Missing required environment variable: {key}")
    return value


def _int_value(values: Mapping[str, str], key: str, default: int) -> int:
    raw = values.get(key, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{key} must be an integer") from exc
    if value < 1:
        raise ConfigError(f"{key} must be greater than zero")
    return value


def _float_value(values: Mapping[str, str], key: str, default: float) -> float:
    raw = values.get(key, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{key} must be a number") from exc
    if value <= 0:
        raise ConfigError(f"{key} must be greater than zero")
    return value


def _bool_value(values: Mapping[str, str], key: str, default: bool) -> bool:
    raw = values.get(key, "").strip().lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{key} must be true or false")


def _csv_set_value(
    values: Mapping[str, str],
    key: str,
    default: tuple[str, ...],
) -> frozenset[str]:
    raw = values.get(key, "").strip()
    if not raw:
        return frozenset(default)
    return frozenset(item.strip().lower() for item in raw.split(",") if item.strip())


def _csv_int_set_value(
    values: Mapping[str, str],
    key: str,
    default: tuple[int, ...],
) -> frozenset[int]:
    raw = values.get(key, "").strip()
    if not raw:
        return frozenset(default)
    parsed: set[int] = set()
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            parsed.add(int(item))
        except ValueError as exc:
            raise ConfigError(f"{key} must contain comma-separated integers") from exc
    return frozenset(parsed)


@dataclass(frozen=True)
class MantisConfig:
    """Runtime settings for MantisBT REST calls."""

    base_url: str
    auth_mode: str = "token"
    api_token: str | None = None
    username: str | None = None
    password: str | None = None
    page_size_max: int = 25
    enable_writes: bool = False
    rest_path_prefix: str = "/api/rest/index.php"
    default_issue_view: str = "important"
    issue_scan_pages: int = 5
    excluded_status_ids: frozenset[int] = frozenset({80, 90})
    excluded_status_names: frozenset[str] = frozenset(
        {"resolved", "closed", "megoldva", "lezarva", "lezárva"}
    )
    important_status_ids: frozenset[int] = frozenset({20, 50})
    important_status_names: frozenset[str] = frozenset(
        {
            "assigned",
            "feedback",
            "hozzarendelve",
            "hozzárendelve",
            "visszajelzes",
            "visszajelzés",
            "hozzaszolva",
            "hozzászólva",
        }
    )
    timeout_seconds: float = 20.0
    auth_header_name: str = "Authorization"
    auth_header_prefix: str = ""
    session_login_path: str = "/login_page.php"
    user_agent: str = "mantisbt-mcp/0.1.0"

    @classmethod
    def from_env(
        cls,
        env_file: str | Path | None = ".env",
        environ: Mapping[str, str] | None = None,
    ) -> "MantisConfig":
        values = _merged_env(env_file, os.environ if environ is None else environ)

        base_url = _required(values, "MANTIS_BASE_URL").rstrip("/")
        api_token = values.get("MANTIS_API_TOKEN", "").strip() or None
        username = values.get("MANTIS_USERNAME", "").strip() or None
        password = values.get("MANTIS_PASSWORD", "").strip() or None
        auth_mode = values.get("MANTIS_AUTH_MODE", "").strip().lower()
        if not auth_mode:
            auth_mode = "token" if api_token else "session"
        if auth_mode not in {"token", "session"}:
            raise ConfigError("MANTIS_AUTH_MODE must be either 'token' or 'session'")
        if auth_mode == "token" and not api_token:
            raise ConfigError("Missing required environment variable: MANTIS_API_TOKEN")
        if auth_mode == "session" and (not username or not password):
            raise ConfigError(
                "Session auth requires MANTIS_USERNAME and MANTIS_PASSWORD"
            )

        page_size_max = _int_value(values, "MANTIS_PAGE_SIZE_MAX", 25)
        enable_writes = _bool_value(values, "MANTIS_ENABLE_WRITES", False)
        rest_path_prefix = values.get(
            "MANTIS_REST_PATH_PREFIX",
            "/api/rest/index.php",
        ).strip()
        default_issue_view = values.get(
            "MANTIS_DEFAULT_ISSUE_VIEW",
            "important",
        ).strip().lower()
        issue_scan_pages = _int_value(values, "MANTIS_ISSUE_SCAN_PAGES", 5)
        excluded_status_ids = _csv_int_set_value(
            values,
            "MANTIS_EXCLUDED_STATUS_IDS",
            (80, 90),
        )
        excluded_status_names = _csv_set_value(
            values,
            "MANTIS_EXCLUDED_STATUS_NAMES",
            ("resolved", "closed", "megoldva", "lezarva", "lezárva"),
        )
        important_status_ids = _csv_int_set_value(
            values,
            "MANTIS_IMPORTANT_STATUS_IDS",
            (20, 50),
        )
        important_status_names = _csv_set_value(
            values,
            "MANTIS_IMPORTANT_STATUS_NAMES",
            (
                "assigned",
                "feedback",
                "hozzarendelve",
                "hozzárendelve",
                "visszajelzes",
                "visszajelzés",
                "hozzaszolva",
                "hozzászólva",
            ),
        )
        timeout_seconds = _float_value(values, "MANTIS_TIMEOUT_SECONDS", 20.0)
        auth_header_name = values.get("MANTIS_AUTH_HEADER_NAME", "Authorization").strip()
        auth_header_prefix = values.get("MANTIS_AUTH_HEADER_PREFIX", "").strip()
        session_login_path = values.get(
            "MANTIS_SESSION_LOGIN_PATH",
            "/login_page.php",
        ).strip()

        if auth_mode == "token" and not auth_header_name:
            raise ConfigError("MANTIS_AUTH_HEADER_NAME must not be empty")
        if auth_mode == "session" and not session_login_path:
            raise ConfigError("MANTIS_SESSION_LOGIN_PATH must not be empty")
        if session_login_path and not session_login_path.startswith("/"):
            session_login_path = f"/{session_login_path}"
        if not rest_path_prefix:
            raise ConfigError("MANTIS_REST_PATH_PREFIX must not be empty")
        if not rest_path_prefix.startswith("/"):
            rest_path_prefix = f"/{rest_path_prefix}"
        rest_path_prefix = rest_path_prefix.rstrip("/")
        if default_issue_view not in {"important", "actionable", "all"}:
            raise ConfigError(
                "MANTIS_DEFAULT_ISSUE_VIEW must be important, actionable, or all"
            )

        return cls(
            base_url=base_url,
            auth_mode=auth_mode,
            api_token=api_token,
            username=username,
            password=password,
            page_size_max=page_size_max,
            enable_writes=enable_writes,
            rest_path_prefix=rest_path_prefix,
            default_issue_view=default_issue_view,
            issue_scan_pages=issue_scan_pages,
            excluded_status_ids=excluded_status_ids,
            excluded_status_names=excluded_status_names,
            important_status_ids=important_status_ids,
            important_status_names=important_status_names,
            timeout_seconds=timeout_seconds,
            auth_header_name=auth_header_name,
            auth_header_prefix=auth_header_prefix,
            session_login_path=session_login_path,
        )

    @property
    def auth_header_value(self) -> str:
        if not self.api_token:
            raise ConfigError("MANTIS_API_TOKEN is required for token authentication")
        if not self.auth_header_prefix:
            return self.api_token
        return f"{self.auth_header_prefix} {self.api_token}"
