#!/usr/bin/env python3
"""Export observable Codex thread work without model-based preprocessing."""

from __future__ import annotations

import argparse
import io
import sqlite3
from contextlib import closing
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


EXPORT_PREFIX = "codex-thread-export-"
ANTIGRAVITY_EXPORT_PREFIX = "antigravity-conversation-export-"
TEMP_SUBDIR = "codex-thread-exports"
ALLOWED_RESPONSE_ITEMS = {
    "message",
    "custom_tool_call",
    "custom_tool_call_output",
    "function_call",
    "function_call_output",
    "agent_message",
}
FULL_TECHNICAL_EVENT_FIELDS = {
    "task_started": ("turn_id", "started_at", "model_context_window"),
    "task_complete": (
        "turn_id",
        "started_at",
        "completed_at",
        "duration_ms",
        "time_to_first_token_ms",
    ),
    "context_compacted": (),
    "sub_agent_activity": (
        "event_id",
        "agent_path",
        "agent_thread_id",
        "kind",
        "occurred_at_ms",
    ),
}
COMPACT_TECHNICAL_EVENT_FIELDS = {
    "context_compacted": (),
}
BINARY_TYPES = {
    "audio",
    "blob",
    "computer_screenshot",
    "file",
    "image",
    "input_audio",
    "input_file",
    "input_image",
    "output_audio",
    "output_file",
    "output_image",
    "screenshot",
    "video",
}
BINARY_MIME_PREFIXES = ("image/", "audio/", "video/")
BINARY_MIME_TYPES = {"application/octet-stream"}
REFERENCE_KEYS = (
    "file_id",
    "id",
    "mime_type",
    "mimeType",
    "name",
    "path",
    "size",
    "url",
)
READ_PATH_KEYS = {
    "file",
    "file_path",
    "files",
    "path",
    "paths",
    "uri",
}
WINDOWS_PATH_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9_])([A-Z]:\\[^\"'`|<>\r\n;]+)"
)
FILE_URI_RE = re.compile(r"(?i)\b(file:///[^\s\"'`|<>]+)")
DIRECT_FILE_READ_TOOLS = {
    "open_file",
    "read_file",
    "read_text_file",
    "view_image",
}
SHELL_TOOLS = {"exec_command", "shell_command"}
INJECTED_USER_PART_PREFIXES = (
    "<recommended_plugins>",
    "# AGENTS.md instructions",
    "<environment_context>",
)


def codex_home() -> Path:
    raw = os.environ.get("CODEX_HOME")
    return Path(raw).expanduser() if raw else Path.home() / ".codex"


def read_jsonl(path: Path) -> tuple[list[dict[str, Any]], int]:
    records: list[dict[str, Any]] = []
    invalid_line_count = 0
    with path.open("rb") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                value = json.loads(line.decode("utf-8-sig"))
            except (UnicodeError, json.JSONDecodeError):
                invalid_line_count += 1
                continue
            if isinstance(value, dict):
                value["_source_line"] = line_number
                records.append(value)
            else:
                invalid_line_count += 1
    return records, invalid_line_count


def session_meta_id(records: list[dict[str, Any]]) -> str | None:
    for record in records:
        if record.get("type") != "session_meta":
            continue
        payload = record.get("payload")
        if isinstance(payload, dict) and payload.get("id"):
            return str(payload["id"])
    return None


UUID_PATTERN = r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"
ROLLOUT_NAME = re.compile(
    r"rollout-(?:[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}-[0-9]{2}-[0-9]{2}-)?"
    rf"({UUID_PATTERN})(?:_({UUID_PATTERN}))?\.jsonl",
    re.IGNORECASE | re.ASCII,
)


def filename_thread_id(path: Path) -> str | None:
    match = ROLLOUT_NAME.fullmatch(path.name)
    return match.group(1) if match else None


def rollout_roots(include_archived: bool) -> list[Path]:
    roots = [codex_home() / "sessions"]
    if include_archived:
        roots.append(codex_home() / "archived_sessions")
    return [root for root in roots if root.exists()]


def record_time_bounds(records: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    timestamps = [str(record["timestamp"]) for record in records if record.get("timestamp")]
    if not timestamps:
        return None, None
    return timestamps[0], timestamps[-1]


def timestamp_sort_value(value: str | None) -> float:
    if not value:
        return math.inf
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except ValueError:
        return math.inf


def candidate_failure(path: Path, reason: str, **details: Any) -> dict[str, Any]:
    failure: dict[str, Any] = {"path": str(path), "reason": reason}
    failure.update({key: value for key, value in details.items() if value is not None})
    return failure


def rollout_source(
    path: Path,
    records: list[dict[str, Any]],
    invalid_line_count: int,
) -> dict[str, Any]:
    first_timestamp, last_timestamp = record_time_bounds(records)
    return {
        "path": path,
        "records": records,
        "invalid_line_count": invalid_line_count,
        "first_timestamp": first_timestamp,
        "last_timestamp": last_timestamp,
    }


def active_pointer(thread_id):
    # Read only this thread's pointer. Do not create a DB or initialize WAL sidecars.
    home = Path(os.environ.get("CODEX_SQLITE_HOME") or codex_home()).expanduser()
    db = home / "state_5.sqlite"
    if not db.is_file():
        return None, "pointer_absent"
    wal, shm = (Path(str(db) + suffix) for suffix in ("-wal", "-shm"))
    if wal.exists() != shm.exists():
        return None, "pointer_wal_unavailable"
    try:
        # Immutable access prevents sidecar creation for a standalone snapshot.
        # Never ignore a live WAL. Check again in case a writer appeared.
        mode = "?mode=ro" if wal.exists() else "?mode=ro&immutable=1"
        with closing(sqlite3.connect(db.resolve().as_uri() + mode, uri=True, timeout=1)) as cx:
            cx.execute("PRAGMA query_only=ON")
            row = cx.execute("SELECT rollout_path FROM threads WHERE id=?", (thread_id,)).fetchone()
        if "immutable" in mode and wal.exists():
            return None, "pointer_changed_during_read"
        if row and isinstance(row[0], str) and row[0]:
            return Path(row[0].removeprefix("\\\\?\\")), None
        return None, "pointer_row_absent"
    except (OSError, sqlite3.Error):
        return None, "pointer_unreadable"


def rollout_ids(path):
    name = path.name.removesuffix(".zst")
    m = ROLLOUT_NAME.fullmatch(name)
    if not m:
        return None, None
    return m[1], m[2] or m[1]


def read_segment(path, owner, end=None):
    # No buffered read ahead into a foreign header's tail or a parent's discarded suffix.
    if path.suffix == ".zst":
        raise ValueError("compressed_segment_unsupported")
    if path.is_symlink() or not path.is_file():
        raise ValueError("not_regular_rollout")
    limit = end["end_byte_offset"] if end else None
    with path.open("rb", buffering=0) as raw:
        number = 0
        while True:
            line = raw.readline() if limit is None else raw.readline(limit - raw.tell())
            number += 1
            if not line:
                raise ValueError("missing_session_meta_thread_id")
            if line.decode("utf-8-sig").strip():
                break
        header = json.loads(line.decode("utf-8-sig"))
        if not isinstance(header, dict) or not session_meta_id([header]):
            raise ValueError("missing_session_meta_thread_id")
        meta = header["payload"]
        if meta["id"] != owner:
            raise ValueError("thread_id_mismatch")
        if meta.get("history_mode", "legacy") not in ("legacy", "paginated"):
            raise ValueError("unsupported_history_mode")
        header["_source_line"] = number
        rows = [header]
        base = meta.get("history_base")
        start = base.get("end_ordinal_exclusive") if isinstance(base, dict) else 0
        paged = meta.get("history_mode") == "paginated" or header.get("ordinal") is not None
        if end and not paged:
            raise ValueError("unverified_parent_format")
        if paged and (type(start) is not int or type(header.get("ordinal")) is not int or header["ordinal"] != start):
            raise ValueError("invalid_header_ordinal")
        if end:
            remaining = limit - raw.tell()
            if remaining < 0 or remaining > os.fstat(raw.fileno()).st_size - raw.tell():
                raise ValueError("prefix_out_of_bounds")
            data = raw.read(remaining)
            if len(data) != remaining or not (data or line).endswith(b"\n"):
                raise ValueError("invalid_prefix_byte_boundary")
            stream = io.BytesIO(data)
        else:
            stream = io.BufferedReader(raw)
        invalid = 0
        with stream:
            for number, line in enumerate(stream, number + 1):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line.decode("utf-8"))
                    if not isinstance(rec, dict) or not isinstance(rec.get("type"), str):
                        raise ValueError()
                    if rec["type"] in {"event_msg", "response_item", "session_meta"} and not isinstance(rec.get("payload"), dict):
                        raise ValueError()
                except ValueError:
                    invalid += 1
                    continue
                if paged and rec.get("ordinal") != start + len(rows) + invalid:
                    if end:
                        raise ValueError("non_contiguous_prefix")
                    header["_ordinal_gap"] = True
                rec["_source_line"] = number
                rows.append(rec)
        if end and (invalid or start + len(rows) != end["end_ordinal_exclusive"]):
            raise ValueError("prefix_ordinal_mismatch")
    return rollout_source(path, rows, invalid)


def discover_rollouts(thread_id, include_archived):
    roots = rollout_roots(include_archived)
    index = {}
    for root in roots:
        for path in root.rglob("rollout-*.jsonl*"):
            owner, rid = rollout_ids(path)
            if owner:
                index.setdefault(rid, set()).add(path)
    candidates = {p for paths in index.values() for p in paths if rollout_ids(p)[0] == thread_id}
    pointer, problem = active_pointer(thread_id)
    failures = []
    if pointer:
        matches = [p for p in candidates if p.absolute() == pointer.absolute()]
        if len(matches) != 1:
            return [], [candidate_failure(pointer, "active_pointer_outside_available_sources")]
        leaf = matches[0]
    elif len(candidates) == 1:
        leaf = next(iter(candidates))
        if problem not in ("pointer_absent", "pointer_row_absent") or rollout_ids(leaf)[1] != thread_id:
            failures.append(candidate_failure(leaf, problem))
    elif candidates:
        return [], [candidate_failure(p, "ambiguous_active_rollout", pointer=problem)
                    for p in sorted(candidates)]
    else:
        raise FileNotFoundError("No matching Codex rollout in the selected roots")

    sources = []
    path, end, seen = leaf, None, set()
    while True:
        owner, rid = rollout_ids(path)
        if rid in seen:
            failures.append(candidate_failure(path, "lineage_cycle"))
            break
        if not any(path.resolve().is_relative_to(root.resolve()) for root in roots):
            failures.append(candidate_failure(path, "outside_source_root"))
            break
        seen.add(rid)
        try:
            src = read_segment(path, owner, end)
        except (OSError, ValueError) as exc:
            reason = "unreadable_segment" if isinstance(exc, (OSError, UnicodeError, json.JSONDecodeError)) else str(exc)
            failures.append(candidate_failure(path, reason))
            break
        sources.append(src)
        if src["invalid_line_count"]:
            failures.append(candidate_failure(path, "unreadable_jsonl_lines", invalid_line_count=src["invalid_line_count"]))
        if src["records"][0].get("_ordinal_gap"):
            failures.append(candidate_failure(path, "non_contiguous_ordinals"))
        if not src["first_timestamp"]:
            failures.append(candidate_failure(path, "missing_event_timestamp"))
        meta = src["records"][0]["payload"]
        end = meta.get("history_base")
        if meta.get("attached_thread") or meta.get("subagent_history_start_ordinal") is not None:
            failures.append(candidate_failure(path, "restricted_inheritance_not_followed"))
            break
        if end is None:
            if meta.get("forked_from_ordinal_exclusive") and meta.get("history_mode") == "paginated":
                failures.append(candidate_failure(path, "missing_fork_base"))
            break
        if (not valid_base(end)
                or src["records"][0].get("ordinal") != end["end_ordinal_exclusive"]):
            failures.append(candidate_failure(path, "invalid_history_base"))
            break
        parent = end["thread_id"]
        options = index.get(parent, set())
        if len(options) != 1:
            failures.append(candidate_failure(path, "missing_or_ambiguous_prefix", rollout_id=parent))
            break
        path = next(iter(options))
    if not pointer and sources and sources[0]["records"][0].get("ordinal") is not None and not failures:
        failures.append(candidate_failure(leaf, problem))
    if active_pointer(thread_id)[0] != pointer:
        return [], [candidate_failure(leaf, "active_pointer_changed")]
    sources.reverse()
    return sources, failures


def valid_base(base):
    return (isinstance(base, dict) and isinstance(base.get("thread_id"), str)
            and re.fullmatch(UUID_PATTERN, base["thread_id"], re.I)
            and all(type(base.get(k)) is int and base[k] > 0
                    for k in ("end_byte_offset", "end_ordinal_exclusive")))


def load_explicit_rollout(path, thread_id):
    source = read_segment(path, thread_id)
    issues = []
    if source["records"][0].get("_ordinal_gap"):
        issues.append(candidate_failure(path, "non_contiguous_ordinals"))
    if source["invalid_line_count"]:
        issues.append(candidate_failure(path, "unreadable_jsonl_lines",
                                        invalid_line_count=source["invalid_line_count"]))
    if source["records"][0]["payload"].get("history_base") is not None:
        issues.append(candidate_failure(path, "explicit_source_excludes_prefix"))
    return [source], issues


def merge_rollout_records(
    sources: list[dict[str, Any]],
    replayed_user_records: set[tuple[str, int]],
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for source_index, source in enumerate(sources, start=1):
        source_path = str(source["path"])
        for record in source["records"]:
            annotated = dict(record)
            annotated["_source_rollout"] = source_path
            annotated["_source_rollout_index"] = source_index
            key = (source_path, int(record.get("_source_line") or 0))
            if key in replayed_user_records:
                annotated["_collapse_replayed_user"] = True
            merged.append(annotated)
    return merged


def is_binary_node(value: dict[str, Any]) -> bool:
    node_type = str(value.get("type") or "").lower()
    mime = str(value.get("mime_type") or value.get("mimeType") or "").lower()
    if node_type in BINARY_TYPES:
        return True
    return mime.startswith(BINARY_MIME_PREFIXES) or mime in BINARY_MIME_TYPES


def binary_placeholder(value: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {"binary_content": "omitted"}
    if value.get("type"):
        result["type"] = value["type"]
    for key in REFERENCE_KEYS:
        if key in value and isinstance(value[key], (str, int, float, bool)):
            result[key] = value[key]
    return result


def sanitize_binary(value: Any) -> tuple[Any, int]:
    if isinstance(value, dict):
        if value.get("type") in ("reasoning", "thinking", "redacted_thinking", "encrypted_content") or (
            value.get("type") == "message" and value.get("role") in ("system", "developer")
        ):
            return {"internal_content": "omitted"}, 1
        if is_binary_node(value):
            return binary_placeholder(value), 1
        cleaned: dict[str, Any] = {}
        removed = 0
        for key, child in value.items():
            if key in {"thinking", "reasoning_content", "encrypted_content", "system_prompt", "developer_instructions"}:
                removed += 1
                continue
            next_value, count = sanitize_binary(child)
            cleaned[key] = next_value
            removed += count
        return cleaned, removed
    if isinstance(value, list):
        cleaned_items: list[Any] = []
        removed = 0
        for child in value:
            next_value, count = sanitize_binary(child)
            cleaned_items.append(next_value)
            removed += count
        return cleaned_items, removed
    if isinstance(value, str):
        if re.match(r"^data:(?:image|audio|video)/[^;,]+;base64,", value, re.IGNORECASE):
            mime = value[5 : value.find(";")]
            return {"binary_content": "omitted", "mime_type": mime}, 1
        stripped = value.strip()
        if stripped.startswith(("{", "[")):
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, (dict, list)):
                cleaned, removed = sanitize_binary(parsed)
                if removed:
                    return cleaned, removed
    return value, 0


def render_value(value: Any) -> tuple[str, int]:
    cleaned, removed = sanitize_binary(value)
    if isinstance(cleaned, str):
        return cleaned, removed
    return json.dumps(cleaned, ensure_ascii=False, indent=2, sort_keys=True), removed


def parse_json_string(value: str) -> Any | None:
    stripped = value.strip()
    if not stripped.startswith(("{", "[")):
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None


def normalize_path_literal(value: str) -> str:
    normalized = value.strip().strip("\"'").replace("\\\\", "\\")
    if os.name == "nt" and not normalized.lower().startswith("file:///"):
        normalized = normalized.replace("/", "\\")
    return normalized[4:] if normalized.startswith("\\\\?\\") else normalized


def tool_argument_value(kind: str, payload: dict[str, Any]) -> Any:
    key = "input" if kind == "custom_tool_call" else "arguments"
    raw = payload.get(key, "")
    if isinstance(raw, str):
        parsed = parse_json_string(raw)
        return parsed if parsed is not None else raw
    return raw


def literal_path_mentions(text: str) -> set[str]:
    normalized = text.replace("\\\\", "\\")
    paths = {normalize_path_literal(match.group(1)) for match in WINDOWS_PATH_RE.finditer(normalized)}
    paths.update(match.group(1) for match in FILE_URI_RE.finditer(normalized))
    return {path.rstrip(" ,)") for path in paths if path}


def quoted_literal_at(text: str, start: int) -> tuple[str | None, int]:
    if start >= len(text) or text[start] not in {"'", '"'}:
        return None, start
    quote = text[start]
    escaped = False
    for index in range(start + 1, len(text)):
        char = text[index]
        if char == quote and not escaped:
            raw = text[start + 1 : index]
            decoded: list[str] = []
            position = 0
            escapes = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", "'": "'", '"': '"'}
            while position < len(raw):
                if raw[position] == "\\" and position + 1 < len(raw):
                    next_char = raw[position + 1]
                    if next_char in escapes:
                        decoded.append(escapes[next_char])
                        position += 2
                        continue
                decoded.append(raw[position])
                position += 1
            return "".join(decoded), index + 1
        escaped = char == "\\" and not escaped
        if char != "\\":
            escaped = False
    return None, start


def powershell_literal_variables(command: str) -> dict[str, str]:
    variables: dict[str, str] = {}
    literal_pattern = re.compile(
        r"\$(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?P<quote>['\"])(?P<value>.*?)(?P=quote)",
        re.DOTALL,
    )
    for match in literal_pattern.finditer(command):
        value = match.group("value")
        if match.group("quote") == "'":
            value = value.replace("''", "'")
        variables[match.group("name").casefold()] = normalize_path_literal(value)

    join_pattern = re.compile(
        r"\$(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*Join-Path\s+"
        r"(?P<base>\$[A-Za-z_][A-Za-z0-9_]*|['\"][^'\"]+['\"])\s+"
        r"(?P<child>['\"][^'\"]+['\"])",
        re.IGNORECASE,
    )
    for match in join_pattern.finditer(command):
        base = resolve_powershell_path(match.group("base"), variables)
        child = resolve_powershell_path(match.group("child"), variables)
        if base and child:
            variables[match.group("name").casefold()] = str(Path(base) / child)
    return variables


def resolve_powershell_path(expression: str, variables: dict[str, str]) -> str | None:
    value = expression.strip().rstrip(",")
    if value.startswith("(") and value.endswith(")"):
        value = value[1:-1].strip()
    else:
        value = value.rstrip(")")
    join_match = re.fullmatch(
        r"Join-Path\s+(?P<base>\$[A-Za-z_][A-Za-z0-9_]*|['\"][^'\"]+['\"])\s+"
        r"(?P<child>\$[A-Za-z_][A-Za-z0-9_]*|['\"][^'\"]+['\"])",
        value,
        re.IGNORECASE,
    )
    if join_match:
        base = resolve_powershell_path(join_match.group("base"), variables)
        child = resolve_powershell_path(join_match.group("child"), variables)
        return str(Path(base) / child) if base and child else None
    if re.fullmatch(r"\$[A-Za-z_][A-Za-z0-9_]*", value):
        resolved = variables.get(value[1:].casefold())
        if resolved and resolved.casefold().startswith("$env:"):
            return resolve_powershell_path(resolved, {})
        return resolved
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = normalize_path_literal(value[1:-1])
    env_match = re.match(r"(?i)^\$env:(?P<name>[A-Za-z_][A-Za-z0-9_]*)(?P<rest>.*)$", value)
    if env_match:
        base = os.environ.get(env_match.group("name"))
        return normalize_path_literal(base + env_match.group("rest")) if base else None
    if not value:
        return None
    return normalize_path_literal(value)


def argument_after_flag(text: str, flag: str) -> str | None:
    match = re.search(rf"(?i)(?<!\w)-{re.escape(flag)}\b", text)
    if not match:
        return None
    index = match.end()
    while index < len(text) and text[index].isspace():
        index += 1
    if index >= len(text):
        return None
    if text[index] in {"'", '"'}:
        _, end = quoted_literal_at(text, index)
        return text[index:end] if end > index else None
    if text[index] == "(":
        depth = 0
        quote: str | None = None
        escaped = False
        for end in range(index, len(text)):
            char = text[end]
            if quote:
                if char == quote and not escaped:
                    quote = None
                escaped = char == "\\" and not escaped
                if char != "\\":
                    escaped = False
                continue
            if char in {"'", '"'}:
                quote = char
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    return text[index : end + 1]
        return None
    end = index
    while end < len(text) and not text[end].isspace() and text[end] not in ";|,":
        end += 1
    return text[index:end] or None


def existing_file_path(value: str, workdir: str | None) -> bool:
    if value.lower().startswith("file:///"):
        return True
    candidate = Path(value).expanduser()
    if not candidate.is_absolute() and workdir:
        candidate = Path(workdir).expanduser() / candidate
    try:
        return candidate.is_file()
    except OSError:
        return False


def shell_read_paths(command: str, workdir: str | None) -> list[str]:
    variables = powershell_literal_variables(command)
    paths: list[str] = []
    content_pattern = re.compile(
        r"(?is)\b(?:Get-Content|Select-String|gc)\b(?P<args>[^;\r\n|]*)"
    )
    for match in content_pattern.finditer(command):
        args = match.group("args")
        expression = argument_after_flag(args, "LiteralPath") or argument_after_flag(args, "Path")
        if expression:
            path = resolve_powershell_path(expression, variables)
            if path:
                paths.append(path)

    positional_pattern = re.compile(r"(?im)(?:^|[;|]\s*)(?:type|more)\s+(?P<arg>[^\s;|]+)")
    for match in positional_pattern.finditer(command):
        path = resolve_powershell_path(match.group("arg"), variables)
        if path:
            paths.append(path)

    rg_pattern = re.compile(r"(?im)(?:^|[;|]\s*)rg\b(?P<args>[^;\r\n|]*)")
    for match in rg_pattern.finditer(command):
        args = match.group("args")
        if re.search(r"(?i)(?:^|\s)--files(?:\s|$)", args):
            continue
        candidates = list(literal_path_mentions(args))
        for variable in re.findall(r"\$[A-Za-z_][A-Za-z0-9_]*", args):
            resolved = resolve_powershell_path(variable, variables)
            if resolved:
                candidates.append(resolved)
        for quote_match in re.finditer(r"(['\"])(?P<value>.*?)(?:\1)", args):
            candidates.append(normalize_path_literal(quote_match.group("value")))
        paths.extend(path for path in candidates if existing_file_path(path, workdir))

    return paths


def source_address(value):
    """Filter UTM keys without re-encoding retained URL components."""
    from urllib.parse import unquote, urlsplit
    try:
        url = urlsplit(value)
        if url.scheme not in ("https", "http") or not url.hostname:
            return ""
    except ValueError:
        return ""
    main, anchor, fragment = value.partition("#")
    base, sep, query = main.partition("?")
    if not sep:
        return value
    fields = query.split("&")
    kept = [field for field in fields
            if not unquote(field.partition("=")[0]).casefold().startswith("utm_")]
    return base + ("?" + "&".join(kept) if kept else "") + anchor + fragment


def web_targets(data):
    if isinstance(data, str):
        data = {"query": data}
    if not isinstance(data, dict):
        return
    action = data.get("action")
    if isinstance(action, dict):
        yield from web_targets(action)
        if action.get("type") or action.get("query") or action.get("queries"):
            return
    mode = str(data.get("type", "")).lower()
    for key, value in data.items():
        key = key.lower()
        for item in value if isinstance(value, list) else [value]:
            if key == "query" and data.get("queries"):
                continue
            if key in {"search_query", "image_query", "literature_search_query", "open", "find", "click"}:
                if isinstance(item, dict):
                    yield from web_targets(item)
                elif isinstance(item, str) and key == "search_query":
                    yield "WEB SEARCH", item
            elif isinstance(item, str):
                if key in {"q", "query", "queries", "searchquery", "search_term"} and mode in ("", "search"):
                    yield "WEB SEARCH", item
                elif key in {"url", "ref_id", "uri"}:
                    if source_address(item):
                        yield "URL READ", item
                    elif re.fullmatch(r"turn\d+[a-z]+\d+", item):
                        yield "WEB REFERENCE", item


def patch_targets(patch):
    for line in patch.splitlines():
        for prefix, label in (("*** Add File: ", "FILE CREATE"), ("*** Update File: ", "FILE MODIFY"),
                              ("*** Move to: ", "FILE MOVE TO"), ("*** Delete File: ", "FILE DELETE")):
            if line.startswith(prefix):
                yield label, line[len(prefix):]


def literal_calls(code):
    """Recognize literal arguments only. Skip strings and comments outside calls."""
    tokens = re.finditer(r"""//[^\n]*|/\*.*?\*/|(["'`])(?:\\.|(?!\1).)*\1|\btools\.(\w+)\s*\(|[(){}]""", code, re.S)
    name, depth = None, 0
    for m in tokens:
        if m[2] and not name:
            name, start, depth = m[2], m.end(), 1
        elif name:
            if m[2] or m[0] == "(":
                depth += 1
            elif m[0] == ")":
                depth -= 1
                if not depth:
                    yield name, code[start:m.start()].strip()
                    name = None


def nested_fields(body):
    # Mask quoted values before identifying keys. Never evaluate JavaScript.
    pattern = r"""//[^\n]*|/\*.*?\*/|(["'`])(?:\\.|(?!\1).)*\1|(\w+)|([^\s])"""
    tokens = [m[0] for m in re.finditer(pattern, body, re.S) if not m[0].startswith(("//", "/*"))]
    def literal(token):
        if token.startswith("`") and token.endswith("`") and "`" not in token[1:-1]:
            return token[1:-1] if "$" + "{" not in token else None
        return quoted_literal_at(token, 0)[0]
    if len(tokens) == 1:
        yield "input", literal(tokens[0])
    for i in range(len(tokens)-2):
        if tokens[i+1] == ":" and (i == 0 or tokens[i-1] in ("{", ",")):
            key = tokens[i].strip("'\"")
            if i+3 == len(tokens) or tokens[i+3] in (",", "}", "]"):
                yield key, literal(tokens[i+2])


def shell_targets(cmd, workdir):
    # Skip multiline code payloads embedded in a shell script.
    cmd = re.sub(r"""(?ms)@(['"])\s*\r?\n.*?^\1@""", "", cmd)
    cmd = re.sub(r"""(?i)\$env:\w+""", "?", cmd)
    if "<<" in cmd or any(x in cmd for x in ("@'", '@"')):
        return
    variables = powershell_literal_variables(cmd)
    # Split only outside quotes so a value containing "; Get-Content ..." stays data.
    segments = re.finditer(r"""(?:'[^']*'|"[^"]*"|[^'"\r\n;|])+""", cmd)
    for segment in segments:
        part = segment[0]
        part = part.strip()
        if not part or part.startswith(("#", "echo ", "Write-Output ")):
            continue
        if re.match(r"(?i)^(?:Get-Content|gc)\s+-Encoding\s+\S+\s+",part):
            part = re.sub(r"(?i)\s+-Encoding\s+\S+\s+", " ", part, count=1)
        match = re.match(r"(?i)(Get-Content|gc|type|cat|Set-Content|Add-Content|Out-File|New-Item)\s+(.+)", part)
        if match:
            verb, args = match[1].lower(), match[2]
            # Ignore flag-like strings inside text being written or a search pattern.
            flags = re.sub(r"""'[^']*'|"[^"]*" """.strip(), lambda m: " " * len(m[0]), args)
            pos = re.search(r"(?i)(?:^|\s)-(?:LiteralPath|Path|FilePath)\s", flags)
            target = next((v for k in ("LiteralPath", "Path", "FilePath")
                           if pos and (v := argument_after_flag(args[pos.start():], k))), None)
            if not target and not args.startswith("-"):
                target = argument_after_flag("-Path " + args, "Path")
            if target and not target.startswith(("-", "@")):
                if target.startswith("$") and not re.fullmatch(r"\$\w+",target):
                    continue
                path = resolve_powershell_path(target, variables)
                if path:
                    yield ("FILE READ" if verb in {"get-content","gc","type","cat"} else "FILE WRITE"), path
                continue
        if not re.match(r"(?i)^(?:Get-Content|gc|Select-String|rg|type|more)\b", part):
            continue
        for path in shell_read_paths(part, workdir):
            yield "FILE READ", path


def activity_targets(name, args):
    if str(name).lower() in {"web.run","web__run","tools.web__run"}:
        yield from web_targets(args)
        return
    name = str(name).lower().rsplit(".",1)[-1].rsplit("__",1)[-1]
    if name == "apply_patch":
        patch = args.get("patch", args.get("input")) if isinstance(args, dict) else args
        if isinstance(patch, str):
            yield from patch_targets(patch)
    elif name == "exec" and isinstance(args, str):
        for tool, body in literal_calls(args):
            for key, value in nested_fields(body):
                if value:
                    yield from activity_targets(tool, {key:value})
    elif isinstance(args, dict):
        if name in {"web_search", "web_search_call", "web_search_end", "search_web", "web",
                    "open_url", "read_url_content", "web_fetch", "fetch_url", "open_page"}:
            yield from web_targets(args)
        elif name in SHELL_TOOLS or name == "run_command":
            cmd = args.get("cmd") or args.get("command") or args.get("CommandLine")
            if isinstance(cmd, str):
                yield from shell_targets(cmd, args.get("workdir"))
        elif name in DIRECT_FILE_READ_TOOLS | {"view_file", "write_file", "create_file", "edit_file",
                "write_to_file", "replace_file_content", "multi_replace_file_content", "update_file"}:
            label = "FILE READ"
            if name in {"write_file","write_to_file","create_file"}:
                label = "FILE CREATE" if name=="create_file" or args.get("Overwrite") is False else "FILE WRITE"
            elif name in {"edit_file","replace_file_content","multi_replace_file_content","update_file"}:
                label = "FILE MODIFY"
            for key, val in args.items():
                if isinstance(key, str) and key.lower() in READ_PATH_KEYS | {"targetfile","target_file","absolutepath","filepath"}:
                    for path in val if isinstance(val,list) else [val]:
                        if isinstance(path,str):
                            yield label,path


def mark_activity(pending, targets, stamp, status="attempt"):
    count = 0
    for label, target in targets:
        target = target.strip()
        if not target or re.search(r"[\x00-\x1f]", target):
            continue
        if label == "FILE READ" and re.match(r"(?i)^https?://", target):
            label = "URL READ"
        if label.startswith("FILE") and not re.match(r"(?i)^https?://", target):
            if target.startswith(("$","@","data:")) or any(c in target for c in ("|","*","?","$(","=>","{","}")):
                continue
            target = normalize_path_literal(target)
        elif label == "WEB SEARCH":
            target = re.sub(r"(?i)https?://\S+", lambda m: source_address(m[0]), target)
        elif label != "WEB REFERENCE":
            target = source_address(target)
        if not target:
            continue
        suffix = {"success":"", "attempt":" ATTEMPT", "unknown":" OUTCOME UNKNOWN", "failure":" FAILED"}[status]
        pending.setdefault((label + suffix, target),stamp)
        count += 1
    return count


def emit_activity(events, included, pending):
    for (label, target), stamp in pending.items():
        kind = label.lower().replace(" ", "_")
        events.append(dict(timestamp=stamp, label=label, body=target, kind=kind, attrs={}))
        included[kind] += 1
    pending.clear()


def read_result_status(body: str) -> str:
    # Inspect the tool envelope, never a nested "ok" in the file being read.
    parsed = parse_json_string(body)
    if isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], dict):
        parsed = parsed[0]
    if isinstance(parsed, dict):
        if parsed.get("isError") is True or parsed.get("error"):
            return "failure"
        if type(parsed.get("exit_code")) is int:
            return "success" if parsed["exit_code"] == 0 else "failure"
        if isinstance(parsed.get("ok"), bool):
            return "success" if parsed["ok"] else "failure"
        if isinstance(parsed.get("text"), str):
            body = parsed["text"]
    match = re.search(r"(?im)^(?:Exit code:|Process exited with code:?)\s*(-?\d+)\s*$",
                      body.split("\nOutput:", 1)[0])
    if match:
        return "success" if int(match[1]) == 0 else "failure"
    return "unknown"


