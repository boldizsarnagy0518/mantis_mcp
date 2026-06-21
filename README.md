# MantisBT MCP Server

A local `stdio` MCP server for MantisBT installations:

```text
https://mantis.example.com
```

This version supports username/password authentication, so a Mantis API token is not required. The server signs in through the Mantis web interface, keeps the session cookie in memory, and uses it for Mantis REST API requests.

## Features

- Read issues, projects, saved filters, and Mantis configuration options.
- Create new issues.
- Add public or private issue comments.
- Assign issues to users.
- Change issue status and resolution.
- Close issues through a convenience tool.
- By default, list only important active work, such as `assigned` and `feedback` issues.
- Exclude `resolved` and `closed` issues from the default view.
- Return attachment metadata without downloading or exposing binary content.

## 1. Open the Project Directory

```powershell
cd C:\path\to\mantis_mcp
```

## 2. Check `uv`

```powershell
uv --version
```

Install `uv` first if this command does not print a version.

## 3. Install Dependencies

```powershell
uv sync
```

This creates or updates the `.venv`, installs the package, and refreshes `uv.lock`.

## 4. Create the Environment File

```powershell
Copy-Item .env.example .env
```

Open `.env` and provide your Mantis settings:

```env
MANTIS_BASE_URL=https://mantis.example.com
MANTIS_AUTH_MODE=session
MANTIS_USERNAME=your_username
MANTIS_PASSWORD=your_password
MANTIS_REST_PATH_PREFIX=/api/rest/index.php
MANTIS_PAGE_SIZE_MAX=25
MANTIS_ENABLE_WRITES=false
MANTIS_DEFAULT_ISSUE_VIEW=important
MANTIS_EXCLUDED_STATUS_IDS=80,90
MANTIS_EXCLUDED_STATUS_NAMES=resolved,closed
MANTIS_IMPORTANT_STATUS_IDS=20,50
MANTIS_IMPORTANT_STATUS_NAMES=assigned,feedback
```

The default REST path supports Mantis installations where clean REST URLs are unavailable. Set `MANTIS_ENABLE_WRITES=true` only when the MCP server should be allowed to modify issues.

The `important` view prevents resolved and closed issues from filling the AI context. Use `view="all"` for requests that must include every issue.

Quote passwords that contain special characters:

```env
MANTIS_PASSWORD="example password !@#"
```

Never share or commit the `.env` file.

## 5. Run Tests

```powershell
uv run python -m unittest discover -s tests
```

## 6. Start the MCP Server Manually

```powershell
uv run mantisbt-mcp
```

This is a `stdio` MCP server. It does not provide a web address and normally waits for an MCP client to communicate with it.

## 7. Configure an AI Client

Add the server to the MCP client configuration:

```json
{
  "mcpServers": {
    "mantisbt": {
      "command": "uv",
      "args": [
        "--directory",
        "C:\\path\\to\\mantis_mcp",
        "run",
        "mantisbt-mcp"
      ]
    }
  }
}
```

The `--directory` argument ensures the server can find the project and its local `.env` file.

## 8. MCP Tools

Read operations:

- `mantis_get_current_user`
- `mantis_list_projects`
- `mantis_list_filters`
- `mantis_get_config_options`
- `mantis_list_issues(filter_id?, project_id?, page?, page_size?, view?, assigned_to_me?)`
- `mantis_get_issue(issue_id)`

Write operations, available only when `MANTIS_ENABLE_WRITES=true`:

- `mantis_create_issue(summary, description, project_name?/project_id?, category_name?/category_id?, handler_name?/handler_id?)`
- `mantis_add_issue_comment(issue_id, text, private=false)`
- `mantis_assign_issue(issue_id, assignee_name?, assignee_id?)`
- `mantis_change_issue_status(issue_id, status_name?, status_id?, resolution_name?, resolution_id?)`
- `mantis_close_issue(issue_id, resolution_name="fixed", resolution_id?)`

Query the available status values before changing workflow state:

```text
mantis_get_config_options(options_csv="status_enum_string,status_enum_workflow")
```

Assignment supports either a username or a numeric user ID. Prefer `assignee_id` when names are ambiguous.

Issue creation requires:

- `summary`
- `description`
- `project_name` or `project_id`
- `category_name` or `category_id`

Example:

```text
mantis_create_issue(
  summary="Test issue",
  description="Created through the MantisBT MCP server.",
  project_id=107,
  category_name="content",
  handler_name="example.user"
)
```

Close an issue with:

```text
mantis_close_issue(issue_id=12345)
```

This sets the status to `closed` and defaults the resolution to `fixed`. Some Mantis workflows may require an intermediate status.

Available issue views:

- `important`: important active statuses only; the default.
- `actionable`: every issue that is not resolved or closed.
- `all`: every issue, including resolved and closed issues.

List only issues assigned to the current user:

```text
mantis_list_issues(assigned_to_me=true)
```

## 9. MCP Resources

- `mantis://projects`
- `mantis://filters`
- `mantis://issues/{issue_id}`

## Important Notes

- This is a local `stdio` MCP server, not an HTTP server.
- Keep credentials only in the local `.env` file.
- Username/password login is more sensitive to Mantis login-page changes than token authentication.
- SSO, 2FA, or heavily customized login pages may require additional configuration.
- Mantis permissions remain authoritative. The MCP server cannot perform an action that the configured user is not allowed to perform.

See [USAGE_GUIDE.md](USAGE_GUIDE.md) for more examples.
