"""MCP stdio server exposing MantisBT tools and resources."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Callable

from .config import ConfigError, MantisConfig
from .mantis_client import MantisClient, MantisError

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:  # pragma: no cover - exercised only when MCP is missing.
    FastMCP = None  # type: ignore[assignment]
    _MCP_IMPORT_ERROR = exc
else:
    _MCP_IMPORT_ERROR = None


if FastMCP is not None:
    mcp = FastMCP("mantisbt")
else:
    mcp = None


@lru_cache(maxsize=1)
def _client() -> MantisClient:
    return MantisClient(MantisConfig.from_env())


def _safe_result(action: Callable[[], Any]) -> Any:
    try:
        return action()
    except (ConfigError, MantisError) as exc:
        if isinstance(exc, MantisError):
            return {"error": exc.to_dict()}
        return {
            "error": {
                "code": "configuration_error",
                "message": str(exc),
            }
        }


def _json_resource(action: Callable[[], Any]) -> str:
    return json.dumps(_safe_result(action), ensure_ascii=False, indent=2)


if mcp is not None:

    @mcp.tool(
        name="mantis_get_current_user",
        description="Return the current MantisBT user for the configured credentials.",
    )
    def mantis_get_current_user() -> Any:
        return _safe_result(lambda: _client().get_current_user())

    @mcp.tool(
        name="mantis_list_projects",
        description="List MantisBT projects visible to the configured credentials.",
    )
    def mantis_list_projects() -> Any:
        return _safe_result(lambda: _client().list_projects())

    @mcp.tool(
        name="mantis_list_filters",
        description="List saved MantisBT filters visible to the configured credentials.",
    )
    def mantis_list_filters() -> Any:
        return _safe_result(lambda: _client().list_filters())

    @mcp.tool(
        name="mantis_get_config_options",
        description=(
            "Get MantisBT config options, useful for status enums. "
            "Pass comma-separated option names."
        ),
    )
    def mantis_get_config_options(
        options_csv: str = "status_enum_string,status_enum_workflow",
        project_id: int | None = None,
        user_id: int | None = None,
    ) -> Any:
        options = [option.strip() for option in options_csv.split(",")]
        return _safe_result(
            lambda: _client().get_config_options(
                options,
                project_id=project_id,
                user_id=user_id,
            )
        )

    @mcp.tool(
        name="mantis_list_issues",
        description=(
            "List MantisBT issues using optional filter_id or project_id. "
            "Default view is 'important': hide resolved/closed issues and return "
            "assigned/feedback-style statuses such as hozzarendelve and visszajelzes. "
            "Use view='actionable' for every non-resolved/non-closed issue, or "
            "view='all' to include resolved and closed issues. "
            "When the user asks for their own/my tickets, set assigned_to_me=True. "
            "Pagination is capped by MANTIS_PAGE_SIZE_MAX."
        ),
    )
    def mantis_list_issues(
        filter_id: str | None = None,
        project_id: int | None = None,
        page: int = 1,
        page_size: int | None = None,
        view: str | None = None,
        assigned_to_me: bool = False,
    ) -> Any:
        return _safe_result(
            lambda: _client().list_issues(
                filter_id=filter_id,
                project_id=project_id,
                page=page,
                page_size=page_size,
                view=view,
                assigned_to_me=assigned_to_me,
            )
        )

    @mcp.tool(
        name="mantis_get_issue",
        description="Fetch a single MantisBT issue by numeric issue ID.",
    )
    def mantis_get_issue(issue_id: int) -> Any:
        return _safe_result(lambda: _client().get_issue(issue_id))

    @mcp.tool(
        name="mantis_create_issue",
        description=(
            "Create a new MantisBT issue/ticket. Requires MANTIS_ENABLE_WRITES=true. "
            "Provide summary, description, project_name or project_id, and category_name or category_id. "
            "Use handler_name or handler_id to assign it during creation."
        ),
    )
    def mantis_create_issue(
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
        return _safe_result(
            lambda: _client().create_issue(
                summary=summary,
                description=description,
                project_name=project_name,
                project_id=project_id,
                category_name=category_name,
                category_id=category_id,
                handler_name=handler_name,
                handler_id=handler_id,
                priority_name=priority_name,
                priority_id=priority_id,
                severity_name=severity_name,
                severity_id=severity_id,
                reproducibility_name=reproducibility_name,
                reproducibility_id=reproducibility_id,
                additional_information=additional_information,
                steps_to_reproduce=steps_to_reproduce,
                private=private,
            )
        )

    @mcp.tool(
        name="mantis_add_issue_comment",
        description=(
            "Add a comment/note to a MantisBT issue. Requires MANTIS_ENABLE_WRITES=true."
        ),
    )
    def mantis_add_issue_comment(
        issue_id: int,
        text: str,
        private: bool = False,
    ) -> Any:
        return _safe_result(
            lambda: _client().add_issue_comment(
                issue_id,
                text,
                private=private,
            )
        )

    @mcp.tool(
        name="mantis_assign_issue",
        description=(
            "Assign a MantisBT issue to a user by assignee_name or assignee_id. "
            "Requires MANTIS_ENABLE_WRITES=true."
        ),
    )
    def mantis_assign_issue(
        issue_id: int,
        assignee_name: str | None = None,
        assignee_id: int | None = None,
    ) -> Any:
        return _safe_result(
            lambda: _client().assign_issue(
                issue_id,
                assignee_name=assignee_name,
                assignee_id=assignee_id,
            )
        )

    @mcp.tool(
        name="mantis_change_issue_status",
        description=(
            "Change a MantisBT issue status by status_name or status_id. "
            "Requires MANTIS_ENABLE_WRITES=true."
        ),
    )
    def mantis_change_issue_status(
        issue_id: int,
        status_name: str | None = None,
        status_id: int | None = None,
        resolution_name: str | None = None,
        resolution_id: int | None = None,
    ) -> Any:
        return _safe_result(
            lambda: _client().change_issue_status(
                issue_id,
                status_name=status_name,
                status_id=status_id,
                resolution_name=resolution_name,
                resolution_id=resolution_id,
            )
        )

    @mcp.tool(
        name="mantis_close_issue",
        description=(
            "Close a MantisBT issue by setting status to closed. "
            "Defaults resolution to fixed. Requires MANTIS_ENABLE_WRITES=true."
        ),
    )
    def mantis_close_issue(
        issue_id: int,
        resolution_name: str | None = "fixed",
        resolution_id: int | None = None,
    ) -> Any:
        return _safe_result(
            lambda: _client().close_issue(
                issue_id,
                resolution_name=resolution_name,
                resolution_id=resolution_id,
            )
        )

    @mcp.resource("mantis://projects")
    def mantis_projects_resource() -> str:
        return _json_resource(lambda: _client().list_projects())

    @mcp.resource("mantis://filters")
    def mantis_filters_resource() -> str:
        return _json_resource(lambda: _client().list_filters())

    @mcp.resource("mantis://issues/{issue_id}")
    def mantis_issue_resource(issue_id: str) -> str:
        try:
            parsed_issue_id = int(issue_id)
        except ValueError:
            return json.dumps(
                {
                    "error": {
                        "code": "validation_error",
                        "message": "issue_id must be an integer",
                    }
                },
                ensure_ascii=False,
                indent=2,
            )
        return _json_resource(lambda: _client().get_issue(parsed_issue_id))


def main() -> None:
    if mcp is None:
        raise SystemExit(
            "The 'mcp' package is required. Install it with: python -m pip install -e ."
        ) from _MCP_IMPORT_ERROR
    mcp.run()


if __name__ == "__main__":
    main()