def tool_results(records: list[dict[str, Any]]) -> dict[str, str]:
    results: dict[str, str] = {}
    for record in records:
        if record.get("type") != "response_item":
            continue
        payload = record.get("payload")
        if not isinstance(payload, dict) or payload.get("type") not in {
            "custom_tool_call_output",
            "function_call_output",
        }:
            continue
        call_id = str(payload.get("call_id") or "")
        if not call_id:
            continue
        body, _ = render_value(payload.get("output", ""))
        status = read_result_status(body)
        results[call_id] = status if results.get(call_id, status) == status else "unknown"
    return results


def message_body(
    payload: dict[str, Any],
    *,
    omit_injected_user_parts: bool = False,
) -> tuple[str, int, int]:
    content = payload.get("content")
    if omit_injected_user_parts and isinstance(content, str):
        content = [{"text": content}]
    if not isinstance(content, list):
        text, removed = render_value(content if content is not None else "")
        return text, removed, 0

    parts: list[str] = []
    removed = 0
    injected_removed = 0
    for item in content:
        if isinstance(item, dict):
            if item.get("type") in ("reasoning", "thinking", "redacted_thinking", "system", "developer"):
                injected_removed += 1
                continue
            if is_binary_node(item):
                text, count = render_value(item)
                parts.append(text)
                removed += count
                continue
            text_value = item.get("text")
            if not isinstance(text_value, str):
                text_value = item.get("output_text")
            if isinstance(text_value, str):
                if omit_injected_user_parts:
                    cleaned = clean_user(text_value)
                    injected_removed += int(cleaned != text_value)
                    if not cleaned.strip():
                        continue
                    text_value = cleaned
                parts.append(text_value)
                continue
        text, count = render_value(item)
        parts.append(text)
        removed += count
    return "\n\n".join(parts), removed, injected_removed


