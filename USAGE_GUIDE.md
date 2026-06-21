# MantisBT MCP Usage Guide

This MCP server allows an AI client to read MantisBT issues and, when explicitly enabled, create, comment on, assign, update, and close them.

## Default Behavior

The default issue view focuses on active work and excludes resolved or closed issues.

Excluded statuses normally include:

- `resolved`
- `closed`

Important statuses normally include:

- `assigned`
- `feedback`

Status IDs and localized status names can be configured through environment variables. This rule is part of the `mantis_list_issues` tool behavior, so new AI sessions receive the same focused default.

## Setup

1. Open the project directory:

```powershell
cd C:\path\to\mantis_mcp
```

2. Install or update dependencies:

```powershell
uv sync
```

3. Create the local environment file:

```powershell
Copy-Item .env.example .env
```

4. Configure `.env`:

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

5. Run the test suite:

```powershell
uv run python -m unittest discover -s tests
```

6. Configure the Codex MCP server:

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

7. Start a new Codex conversation or restart the client.

## Example AI Requests

Get the current Mantis user:

```text
Get the current user from Mantis.
```

List important active issues:

```text
List the important Mantis issues I can access.
```

List important issues assigned to the current user:

```text
List my important Mantis issues.
```

The AI should call `mantis_list_issues` with `assigned_to_me=true`.

List all actionable issues:

```text
List all actionable Mantis issues.
```

Include resolved and closed issues:

```text
List every Mantis issue, including resolved and closed ones.
```

Fetch one issue:

```text
Get the details of Mantis issue 12345.
```

Create an issue:

```text
Create a Mantis issue in the Example project, in the content category, with the title "Test issue", and assign it to example.user.
```

Add a comment:

```text
Add this comment to issue 12345: "I reviewed it and started working on it."
```

Assign an issue:

```text
Assign issue 12345 to example.user.
```

Change status:

```text
Set issue 12345 to feedback status.
```

Close an issue:

```text
Close issue 12345.
```

## Issue Views

The default `mantis_list_issues` view is:

```text
important
```

Available views:

- `important`: only configured important active statuses.
- `actionable`: every issue that is not resolved or closed.
- `all`: every issue.

Use `assigned_to_me=true` to restrict results to the current user.

## Creating Issues

Tool:

```text
mantis_create_issue
```

Required fields:

- `summary`
- `description`
- `project_name` or `project_id`
- `category_name` or `category_id`

Optional fields:

- `handler_name` or `handler_id`
- `priority_name` or `priority_id`
- `severity_name` or `severity_id`
- `reproducibility_name` or `reproducibility_id`
- `additional_information`
- `steps_to_reproduce`
- `private`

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

## Status Changes and Closing

General status change:

```text
mantis_change_issue_status(issue_id=12345, status_name="feedback")
```

Close an issue:

```text
mantis_close_issue(issue_id=12345)
```

The close tool sends `status=closed` and `resolution=fixed` by default. If the configured workflow rejects a direct close, use the required intermediate status.

## Security

- Store credentials only in the local `.env` file.
- Never share or commit `.env`.
- Write operations require `MANTIS_ENABLE_WRITES=true`.
- Mantis permissions remain in effect.
- Attachment binary payloads are removed before data is returned to the AI client.
