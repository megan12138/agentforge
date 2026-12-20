"""File tools the agents can call. Every tool works inside the workspace only.

Permission checks happen in harness.check_permission before a tool runs;
the tools here only do the work and raise ToolError on bad input.
"""

import re
from pathlib import Path

from pydantic import BaseModel, Field

IGNORED_DIRS = {".git", "__pycache__"}
MAX_READ_LINES = 400
MAX_SEARCH_RESULTS = 50


class ToolError(Exception):
    """A tool failed because of its input; the message is shown to the model."""


class ListFilesArgs(BaseModel):
    path: str = Field(
        ".", description="Directory to list, relative to the workspace root."
    )


class ReadFileArgs(BaseModel):
    path: str = Field(description="File to read, relative to the workspace root.")


class SearchCodeArgs(BaseModel):
    pattern: str = Field(description="Regular expression to search for in all files.")


class EditFileArgs(BaseModel):
    path: str = Field(description="File to edit, relative to the workspace root.")
    old_str: str = Field(description="Exact text to replace; must appear exactly once.")
    new_str: str = Field(description="Replacement text.")


class CreateFileArgs(BaseModel):
    path: str = Field(description="New file path, relative to the workspace root.")
    content: str = Field(description="Full content of the new file.")


def _resolve(ws: Path, path: str) -> Path:
    return (ws / path).resolve()


def _walk(root: Path):
    """Yield files under root, skipping ignored directories and .env files."""
    for path in sorted(root.rglob("*")):
        rel_parts = path.relative_to(root).parts
        if any(part in IGNORED_DIRS for part in rel_parts):
            continue
        if path.name.startswith(".env"):
            continue
        if path.is_file():
            yield path


def list_files(ws: Path, args: ListFilesArgs) -> str:
    target = _resolve(ws, args.path)
    if not target.is_dir():
        raise ToolError(f"Not a directory: {args.path}")
    files = [str(p.relative_to(ws.resolve())) for p in _walk(target)]
    return "\n".join(files) if files else "(no files)"


def read_file(ws: Path, args: ReadFileArgs) -> str:
    target = _resolve(ws, args.path)
    if not target.is_file():
        raise ToolError(f"File not found: {args.path}")
    lines = target.read_text(encoding="utf-8").splitlines()
    shown = [f"{i}\t{line}" for i, line in enumerate(lines[:MAX_READ_LINES], start=1)]
    if len(lines) > MAX_READ_LINES:
        shown.append(f"... ({len(lines) - MAX_READ_LINES} more lines not shown)")
    return "\n".join(shown) if shown else "(empty file)"


def search_code(ws: Path, args: SearchCodeArgs) -> str:
    try:
        regex = re.compile(args.pattern)
    except re.error:
        regex = re.compile(re.escape(args.pattern))
    root = ws.resolve()
    matches = []
    for path in _walk(root):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(lines, start=1):
            if regex.search(line):
                matches.append(f"{path.relative_to(root)}:{number}: {line.strip()}")
                if len(matches) == MAX_SEARCH_RESULTS:
                    matches.append(f"... (stopped after {MAX_SEARCH_RESULTS} matches)")
                    return "\n".join(matches)
    return "\n".join(matches) if matches else "(no matches)"


def edit_file(ws: Path, args: EditFileArgs) -> str:
    target = _resolve(ws, args.path)
    if not target.is_file():
        raise ToolError(f"File not found: {args.path}")
    text = target.read_text(encoding="utf-8")
    count = text.count(args.old_str)
    if count == 0:
        raise ToolError(f"old_str not found in {args.path}")
    if count > 1:
        raise ToolError(
            f"old_str appears {count} times in {args.path}; add more context to make it unique"
        )
    target.write_text(text.replace(args.old_str, args.new_str), encoding="utf-8")
    return f"Edited {args.path}"


def create_file(ws: Path, args: CreateFileArgs) -> str:
    target = _resolve(ws, args.path)
    if target.exists():
        raise ToolError(f"File already exists: {args.path}; use edit_file instead")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(args.content, encoding="utf-8")
    return f"Created {args.path}"


# name -> (argument model, function, description)
TOOLS = {
    "list_files": (
        ListFilesArgs,
        list_files,
        "List files under a directory (recursive), ignoring .git and __pycache__.",
    ),
    "read_file": (
        ReadFileArgs,
        read_file,
        f"Read a file with line numbers (at most {MAX_READ_LINES} lines).",
    ),
    "search_code": (
        SearchCodeArgs,
        search_code,
        f"Search all files; returns 'path:line: text', at most {MAX_SEARCH_RESULTS} matches.",
    ),
    "edit_file": (
        EditFileArgs,
        edit_file,
        "Replace old_str with new_str in a file. old_str must appear exactly once.",
    ),
    "create_file": (
        CreateFileArgs,
        create_file,
        "Create a new file. Fails if the file already exists.",
    ),
}

WRITE_TOOLS = {"edit_file", "create_file"}


def schema(name: str) -> dict:
    """OpenAI-style function schema for one tool."""
    model, _, description = TOOLS[name]
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": model.model_json_schema(),
        },
    }