def message_turn_id(payload: dict[str, Any]) -> str | None:
    metadata = payload.get("internal_chat_message_metadata_passthrough")
    if not isinstance(metadata, dict) or not metadata.get("turn_id"):
        return None
    return str(metadata["turn_id"])


def canonical_replay_body(record: dict[str, Any]) -> str | None:
    payload = record.get("payload")
    if (
        record.get("type") != "response_item"
        or not isinstance(payload, dict)
        or payload.get("type") != "message"
        or payload.get("role") != "user"
    ):
        return None
    body, _, _ = message_body(payload, omit_injected_user_parts=True)
    normalized = body.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
    return normalized if normalized else None


def substantive_user_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [record for record in records if canonical_replay_body(record) is not None]


def turn_is_structurally_unfinished(
    records: list[dict[str, Any]],
    user_record: dict[str, Any],
) -> bool:
    payload = user_record.get("payload")
    if not isinstance(payload, dict):
        return False
    turn_id = message_turn_id(payload)
    if not turn_id:
        return False

    try:
        user_index = records.index(user_record)
    except ValueError:
        return False

    turn_was_observed = False
    for record in records:
        record_payload = record.get("payload")
        if not isinstance(record_payload, dict):
            continue
        if str(record_payload.get("turn_id") or "") == turn_id and (
            record.get("type") == "turn_context"
            or (
                record.get("type") == "event_msg"
                and record_payload.get("type") == "task_started"
            )
        ):
            turn_was_observed = True
            break
    if not turn_was_observed:
        return False

    for record in records[user_index + 1 :]:
        record_payload = record.get("payload")
        if not isinstance(record_payload, dict):
            continue
        if record.get("type") != "response_item" or record_payload.get("type") != "message":
            continue
        role = record_payload.get("role")
        if role == "user" and canonical_replay_body(record) is not None:
            return False
        if role != "assistant":
            continue
        phase = str(record_payload.get("phase") or "")
        assistant_turn_id = message_turn_id(record_payload)
        if phase == "final_answer":
            return False
        if assistant_turn_id == turn_id and phase not in {"commentary"}:
            return False
    return True


