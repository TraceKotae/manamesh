#!/usr/bin/env python3
"""todoist — CLI wrapper for the Todoist REST API v2.

Installed at /usr/local/bin/todoist in the obsidianai container so Claude
can create and close tasks from the daily vault chat. Reads the API token
from the TODOIST_API_TOKEN environment variable.

Usage:
    todoist list                          List all active tasks
    todoist create "Buy milk"             Create a task
    todoist create "Dentist" --due tomorrow --priority 3
    todoist close <task_id>               Complete a task
    todoist close <task_id> <task_id>     Complete multiple tasks

Exit codes:
    0   Success
    1   API error or missing arguments
    2   Missing TODOIST_API_TOKEN
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API_BASE = "https://api.todoist.com/api/v1"


def _check_vault() -> None:
    vault_id = os.environ.get("VAULT_ID", "")
    if vault_id and vault_id != "daily":
        print("Error: todoist is only available in the daily vault", file=sys.stderr)
        sys.exit(3)


def _token() -> str:
    token = os.environ.get("TODOIST_API_TOKEN", "")
    if not token:
        print("Error: TODOIST_API_TOKEN environment variable is not set", file=sys.stderr)
        sys.exit(2)
    return token


def _request(method: str, path: str, body: dict | None = None) -> dict | list | None:
    url = f"{API_BASE}/{path}"
    data = json.dumps(body).encode() if body else None
    req = Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {_token()}")
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urlopen(req, timeout=30) as resp:
            if resp.status == 204:
                return None
            result = json.loads(resp.read())
            # v1 API wraps lists in {"results": [...]}
            if isinstance(result, dict) and "results" in result:
                return result["results"]
            return result
    except HTTPError as e:
        error_body = e.read().decode() if e.fp else ""
        print(f"Error: Todoist API returned {e.code}: {error_body}", file=sys.stderr)
        sys.exit(1)
    except URLError as e:
        print(f"Error: Could not reach Todoist API: {e.reason}", file=sys.stderr)
        sys.exit(1)


def cmd_list(_args: argparse.Namespace) -> None:
    tasks = _request("GET", "tasks")
    if not tasks:
        print("No active tasks.")
        return
    for t in tasks:
        due = f" — due: {t['due']['date']}" if t.get("due") else ""
        prio = ""
        if t.get("priority", 1) > 1:
            prio_labels = {2: " [medium]", 3: " [high]", 4: " [urgent]"}
            prio = prio_labels.get(t["priority"], "")
        labels = f" [{', '.join(t['labels'])}]" if t.get("labels") else ""
        print(f"- [{t['id']}] {t['content']}{due}{prio}{labels}")


def cmd_create(args: argparse.Namespace) -> None:
    body: dict = {"content": args.content}
    if args.due:
        body["due_string"] = args.due
    if args.priority:
        body["priority"] = args.priority
    if args.description:
        body["description"] = args.description
    task = _request("POST", "tasks", body)
    if task:
        print(f"Created task: {task['content']} (id: {task['id']})")


def cmd_close(args: argparse.Namespace) -> None:
    for task_id in args.task_ids:
        _request("POST", f"tasks/{task_id}/close")
        print(f"Closed task {task_id}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Todoist CLI for obsidianai",
        prog="todoist",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="List all active tasks")

    p_create = sub.add_parser("create", help="Create a new task")
    p_create.add_argument("content", help="Task title")
    p_create.add_argument("--due", help="Due date (e.g. 'tomorrow', '2026-04-15', 'every monday')")
    p_create.add_argument("--priority", type=int, choices=[1, 2, 3, 4],
                          help="Priority: 1=normal, 2=medium, 3=high, 4=urgent")
    p_create.add_argument("--description", help="Task description")

    p_close = sub.add_parser("close", help="Complete a task")
    p_close.add_argument("task_ids", nargs="+", help="Task ID(s) to close")

    args = parser.parse_args()
    _check_vault()
    if args.command == "list":
        cmd_list(args)
    elif args.command == "create":
        cmd_create(args)
    elif args.command == "close":
        cmd_close(args)


if __name__ == "__main__":
    main()