def begins_with_replayed_user_message(
    records: list[dict[str, Any]],
    expected_body: str,
) -> dict[str, Any] | None:
    for record in records:
        payload = record.get("payload")
        if record.get("type") != "response_item" or not isinstance(payload, dict):
            continue
        if payload.get("type") != "message":
            continue
        role = payload.get("role")
        if role == "user":
            body = canonical_replay_body(record)
            if body is None:
                continue
            return record if body == expected_body else None
        if role == "assistant":
            return None
    return None


def proven_rollout_replays(
    sources: list[dict[str, Any]],
) -> set[tuple[str, int]]:
    replayed: set[tuple[str, int]] = set()
    for previous, current in zip(sources, sources[1:]):
        previous_users = substantive_user_records(previous["records"])
        if not previous_users:
            continue
        previous_user = previous_users[-1]
        previous_body = canonical_replay_body(previous_user)
        if previous_body is None or not turn_is_structurally_unfinished(
            previous["records"], previous_user
        ):
            continue

        current_user = begins_with_replayed_user_message(current["records"], previous_body)
        if current_user is None:
            continue
        previous_payload = previous_user.get("payload")
        current_payload = current_user.get("payload")
        if not isinstance(previous_payload, dict) or not isinstance(current_payload, dict):
            continue
        previous_turn_id = message_turn_id(previous_payload)
        current_turn_id = message_turn_id(current_payload)
        if not previous_turn_id or not current_turn_id or previous_turn_id == current_turn_id:
            continue
        current_turn_observed = any(
            isinstance(record.get("payload"), dict)
            and str(record["payload"].get("turn_id") or "") == current_turn_id
            and (
                record.get("type") == "turn_context"
                or (
                    record.get("type") == "event_msg"
                    and record["payload"].get("type") == "task_started"
                )
            )
            for record in current["records"]
        )
        if not current_turn_observed:
            continue

        replayed.add(
            (
                str(current["path"]),
                int(current_user.get("_source_line") or 0),
            )
        )
    return replayed


def event_key(kind: str, payload: dict[str, Any]) -> tuple[str, str] | None:
    identifier = payload.get("id")
    if not identifier and kind in {
        "custom_tool_call",
        "custom_tool_call_output",
        "function_call",
        "function_call_output",
    }:
        identifier = payload.get("call_id")
    if identifier:
        return kind, str(identifier)
    return None


def response_event(
    record: dict[str, Any],
    excluded: Counter[str],
    *,
    full: bool,
) -> dict[str, Any] | None:
    payload = record.get("payload")
    if not isinstance(payload, dict):
        excluded["malformed_response_item"] += 1
        return None
    kind = str(payload.get("type") or "")
    if kind not in ALLOWED_RESPONSE_ITEMS:
        excluded[f"response_item:{kind or 'unknown'}"] += 1
        return None

    timestamp = str(record.get("timestamp") or "")
    attrs: dict[str, Any] = {}
    body = ""
    binary_count = 0
    injected_count = 0
    label = kind.upper()

    if kind == "message":
        role = str(payload.get("role") or "")
        if role not in {"user", "assistant"}:
            excluded[f"message_role:{role or 'unknown'}"] += 1
            return None
        label = "USER MESSAGE" if role == "user" else "ASSISTANT MESSAGE"
        if full:
            attrs["message_id"] = payload.get("id")
        body, binary_count, injected_count = message_body(
            payload,
            omit_injected_user_parts=role == "user",
        )
    elif kind == "agent_message":
        label = "SUBAGENT MESSAGE"
        keys = ("id", "author", "recipient") if full else ("author", "recipient")
        for key in keys:
            if payload.get(key) is not None:
                attrs[key] = payload[key]
        body, binary_count, injected_count = message_body(payload)
    elif kind in {"custom_tool_call", "function_call"}:
        label = "TOOL CALL"
        keys = ("id", "call_id", "namespace", "name", "status") if full else ("call_id", "namespace", "name")
        for key in keys:
            if payload.get(key) is not None:
                attrs[key] = payload[key]
        argument_key = "input" if kind == "custom_tool_call" else "arguments"
        body, binary_count = render_value(payload.get(argument_key, ""))
    else:
        label = "TOOL RESULT"
        keys = ("id", "call_id") if full else ("call_id",)
        for key in keys:
            if payload.get(key) is not None:
                attrs[key] = payload[key]
        body, binary_count = render_value(payload.get("output", ""))

    if binary_count:
        excluded["binary_content_blocks"] += binary_count
    if injected_count:
        excluded["injected_user_content_parts"] += injected_count
    if kind == "message" and not body.strip() and injected_count:
        excluded["empty_after_injected_content_removal"] += 1
        return None
    if full:
        if record.get("_source_rollout"):
            attrs["source_rollout"] = record["_source_rollout"]
        if record.get("_source_line"):
            attrs["source_line"] = record["_source_line"]
    return {
        "timestamp": timestamp,
        "label": label,
        "attrs": attrs,
        "body": body,
        "dedupe_key": event_key(kind, payload),
        "kind": kind,
    }


def technical_event(record: dict[str, Any], *, full: bool) -> dict[str, Any] | None:
    payload = record.get("payload")
    if record.get("type") == "compacted":
        # Never copy replacement_history, which can include private context.
        summary = payload.get("message") if isinstance(payload, dict) else None
        payload = {"type": "context_compacted"}
    else:
        summary = None
    if not isinstance(payload, dict):
        return None
    kind = str(payload.get("type") or "")
    fields = (
        FULL_TECHNICAL_EVENT_FIELDS.get(kind)
        if full
        else COMPACT_TECHNICAL_EVENT_FIELDS.get(kind)
    )
    if fields is None:
        return None
    selected = {key: payload[key] for key in fields if payload.get(key) is not None}
    body = json.dumps(selected, ensure_ascii=False, indent=2, sort_keys=True) if selected else ""
    if isinstance(summary, str) and summary.strip():
        body = summary.strip()
    attrs: dict[str, Any] = {}
    if full:
        if record.get("_source_rollout"):
            attrs["source_rollout"] = record["_source_rollout"]
        if record.get("_source_line"):
            attrs["source_line"] = record["_source_line"]
    return {
        "timestamp": str(record.get("timestamp") or ""),
        "label": "CONTEXT COMPACTED: SUMMARY" if summary and body else (f"TECHNICAL EVENT: {kind}" if full else "CONTEXT COMPACTED"),
        "attrs": attrs,
        "body": body,
        "dedupe_key": None,
        "kind": f"event_msg:{kind}",
    }


def collect_events(
    records: list[dict[str, Any]],
    *,
    full: bool,
) -> tuple[list[dict[str, Any]], Counter[str], Counter[str]]:
    if not full:
        return collect_transcript_events(records)

    events: list[dict[str, Any]] = []
    excluded: Counter[str] = Counter()
    included: Counter[str] = Counter()
    seen: set[tuple[str, str]] = set()

    for record in records:
        outer_type = record.get("type")
        event: dict[str, Any] | None = None
        if outer_type == "response_item":
            event = response_event(record, excluded, full=full)
        elif outer_type in {"event_msg", "compacted"}:
            event = technical_event(record, full=full)
            if event is None:
                payload = record.get("payload")
                kind = payload.get("type") if isinstance(payload, dict) else "unknown"
                excluded[f"event_msg:{kind}"] += 1
        elif outer_type not in {"session_meta", "turn_context"}:
            excluded[f"record:{outer_type or 'unknown'}"] += 1

        if event is None:
            continue
        key = event.pop("dedupe_key")
        if key is not None and key in seen:
            excluded["structural_duplicates"] += 1
            continue
        if key is not None:
            seen.add(key)
        included[event["kind"]] += 1
        events.append(event)
    return events, included, excluded


def collect_transcript_events(
    records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], Counter[str], Counter[str]]:
    events: list[dict[str, Any]] = []
    excluded: Counter[str] = Counter()
    included: Counter[str] = Counter()
    seen: set[tuple[str, str]] = set()
    results = tool_results(records)
    pending = {}
    patch_results = {p.get("call_id") for r in records if r.get("type") == "event_msg"
                     and isinstance((p := r.get("payload")),dict) and p.get("type") == "patch_apply_end"
                     and p.get("call_id") and p.get("changes")}

    def flush_activity():
        emit_activity(events, included, pending)

    for record in records:
        outer_type = record.get("type")
        if outer_type == "response_item":
            payload = record.get("payload")
            if not isinstance(payload, dict):
                excluded["malformed_response_item"] += 1
                continue
            kind = str(payload.get("type") or "")
            if record.get("_collapse_replayed_user"):
                flush_activity()
                events.append(
                    {
                        "timestamp": str(record.get("timestamp") or ""),
                        "label": "ROLLOUT RESUMED",
                        "attrs": {},
                        "body": "",
                        "kind": "rollout_resumed_marker",
                    }
                )
                included["rollout_resumed_marker"] += 1
                excluded["proven_replayed_user_message"] += 1
                continue
            stamp = str(record.get("timestamp") or "")
            if kind == "web_search_call":
                mark_activity(pending, web_targets(payload), stamp)
                continue
            if kind in {"custom_tool_call", "function_call"}:
                name = str(payload.get("name") or "")
                args = tool_argument_value(kind, payload)
                if name.endswith("apply_patch") and payload.get("call_id") in patch_results:
                    continue
                targets = list(activity_targets(name, args))
                status = results.get(str(payload.get("call_id") or ""), "attempt")
                short = name.rsplit(".",1)[-1].rsplit("__",1)[-1]
                if short in SHELL_TOOLS or short == "exec" or len(targets) > 1:
                    if status != "attempt":
                        status = "unknown"
                if not mark_activity(pending, targets, stamp, status):
                    excluded["other_tool_call"] += 1
                continue
            if kind in {"custom_tool_call_output", "function_call_output"}:
                excluded["tool_result"] += 1
                continue
            event = response_event(record, excluded, full=False)
        elif outer_type in {"event_msg", "compacted"}:
            payload = record.get("payload") or {}
            if outer_type == "event_msg" and payload.get("type") == "web_search_end":
                mark_activity(pending, web_targets(payload), str(record.get("timestamp") or ""))
                continue
            if outer_type == "event_msg" and payload.get("type") == "patch_apply_end":
                labels = {"add": "FILE CREATE", "update": "FILE MODIFY", "delete": "FILE DELETE"}
                changes = payload.get("changes")
                if isinstance(changes, dict):
                    for path, change in changes.items():
                        if isinstance(change, dict):
                            label = labels.get(change.get("type"), "FILE WRITE")
                            status = "success" if payload.get("success") is True else "unknown"
                            mark_activity(pending, [(label,path)], str(record.get("timestamp") or ""),status)
                continue
            event = technical_event(record, full=False)
            if event is None:
                payload = record.get("payload")
                kind = payload.get("type") if isinstance(payload, dict) else "unknown"
                excluded[f"event_msg:{kind}"] += 1
        elif outer_type in {"session_meta", "turn_context"}:
            continue
        else:
            excluded[f"record:{outer_type or 'unknown'}"] += 1
            continue

        if event is None:
            continue
        key = event.pop("dedupe_key")
        if key is not None and key in seen:
            excluded["structural_duplicates"] += 1
            continue
        if key is not None:
            seen.add(key)
        flush_activity()
        included[event["kind"]] += 1
        events.append(event)

    flush_activity()
    return events, included, excluded


def call_records(records: list[dict[str, Any]], call_id: str) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    for record in records:
        if record.get("type") != "response_item":
            continue
        payload = record.get("payload")
        if not isinstance(payload, dict):
            continue
        if str(payload.get("call_id") or "") != call_id:
            continue
        if payload.get("type") in {
            "custom_tool_call",
            "custom_tool_call_output",
            "function_call",
            "function_call_output",
        }:
            matches.append(record)
    return matches


def call_pair_status(records: list[dict[str, Any]]) -> tuple[bool, list[str]]:
    record_types = {
        str(record.get("payload", {}).get("type") or "")
        for record in records
        if isinstance(record.get("payload"), dict)
    }
    missing_parts: list[str] = []
    if not record_types.intersection({"custom_tool_call", "function_call"}):
        missing_parts.append("call")
    if not record_types.intersection({"custom_tool_call_output", "function_call_output"}):
        missing_parts.append("result")
    return not missing_parts, missing_parts


def collect_call_events(
    records: list[dict[str, Any]],
    call_id: str,
) -> tuple[list[dict[str, Any]], Counter[str], Counter[str], bool, list[str]]:
    selected = call_records(records, call_id)
    if not selected:
        raise RuntimeError(f"No supported tool call or result found for Call ID {call_id}")
    pair_complete, missing_parts = call_pair_status(selected)

    events: list[dict[str, Any]] = []
    included: Counter[str] = Counter()
    excluded: Counter[str] = Counter()
    for record in selected:
        event = response_event(record, excluded, full=True)
        if event is None:
            continue
        event.pop("dedupe_key", None)
        included[event["kind"]] += 1
        events.append(event)
    if not events:
        raise RuntimeError(f"No exportable tool details found for Call ID {call_id}")
    return events, included, excluded, pair_complete, missing_parts


def latest_turn_context(records: list[dict[str, Any]], *, full: bool = True) -> dict[str, Any]:
    del full  # Context stays minimal even in full exports; developer policy is never export data.
    allowed = ("cwd", "workspace_roots", "current_date", "timezone")
    for record in reversed(records):
        if record.get("type") != "turn_context" or not isinstance(record.get("payload"), dict):
            continue
        payload = record["payload"]
        return {key: payload[key] for key in allowed if payload.get(key) is not None}
    return {}


def first_workspace_root(records: list[dict[str, Any]]) -> Path | None:
    roots = latest_turn_context(records).get("workspace_roots")
    if isinstance(roots, list):
        for raw in roots:
            if isinstance(raw, str) and raw.strip():
                path = Path(raw).expanduser()
                if path.exists() and path.is_dir():
                    return path
    return None


def git_root_from_context(records: list[dict[str, Any]]) -> Path | None:
    raw_cwd = latest_turn_context(records).get("cwd")
    if not isinstance(raw_cwd, str) or not raw_cwd.strip():
        return None
    cwd = Path(raw_cwd).expanduser()
    if not cwd.exists():
        return None
    try:
        completed = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    value = completed.stdout.strip()
    path = Path(value) if value else None
    return path if path and path.exists() and path.is_dir() else None


def persistent_output_dir(records: list[dict[str, Any]], explicit: str | None) -> tuple[Path, str]:
    if explicit:
        path = Path(explicit).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        return path, "explicit"
    workspace = first_workspace_root(records)
    if workspace:
        return workspace, "workspace_root"
    git_root = git_root_from_context(records)
    if git_root:
        return git_root, "git_root"
    desktop = Path.home() / "Desktop"
    return (desktop if desktop.is_dir() else Path.home()), "desktop"


def temporary_output_dir() -> Path:
    path = Path(tempfile.gettempdir()) / TEMP_SUBDIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-")
    return cleaned or "thread"


def build_export_text(
    *,
    thread_id: str,
    rollout_paths: list[Path],
    coverage_status: str,
    candidate_failures: list[dict[str, Any]],
    first_event_timestamp: str | None,
    last_event_timestamp: str | None,
    message_count: int,
    events: list[dict[str, Any]],
    included: Counter[str],
    excluded: Counter[str],
    invalid_line_count: int,
    context: dict[str, Any],
    full: bool,
    extracted_call_id: str | None = None,
    pair_complete: bool | None = None,
    missing_parts: list[str] | None = None,
) -> str:
    source_lines = [f"Sources ({len(rollout_paths)}):"]
    source_lines.extend(f"- {path}" for path in rollout_paths)
    coverage_lines = [
        f"Coverage status: {coverage_status}",
        f"Messages: {message_count}",
        f"First event timestamp: {first_event_timestamp or 'unavailable'}",
        f"Last event timestamp: {last_event_timestamp or 'unavailable'}",
        *source_lines,
    ]
    if candidate_failures:
        coverage_lines.extend(
            [
                f"Candidate failures ({len(candidate_failures)}):",
                json.dumps(candidate_failures, ensure_ascii=False, indent=2, sort_keys=True),
            ]
        )

    if not full:
        lines = [
            "Codex conversation recovery transcript",
            f"Thread ID: {thread_id}",
            *coverage_lines,
            f"Exported: {datetime.now().astimezone().isoformat(timespec='seconds')}",
            "Coverage: user, assistant, and subagent messages; context-compaction markers; "
            "and recognizable file actions, web queries and requested URLs in order.",
            "Repeated markers may be grouped between messages. "
            "Other tool calls and all tool results are omitted.",
            "System/developer messages, hidden reasoning, injected environment blocks, token telemetry, "
            "unknown internal records, and typed binary content are excluded.",
            "No model-based summarization, relevance filtering, or semantic rewriting was applied.",
        ]
        if invalid_line_count:
            lines.append(f"Warning: unreadable JSONL lines skipped: {invalid_line_count}")
        if context:
            lines.extend(
                [
                    "Latest observable thread context:",
                    json.dumps(context, ensure_ascii=False, indent=2, sort_keys=True),
                ]
            )
        lines.append("")
        for event in events:
            lines.append(f"[{event['label']}]" + clock_label(event.get("timestamp")))
            if event["body"]:
                lines.append(event["body"])
            lines.append("")
        return "\n".join(lines)

    if extracted_call_id:
        title = "Codex extracted tool records"
        coverage = f"the supported tool records matching Call ID {extracted_call_id}."
    elif full:
        title = "Codex full technical observable work export"
        coverage = (
            "user and assistant messages, supported tool calls and full textual tool results, "
            "subagent messages, and selected technical events from the verified local rollout."
        )
    lines = [
        title,
        f"Thread ID: {thread_id}",
        *coverage_lines,
        f"Exported: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"Events: {len(events)}",
        f"Coverage: {coverage}",
        "Excluded by deterministic record type: system/developer messages, hidden reasoning, "
        "token telemetry, unknown internal records, and explicitly typed binary content.",
        "No model-based summarization, relevance filtering, or semantic deduplication was applied.",
        f"Unreadable JSONL lines skipped: {invalid_line_count}",
        f"Included record counts: {json.dumps(dict(included), ensure_ascii=False, sort_keys=True)}",
        f"Excluded record counts: {json.dumps(dict(excluded), ensure_ascii=False, sort_keys=True)}",
    ]
    if extracted_call_id:
        if pair_complete is None or missing_parts is None:
            raise RuntimeError("Extracted call metadata is incomplete")
        lines.extend(
            [
                f"pair_complete: {str(pair_complete).lower()}",
                f"missing_parts: {', '.join(missing_parts) if missing_parts else 'none'}",
            ]
        )
    if context:
        lines.extend(
            [
                "Latest observable thread context:",
                json.dumps(context, ensure_ascii=False, indent=2, sort_keys=True),
            ]
        )
    lines.append("")

    for index, event in enumerate(events, start=1):
        header = f"[{index:06d}]"
        if event["timestamp"]:
            header += clock_label(event["timestamp"])
        header += f"[{event['label']}]"
        attrs = event["attrs"]
        if attrs:
            attr_text = " ".join(
                f"{key}={json.dumps(value, ensure_ascii=False)}"
                for key, value in attrs.items()
                if value is not None
            )
            if attr_text:
                header += f" {attr_text}"
        lines.extend([header, event["body"], ""])
    return "\n".join(lines)


def create_output_path(thread_id: str, temporary: bool, output_dir: Path) -> Path:
    if temporary:
        descriptor, raw_path = tempfile.mkstemp(
            prefix=EXPORT_PREFIX,
            suffix=".txt",
            dir=output_dir,
            text=True,
        )
        os.close(descriptor)
        return Path(raw_path)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    return output_dir / f"{EXPORT_PREFIX}{safe_filename(thread_id)}-{timestamp}.txt"


def cleanup_export(raw_path: str) -> dict[str, Any]:
    path = Path(raw_path).expanduser().resolve()
    temp_root = temporary_output_dir().resolve()
    allowed_prefix = path.name.startswith(EXPORT_PREFIX) or path.name.startswith(ANTIGRAVITY_EXPORT_PREFIX)
    if path.parent != temp_root or not allowed_prefix or path.suffix != ".txt":
        raise RuntimeError(f"Refusing to delete a path outside the managed temporary export directory: {path}")
    if not path.exists():
        return {"ok": True, "deleted": False, "output_path": str(path), "reason": "already_missing"}
    path.unlink()
    return {"ok": True, "deleted": True, "output_path": str(path)}


def clean_user(text):
    text = re.sub(r"(?s)^\s*# AGENTS\.md instructions.*?</INSTRUCTIONS>", "", text)
    text = re.sub(r"(?s)<(environment_context|recommended_plugins|skill|codex_internal_context|goal_context|subagent_notification|turn_aborted|user_shell_command|external_\w+)\b[^>]*>.*?</\1>", "", text)
    if text.lstrip().startswith("# AGENTS.md instructions") and "<INSTRUCTIONS>" in text:
        return ""
    if text.lstrip().startswith(INJECTED_USER_PART_PREFIXES):
        # A broken header must not consume an explicit following request.
        return text.partition("\n")[2].strip() if text.lstrip().startswith("# AGENTS.md instructions") else ""
    return text


def reduce_legacy(records, failures):
    kept, starts = [], []
    paged = bool(records and records[0].get("ordinal") is not None)
    for r in records:
        p = r.get("payload") or {}
        kind = r.get("type")
        if kind == "session_meta" and r.get("_source_line") == 1:
            paged = paged or p.get("history_mode") == "paginated" or r.get("ordinal") is not None
        if kind == "event_msg" and p.get("type") == "thread_rolled_back":
            n = p.get("num_turns")
            if paged:
                # Paginated migration already projected the surviving turns.
                failures.append(candidate_failure(r["_source_rollout"], "unexpected_paged_rollback"))
            elif type(n) is not int or n < 0 or n > len(starts):
                failures.append(candidate_failure(r["_source_rollout"], "unknown_rollback_boundary"))
                kept.clear()
                starts.clear()
            elif n:
                del kept[starts[-n]:]
                del starts[-n:]
            continue
        if kind == "response_item" and not paged and not r.get("_collapse_replayed_user"):
            meta = p.get("internal_chat_message_metadata_passthrough") or {}
            if (p.get("type") == "agent_message" or
                    (p.get("role") == "user" and canonical_replay_body(r)
                     and not meta.get("realtime_session_end_input"))):
                starts.append(len(kept))
        kept.append(r)
    return kept


def ag_sequence(records):
    # An index alone cannot distinguish a duplicate from a new branch.
    rows, issues, positions = [], [], {}
    replacements = 0
    for i, r in enumerate(records):
        idx = r.get("step_index")
        if type(idx) is not int or idx < 0:
            if not issues or not issues[-1].endswith("missing or invalid index"):
                issues.append(f"record {i+1}: missing or invalid index")
        elif idx in positions:
            at = positions[idx]
            old = rows[at]
            following = records[i+1] if i+1 < len(records) else {}
            def request(item):
                return extract_antigravity_user_request(str(item.get("content") or ""))[0]
            if (r.get("type") == old.get("type") == "USER_INPUT"
                    and r.get("_source_line", i+1) + 1 == following.get("_source_line", i+2)
                    and not any(x.get("_uncertain") for x in rows[at:])
                    and request(r) and request(old) and request(r) != request(old)
                    and any(x.get("type") == "PLANNER_RESPONSE" for x in rows[at+1:])
                    and following.get("step_index") == idx+1
                    and following.get("type") == "PLANNER_RESPONSE"
                    and all(x.get("step_index") == idx+j for j,x in enumerate(rows[at:]))):
                del rows[at:]
                positions = {k:v for k,v in positions.items() if v < at}
                replacements += 1
            else:
                issues.append(f"record {i+1}: ambiguous repeated index {idx}, no automatic deletion")
                for disputed in rows[at:]:
                    disputed["_uncertain"] = True
                r["_uncertain"] = True
        elif rows and type(rows[-1].get("step_index")) is int and idx != rows[-1]["step_index"] + 1:
            issues.append(f"record {i+1}: discontinuity before index {idx}")
        elif not rows and idx != 0:
            issues.append(f"first available index {idx}")
        if type(idx) is int:
            positions.setdefault(idx, len(rows))
        rows.append(r)
    return rows, list(dict.fromkeys(issues)), replacements


def clock_label(value):
    if not value:
        return ""
    raw = str(value)
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if not dt.tzinfo:
        return f" [{raw} (zone unspecified)]"
    return " [" + re.sub(r"[.,]\d+(?=Z|[+-]\d\d:?\d\d$)", "", raw) + "]"


def integrity(source, branch, material, notes):
    return dict(source_status=source, branch_status=branch, material_status=material,
                coverage_notes=list(dict.fromkeys(notes)))


def annotate(content, info):
    title, _, rest = content.partition("\n")
    header = [title, "Source: {source_status} | Branch: {branch_status} | Material: {material_status}".format(**info)]
    header.extend("! " + s for s in info["coverage_notes"])
    if "recovery transcript" in title.lower():
        header.append("Markers show recognized calls only. Web searches are not page reads. Only utm_* query fields omitted. Links may grant access. "
                      "ATTEMPT has no verified result. OUTCOME UNKNOWN cannot establish individual effects.")
    header.append("Historical evidence only. Recheck current agreements and permissions before acting.")
    return "\n".join(header + [rest])


def publish(path, content, temporary):
    # Persistent names are published only after verification. mkstemp already owns temporary paths.
    stage = path
    data = content.encode("utf-8")
    completed = False
    if not temporary:
        fd, name = tempfile.mkstemp(dir=path.parent, suffix=".part")
        os.close(fd)
        stage = Path(name)
    try:
        with stage.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if stage.read_bytes() != data:
            raise OSError("Transcript verification failed")
        if not temporary:
            if os.name == "nt":
                stage.rename(path)  # Windows refuses an existing destination.
            else:
                os.link(stage, path)
        completed = True
        return len(data)
    finally:
        if not temporary or not completed:
            stage.unlink(missing_ok=True)


def material_gaps(events, excluded, full):
    gaps = []
    if not events:
        gaps.append("No supported events in the available sequence.")
    if full:
        calls = Counter(e["attrs"].get("call_id") for e in events if e["label"] == "TOOL CALL")
        results = Counter(e["attrs"].get("call_id") for e in events if e["label"] == "TOOL RESULT")
        if calls != results or None in calls or any(n > 1 for n in calls.values()):
            gaps.append("Tool call/result pairing incomplete or unverifiable.")
    for k, n in excluded.items():
        if k.startswith(("malformed_", "step_type:", "record:")) or (
            k.startswith("response_item:") and k not in {"response_item:reasoning", "response_item:encrypted_content"}
        ):
            gaps.append(f"Skipped {n} unsupported {k} records.")
    return gaps


def export_thread(args: argparse.Namespace) -> dict[str, Any]:
    current = os.environ.get("CODEX_THREAD_ID")
    thread_id = args.thread_id or current
    if not thread_id or (current and thread_id != current):
        raise RuntimeError("Missing or conflicting current Codex thread ID")

    explicit_rollout = bool(args.rollout)
    if explicit_rollout:
        sources, candidate_failures = load_explicit_rollout(
            Path(args.rollout).expanduser(),
            thread_id,
        )
        coverage_status = "single_rollout"
    else:
        sources, candidate_failures = discover_rollouts(thread_id, args.include_archived)
        coverage_status = "partial_thread" if candidate_failures else "complete_thread"

    replayed_user_records = proven_rollout_replays(sources)
    records = merge_rollout_records(sources, replayed_user_records)
    source_status = "unavailable" if not sources else (
        "partial" if any(not x["reason"].startswith("pointer_") for x in candidate_failures) else "read")
    records = reduce_legacy(records, candidate_failures)
    branch = "single_source" if explicit_rollout else ("unverified" if candidate_failures else "resolved")
    if branch == "resolved" and sources[0]["records"][0].get("ordinal") is None:
        branch = "single_legacy_source"
    notes = [f"{Path(x['path']).name}: {x['reason']}" for x in candidate_failures]
    if branch == "single_legacy_source":
        notes.append("Single legacy journal. No independent verification of the UI state.")
    if explicit_rollout:
        notes.append("Single selected source. Active thread and inherited history not verified.")
    if branch == "unverified":
        notes.append("Branch uncertain. Do not treat disputed turns as current decisions.")

    rollout_paths = [Path(source["path"]) for source in sources]
    invalid_line_count = sum(int(source["invalid_line_count"]) for source in sources)
    first_event_timestamp, last_event_timestamp = record_time_bounds(records)

    extracted_call_id = args.extract_call
    full = bool(args.full or extracted_call_id)
    pair_complete: bool | None = None
    missing_parts: list[str] | None = None
    if extracted_call_id:
        events, included, excluded, pair_complete, missing_parts = collect_call_events(records, extracted_call_id)
    else:
        events, included, excluded = collect_events(records, full=full)
    gaps = material_gaps(events, excluded, full)
    if not extracted_call_id and not any(e["kind"] in {"message", "agent_message"} for e in events):
        gaps.append("No conversation messages available.")
    if extracted_call_id and not pair_complete:
        gaps.append("Missing call parts: " + ", ".join(missing_parts))
    if gaps or candidate_failures:
        coverage_status = "single_rollout" if explicit_rollout else "partial_thread"
    info = integrity(source_status, branch, "partial" if gaps or candidate_failures else "supported", notes + gaps)
    message_count = sum(event["kind"] in {"message", "agent_message"} for event in events)

    if args.temporary:
        if args.output_dir:
            raise RuntimeError("--output-dir cannot be combined with --temporary")
        out_dir = temporary_output_dir()
        out_location = "system_temp"
    else:
        out_dir, out_location = persistent_output_dir(records, args.output_dir)
    content = build_export_text(
        thread_id=thread_id,
        rollout_paths=rollout_paths,
        coverage_status=coverage_status,
        candidate_failures=candidate_failures,
        first_event_timestamp=first_event_timestamp,
        last_event_timestamp=last_event_timestamp,
        message_count=message_count,
        events=events,
        included=included,
        excluded=excluded,
        invalid_line_count=invalid_line_count,
        context=latest_turn_context(records, full=full),
        full=full,
        extracted_call_id=extracted_call_id,
        pair_complete=pair_complete,
        missing_parts=missing_parts,
    )
    content = annotate(content, info)
    output_path = create_output_path(thread_id, args.temporary, out_dir).absolute()
    byte_count = publish(output_path, content, args.temporary)
    char_count = len(content)
    result = {
        **info,
        "ok": True,
        "temporary": bool(args.temporary),
        "export_kind": "call_details" if extracted_call_id else ("full" if full else "transcript"),
        "extracted_call_id": extracted_call_id,
        "thread_id": thread_id,
        "coverage_status": coverage_status,
        "rollout_count": len(rollout_paths),
        "rollout_paths": [str(path) for path in rollout_paths],
        "rollout_path": str(rollout_paths[0]) if len(rollout_paths) == 1 else None,
        "candidate_failures": candidate_failures,
        "first_event_timestamp": first_event_timestamp,
        "last_event_timestamp": last_event_timestamp,
        "message_count": message_count,
        "output_path": str(output_path),
        "output_location": out_location,
        "event_count": len(events),
        "included_record_counts": dict(included),
        "excluded_record_counts": dict(excluded),
        "skipped_invalid_records": invalid_line_count,
        "byte_count": byte_count,
        "character_count": char_count,
        "estimated_token_count": math.ceil(char_count / 4),
        "coverage_warning": (
            "The export is partial because one or more rollout candidates could not be read or included."
            if coverage_status == "partial_thread"
            else (
                "This export intentionally covers one explicitly selected rollout, not the complete thread."
                if coverage_status == "single_rollout"
                else (
                    "The recovery transcript preserves messages and source/action markers in their "
                    "chronological positions. Other tool calls and all tool results are omitted; request a full "
                    "technical export when those details are required."
                    if not full
                    else "The export preserves supported observable work but deterministically excludes "
                    "system/developer messages, hidden reasoning, unknown internal records, and typed binary content."
                )
            )
        ),
    }
    if info["coverage_notes"]:
        result["coverage_warning"] = " ".join(info["coverage_notes"])
    if extracted_call_id:
        result["pair_complete"] = pair_complete
        result["missing_parts"] = missing_parts
    return result



ANTIGRAVITY_EXPORT_PREFIX = "antigravity-conversation-export-"


def antigravity_app_data_dir() -> Path:
    raw = os.environ.get("ANTIGRAVITY_APP_DATA_DIR")
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".gemini" / "antigravity"


def antigravity_conversation_id(args: argparse.Namespace) -> str | None:
    if args.thread_id:
        return args.thread_id
    return os.environ.get("ANTIGRAVITY_CONVERSATION_ID")


def discover_antigravity_log(conv_id: str) -> tuple[Path, bool]:
    log_dir = antigravity_app_data_dir() / "brain" / conv_id / ".system_generated" / "logs"
    full_log = log_dir / "transcript_full.jsonl"
    compact_log = log_dir / "transcript.jsonl"
    if full_log.exists():
        return full_log, True
    if compact_log.exists():
        return compact_log, False
    raise FileNotFoundError(f"No transcript found for Antigravity conversation {conv_id} in {log_dir}")


def extract_antigravity_user_request(text: str) -> tuple[str, str | None]:
    context_summary = None
    summary_match = re.search(r"<CONTEXT_SUMMARY>(.*?)</CONTEXT_SUMMARY>", text, re.DOTALL)
    if summary_match:
        context_summary = summary_match.group(1).strip()

    requests = re.findall(r"<USER_REQUEST>(.*?)</USER_REQUEST>", text, re.DOTALL)
    if requests:
        # Outside explicit request envelopes the host may include private context.
        return "\n\n".join(clean_user(x).strip() for x in requests), context_summary

    cleaned = text
    if summary_match:
        cleaned = cleaned.replace(summary_match.group(0), "")

    strip_tags = [
        "ADDITIONAL_METADATA",
        "USER_SETTINGS_CHANGE",
        "SUBAGENT_NOTIFICATION",
        "identity",
        "user_rules",
        "system_instructions",
        "developer_instructions",
        "system_prompt",
        "skills",
        "subagents",
        "artifacts",
        "conversation_transcript",
    ]
    for tag in strip_tags:
        cleaned = re.sub(rf"<{tag}>.*?</{tag}>", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"<RULE\[.*?\]>.*?</RULE\[.*?\]>", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"</?USER_REQUEST>", "", cleaned)
    cleaned = clean_user(cleaned)
    return cleaned.strip(), context_summary


def collect_antigravity_events(
    records: list[dict[str, Any]],
    *,
    full: bool,
) -> tuple[list[dict[str, Any]], Counter[str], Counter[str]]:
    events: list[dict[str, Any]] = []
    included: Counter[str] = Counter()
    excluded: Counter[str] = Counter()

    pending = {}

    def flush_reads():
        emit_activity(events, included, pending)

    for data in records:
        step_idx = data.get("step_index")
        step_type = str(data.get("type") or "")
        created_at = str(data.get("created_at") or "")

        if data.get("_uncertain"):
            flush_reads()
            events.append(dict(label="DISPUTED STEP", body=f"Index {step_idx}. Do not rely on this step as current.",
                               timestamp=created_at, attrs={}))
        if step_type == "USER_INPUT":
            flush_reads()
            raw = str(data.get("content") or "")
            clean_req, summary = extract_antigravity_user_request(raw)
            if summary is not None:
                events.append({"label": "CONTEXT COMPACTED: SUMMARY" if summary else "CONTEXT COMPACTED", "body": summary, "timestamp": created_at, "attrs": {}})
                included["context_compacted"] += 1
            if clean_req:
                events.append({"label": "USER MESSAGE", "body": clean_req, "timestamp": created_at, "attrs": {}})
                included["user_message"] += 1
            else:
                excluded["empty_user_message"] += 1

        elif step_type == "PLANNER_RESPONSE":
            for tc in data.get("tool_calls") or []:
                if not isinstance(tc, dict):
                    excluded["malformed_tool_call"] += 1
                    continue
                name = tc.get("name")
                args = tc.get("args", {})
                if full:
                    body, _ = render_value(args)
                    events.append(dict(label="TOOL CALL", body=body, timestamp=created_at,
                                       attrs={"step": step_idx, "name": name, "call_id": tc.get("id")}))
                    included["tool_call"] += 1
                    continue
                if isinstance(args, str):
                    args = parse_json_string(args) or args
                if not mark_activity(pending, activity_targets(name, args), created_at):
                    excluded[f"tool_call:{name}"] += 1

            if data.get("content") and str(data["content"]).strip():
                flush_reads()
                events.append({"label": "ASSISTANT MESSAGE", "body": render_value(data["content"])[0].strip(), "timestamp": created_at, "attrs": {}})
                included["assistant_message"] += 1

        elif full and step_type in {"GENERIC", "ERROR_MESSAGE"}:
            body, _ = render_value(data.get("error") or data.get("content") or "")
            events.append(dict(label="TOOL RESULT", body=body, timestamp=created_at,
                               attrs={"step": step_idx, "call_id": data.get("call_id")}))
            included["tool_result"] += 1
        elif step_type == "SYSTEM_MESSAGE":
            content = str(data.get("content") or "")
            match = re.search(r"sender=([^\s]+)", content)
            if match:
                sender = match.group(1)
                if "/task-" in sender or sender.lower() in {"system", "developer"} or "content=" not in content:
                    excluded["system_message_noise"] += 1
                else:
                    flush_reads()
                    sub_match = re.search(r"content=(.*)", content, re.DOTALL)
                    sub_body = sub_match.group(1).strip() if sub_match else content
                    events.append({"label": f"SUBAGENT MESSAGE (sender: {sender})", "body": sub_body, "timestamp": created_at, "attrs": {}})
                    included["subagent_message"] += 1
            else:
                excluded["system_message_noise"] += 1
        else:
            if step_type not in {"GENERIC", "ERROR_MESSAGE", "THINKING", "SYSTEM_MESSAGE"}:
                excluded[f"step_type:{step_type}"] += 1

    flush_reads()
    return events, included, excluded


def build_antigravity_export_text(
    conv_id: str,
    log_path: Path,
    coverage_status: str,
    events: list[dict[str, Any]],
    included: Counter[str],
    excluded: Counter[str],
    *,
    full: bool,
) -> str:
    timestamp_now = datetime.now().astimezone().isoformat(timespec="seconds")
    message_count = sum(1 for ev in events if "MESSAGE" in ev["label"])

    first_ts = next((ev["timestamp"] for ev in events if ev.get("timestamp")), None)
    last_ts = next((ev["timestamp"] for ev in reversed(events) if ev.get("timestamp")), None)

    title = "Antigravity conversation full technical export" if full else "Antigravity conversation recovery transcript"
    lines = [
        title,
        f"Conversation ID: {conv_id}",
        f"Coverage status: {coverage_status}",
        f"Messages: {message_count}",
        f"First event timestamp: {first_ts or 'unavailable'}",
        f"Last event timestamp: {last_ts or 'unavailable'}",
        f"Source log: {log_path}",
        f"Exported: {timestamp_now}",
    ]
    if not full:
        lines.extend([
            "Coverage: user, assistant, and subagent messages; context-compaction markers; "
            "and file actions, web queries and URL attempts without verified outcomes.",
            "Repeated markers may be grouped between messages. "
            "Other tool calls and raw tool outputs are omitted.",
            "System messages, task manager notifications, and IDE UI metadata blocks are excluded.",
            "No model-based summarization, relevance filtering, or semantic rewriting was applied.",
            f"Included event counts: {json.dumps(dict(included), ensure_ascii=False, sort_keys=True)}",
            "",
        ])
        for ev in events:
            lines.append(f"[{ev['label']}]" + clock_label(ev.get("timestamp")))
            if ev.get("body"):
                lines.append(ev["body"])
            lines.append("")
    else:
        lines.extend([
            f"Events: {len(events)}",
            "Coverage: supported user and assistant messages, tool calls and recorded results. Internal instructions and reasoning excluded.",
            f"Included event counts: {json.dumps(dict(included), ensure_ascii=False, sort_keys=True)}",
            f"Excluded event counts: {json.dumps(dict(excluded), ensure_ascii=False, sort_keys=True)}",
            "",
        ])
        for idx, ev in enumerate(events, start=1):
            ts = clock_label(ev.get("timestamp"))
            header = f"[{idx:06d}]{ts}[{ev['label']}]"
            attrs = ev.get("attrs", {})
            if attrs:
                header += " " + " ".join(f"{k}={v}" for k, v in attrs.items())
            lines.extend([header, ev.get("body", ""), ""])

    return "\n".join(lines)


def antigravity_persistent_output_dir(override: str | None = None) -> tuple[Path, str]:
    if override:
        path = Path(override).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path, "custom_output_dir"
    cwd = Path.cwd().resolve()
    if cwd.is_dir():
        return cwd, "workspace_root"
    desktop = Path.home() / "Desktop"
    if desktop.is_dir():
        return desktop, "desktop"
    return temporary_output_dir(), "system_temp"


def create_antigravity_output_path(conv_id: str, temporary: bool, output_dir: Path) -> Path:
    if temporary:
        descriptor, raw_path = tempfile.mkstemp(
            prefix=ANTIGRAVITY_EXPORT_PREFIX,
            suffix=".txt",
            dir=output_dir,
            text=True,
        )
        os.close(descriptor)
        return Path(raw_path)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    return output_dir / f"{ANTIGRAVITY_EXPORT_PREFIX}{safe_filename(conv_id)}-{timestamp}.txt"


def export_antigravity_conversation(args: argparse.Namespace) -> dict[str, Any]:
    conv_id = antigravity_conversation_id(args)
    if (not conv_id or not re.fullmatch(r"[\w-]+", conv_id)
            or os.environ.get("ANTIGRAVITY_CONVERSATION_ID", conv_id) != conv_id):
        raise RuntimeError("ANTIGRAVITY_CONVERSATION_ID is unavailable; the current Antigravity conversation cannot be identified safely")

    log_path, _ = discover_antigravity_log(conv_id)
    fallback = None
    try:
        records, invalid_line_count = read_jsonl(log_path)
    except OSError:
        records, invalid_line_count = [], 0
    if not records and log_path.name == "transcript_full.jsonl":
        fallback = f"No readable records in transcript_full.jsonl ({invalid_line_count} invalid). Using transcript.jsonl."
        log_path = log_path.with_name("transcript.jsonl")
        records, invalid_line_count = read_jsonl(log_path)
    if not records:
        raise RuntimeError(f"No readable JSONL records found in Antigravity log: {log_path}")

    full = bool(args.full)
    records, issues, changes = ag_sequence(records)

    events, included, excluded = collect_antigravity_events(records, full=full)
    gaps = material_gaps(events, excluded, full)
    if fallback:
        gaps.append(fallback)
    if full and log_path.name != "transcript_full.jsonl":
        gaps.append("Only transcript.jsonl available. Technical detail may be missing.")
    if not any("MESSAGE" in e["label"] for e in events):
        gaps.append("No conversation messages available.")
    notes = ["Recorded sequence only. An undo without a new message may leave the log unchanged. UI state not verified."]
    if changes:
        notes.append(f"Inferred replacement tails from user/response restarts: {changes}.")
    if invalid_line_count:
        notes.append(f"Skipped invalid records: {invalid_line_count}.")
    if issues or invalid_line_count:
        notes.append("Ambiguous sequence. Earlier decisions may be superseded. Verify before use.")
    info = integrity("partial" if invalid_line_count or fallback else "read",
                     "unverified" if issues or invalid_line_count else ("inferred" if changes else "recorded_only"),
                     "partial" if gaps or issues or invalid_line_count else "supported", notes + issues + gaps)
    message_count = sum(1 for ev in events if "MESSAGE" in ev["label"])
    first_ts = next((ev["timestamp"] for ev in events if ev.get("timestamp")), None)
    last_ts = next((ev["timestamp"] for ev in reversed(events) if ev.get("timestamp")), None)

    if args.temporary:
        if args.output_dir:
            raise RuntimeError("--output-dir cannot be combined with --temporary")
        out_dir = temporary_output_dir()
        out_location = "system_temp"
    else:
        out_dir, out_location = antigravity_persistent_output_dir(args.output_dir)

    coverage_status = "partial_conversation" if invalid_line_count or gaps or issues else "complete_conversation"
    content = build_antigravity_export_text(
        coverage_status=coverage_status,
        conv_id=conv_id,
        log_path=log_path,
        events=events,
        included=included,
        excluded=excluded,
        full=full,
    )
    content = annotate(content, info)
    output_path = create_antigravity_output_path(conv_id, args.temporary, out_dir).absolute()
    byte_count = publish(output_path, content, args.temporary)
    char_count = len(content)

    export_kind = "full" if full else "transcript"
    return {
        "ok": True,
        **info,
        "host": "antigravity",
        "temporary": bool(args.temporary),
        "export_kind": export_kind,
        "thread_id": conv_id,
        "conversation_id": conv_id,
        "coverage_status": coverage_status,
        "log_path": str(log_path),
        "first_event_timestamp": first_ts,
        "last_event_timestamp": last_ts,
        "message_count": message_count,
        "output_path": str(output_path),
        "output_location": out_location,
        "event_count": len(events),
        "included_record_counts": dict(included),
        "excluded_record_counts": dict(excluded),
        "skipped_invalid_records": invalid_line_count,
        "byte_count": byte_count,
        "character_count": char_count,
        "estimated_token_count": math.ceil(char_count / 4),
        "coverage_warning": " ".join(info["coverage_notes"]),
    }


def detect_host(args: argparse.Namespace) -> str:
    if args.rollout:
        if os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or os.environ.get("ANTIGRAVITY_AGENT"):
            raise RuntimeError("Explicit rollouts require a Codex host")
        return "codex"
    if os.environ.get("ANTIGRAVITY_CONVERSATION_ID"):
        return "antigravity"
    if os.environ.get("CODEX_THREAD_ID") and not os.environ.get("ANTIGRAVITY_AGENT"):
        return "codex"
    if os.environ.get("ANTIGRAVITY_AGENT"):
        return "antigravity"
    if args.thread_id:
        if not re.fullmatch(r"[\w-]+", args.thread_id):
            raise ValueError("Invalid conversation ID")
        conv_dir = antigravity_app_data_dir() / "brain" / args.thread_id / ".system_generated" / "logs"
        if conv_dir.exists():
            return "antigravity"
        return "codex"
    return "unknown"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export observable work from the current Codex thread or Antigravity conversation.")
    parser.add_argument("--thread-id", help="Thread/conversation id; defaults to CODEX_THREAD_ID or ANTIGRAVITY_CONVERSATION_ID.")
    parser.add_argument("--rollout", help="Specific rollout JSONL file to verify and read (Codex only).")
    parser.add_argument("--output-dir", help="Persistent output directory override.")
    parser.add_argument("--temporary", action="store_true", help="Create a managed temporary export.")
    parser.add_argument("--cleanup", metavar="PATH", help="Delete one managed temporary export and exit.")
    parser.add_argument(
        "--with-thinking", action="store_true", help=argparse.SUPPRESS
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Include full sanitized tool invocation and result bodies instead of the default recovery transcript.",
    )
    parser.add_argument(
        "--extract-call",
        metavar="CALL_ID",
        help="Export supported sanitized tool records by Call ID (Codex only) and report whether the call/result pair is complete.",
    )
    parser.add_argument("--include-archived", action="store_true", help="Also search archived sessions (Codex only).")
    parser.add_argument("--json", action="store_true", help="Print a machine-readable JSON result.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.with_thinking:
            raise RuntimeError("Internal reasoning is excluded from all exports.")
        if args.cleanup and (args.full or args.extract_call):
            raise RuntimeError("--cleanup cannot be combined with --full, --extract-call, or --with-thinking")
        if args.full and args.extract_call:
            raise RuntimeError("--full cannot be combined with --extract-call")
        if args.cleanup:
            result = cleanup_export(args.cleanup)
        else:
            host = detect_host(args)
            if host == "antigravity":
                if args.extract_call:
                    raise RuntimeError("--extract-call is supported only for Codex rollouts")
                if args.include_archived:
                    raise RuntimeError("--include-archived is supported only for Codex sessions")
                result = export_antigravity_conversation(args)
            elif host == "codex":
                result = export_thread(args)
            else:
                raise RuntimeError(
                    "Neither ANTIGRAVITY_CONVERSATION_ID nor CODEX_THREAD_ID is available; "
                    "the current session cannot be identified safely."
                )
    except Exception as exc:  # noqa: BLE001 - CLI must return concise structured failures.
        error = {"ok": False, "error": str(exc)}
        if args.json:
            print(json.dumps(error, ensure_ascii=False, indent=2))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result.get("output_path", "Done"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
