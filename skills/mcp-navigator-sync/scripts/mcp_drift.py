#!/usr/bin/env python3
"""Universal deterministic MCP drift detection, state tracking, and rollback helper.

Architecture separation:
- Catalog providers (currently AntigravityCatalogProvider; extensible for Codex/others)
- Client-agnostic normalization, hashing, structural diff, 4-state lifecycle, and backups
- Optional Antigravity hook entrypoint (SessionStart + PreToolUse) with zero LLM calls on no-change
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_SYNC_DIR = Path.home() / ".gemini" / "config" / "mcp-sync"
DEFAULT_AGY_CONFIG = Path.home() / ".gemini" / "config" / "mcp_config.json"


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\r\n", "\n").replace("\r", "\n").strip()


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def save_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False, sort_keys=False)
        fh.write("\n")
    tmp.replace(path)


@dataclass
class ServerSnapshot:
    server: str
    provider: str
    health: str  # ok | unavailable | incomplete_writing | incomplete_corrupt | incomplete_suspicious
    health_detail: str = ""
    tools: dict[str, dict[str, Any]] = field(default_factory=dict)
    instructions: str | None = None
    disabled_tools: set[str] = field(default_factory=set)
    cache_max_mtime: float = 0.0
    stale_mtime_tools: list[str] = field(default_factory=list)
    catalog_hash: str = ""
    instructions_hash: str | None = None
    server_hash: str = ""
    tool_hashes: dict[str, dict[str, str]] = field(default_factory=dict)


class AntigravityCatalogProvider:
    """Reads Antigravity's local MCP schema cache and mcp_config.json."""

    def __init__(self, app_data_dir: Path | None = None, mcp_config_path: Path | None = None):
        env_app_data = os.environ.get("ANTIGRAVITY_APP_DATA_DIR")
        self.app_data_dir = (
            app_data_dir
            if app_data_dir is not None
            else (Path(env_app_data) if env_app_data else Path.home() / ".gemini" / "antigravity")
        )
        self.mcp_config_path = mcp_config_path if mcp_config_path is not None else DEFAULT_AGY_CONFIG

    def _cache_dir(self, server_cfg: dict[str, Any]) -> Path:
        if server_cfg.get("cache_dir"):
            return Path(server_cfg["cache_dir"])
        return self.app_data_dir / "mcp" / server_cfg["server"]

    def _read_disabled_tools(self, server_cfg: dict[str, Any]) -> set[str]:
        cfg_path = Path(server_cfg["mcp_config_path"]) if server_cfg.get("mcp_config_path") else self.mcp_config_path
        cfg = load_json(cfg_path, {}) or {}
        srv = (cfg.get("mcpServers") or {}).get(server_cfg["server"]) or {}
        return set(srv.get("disabledTools") or [])

    def get_cache_max_mtime(self, server_cfg: dict[str, Any]) -> float:
        cache_dir = self._cache_dir(server_cfg)
        if not cache_dir.is_dir():
            return 0.0
        max_mt = 0.0
        try:
            for entry in os.scandir(cache_dir):
                if entry.is_file() and (entry.name.endswith(".json") or entry.name == "instructions.md"):
                    mt = entry.stat().st_mtime
                    if mt > max_mt:
                        max_mt = mt
        except OSError:
            return 0.0
        return max_mt

    def collect(
        self,
        server_cfg: dict[str, Any],
        baseline_tool_count: int | None = None,
        settle_seconds: float = 1.0,
    ) -> ServerSnapshot:
        server = server_cfg["server"]
        cache_dir = self._cache_dir(server_cfg)
        disabled = self._read_disabled_tools(server_cfg)

        if not cache_dir.is_dir():
            return ServerSnapshot(
                server=server,
                provider="antigravity",
                health="unavailable",
                health_detail=f"Cache directory not found: {cache_dir}",
                disabled_tools=disabled,
            )

        json_files = sorted(p for p in cache_dir.iterdir() if p.is_file() and p.suffix == ".json")
        if not json_files:
            return ServerSnapshot(
                server=server,
                provider="antigravity",
                health="unavailable",
                health_detail=f"No tool schema files found in {cache_dir}",
                disabled_tools=disabled,
            )

        now = time.time()
        mtimes: dict[str, float] = {}
        tools: dict[str, dict[str, Any]] = {}
        corrupt_files: list[str] = []

        for jf in json_files:
            try:
                st = jf.stat()
                mtimes[jf.stem] = st.st_mtime
                if settle_seconds > 0 and (now - st.st_mtime) < settle_seconds:
                    return ServerSnapshot(
                        server=server,
                        provider="antigravity",
                        health="incomplete_writing",
                        health_detail=f"Cache is actively updating ({jf.name} modified <{settle_seconds}s ago)",
                        disabled_tools=disabled,
                        cache_max_mtime=st.st_mtime,
                    )
                with jf.open("r", encoding="utf-8") as fh:
                    raw = json.load(fh)
                if not isinstance(raw, dict) or not raw.get("name"):
                    corrupt_files.append(jf.name)
                    continue
                tname = str(raw["name"])
                tools[tname] = {
                    "name": tname,
                    "description": normalize_text(raw.get("description", "")),
                    "parameters": raw.get("parameters") if isinstance(raw.get("parameters"), dict) else {},
                }
            except (OSError, json.JSONDecodeError):
                corrupt_files.append(jf.name)

        max_mtime = max(mtimes.values()) if mtimes else 0.0
        instr_path = cache_dir / "instructions.md"
        instructions: str | None = None
        if instr_path.is_file():
            try:
                ist = instr_path.stat()
                if ist.st_mtime > max_mtime:
                    max_mtime = ist.st_mtime
                if settle_seconds > 0 and (now - ist.st_mtime) < settle_seconds:
                    return ServerSnapshot(
                        server=server,
                        provider="antigravity",
                        health="incomplete_writing",
                        health_detail="instructions.md is actively updating",
                        disabled_tools=disabled,
                        cache_max_mtime=max_mtime,
                    )
                instructions = normalize_text(instr_path.read_text(encoding="utf-8"))
            except OSError:
                corrupt_files.append("instructions.md")

        if corrupt_files:
            return ServerSnapshot(
                server=server,
                provider="antigravity",
                health="incomplete_corrupt",
                health_detail=f"Unreadable or malformed cache files: {', '.join(corrupt_files[:5])}",
                disabled_tools=disabled,
                cache_max_mtime=max_mtime,
            )

        # Mass-drop protection: do not treat truncated/partial cache as clean deletions.
        if baseline_tool_count is not None and baseline_tool_count >= 5:
            min_expected = max(1, int(baseline_tool_count * 0.5))
            if len(tools) < min_expected:
                return ServerSnapshot(
                    server=server,
                    provider="antigravity",
                    health="incomplete_suspicious",
                    health_detail=(
                        f"Tool count dropped abruptly from {baseline_tool_count} to {len(tools)} "
                        f"(<50% of baseline); treating as incomplete cache rather than deletions."
                    ),
                    disabled_tools=disabled,
                    cache_max_mtime=max_mtime,
                )

        # Diagnostic mtime skew (informational only — never proof of removal).
        stale_mtime_tools = sorted(
            name for name, mt in mtimes.items() if (max_mtime - mt) > 60.0
        )

        snap = ServerSnapshot(
            server=server,
            provider="antigravity",
            health="ok",
            tools=tools,
            instructions=instructions,
            disabled_tools=disabled,
            cache_max_mtime=max_mtime,
            stale_mtime_tools=stale_mtime_tools,
        )
        populate_hashes(snap)
        return snap


def populate_hashes(snap: ServerSnapshot) -> None:
    tool_names = sorted(snap.tools.keys())
    snap.catalog_hash = sha256_text(canonical_json(tool_names))
    snap.instructions_hash = sha256_text(snap.instructions) if snap.instructions is not None else None
    tool_hashes: dict[str, dict[str, str]] = {}
    combined_parts: list[Any] = [snap.catalog_hash, snap.instructions_hash]

    for name in tool_names:
        t = snap.tools[name]
        dh = sha256_text(t["description"])
        sh = sha256_text(canonical_json(t["parameters"]))
        th = sha256_text(canonical_json({"name": name, "desc": dh, "schema": sh}))
        tool_hashes[name] = {"desc_hash": dh, "schema_hash": sh, "tool_hash": th}
        combined_parts.append([name, th])

    snap.tool_hashes = tool_hashes
    snap.server_hash = sha256_text(canonical_json(combined_parts))


def get_provider(server_cfg: dict[str, Any]) -> AntigravityCatalogProvider:
    provider_name = server_cfg.get("provider", "antigravity")
    if provider_name == "antigravity":
        return AntigravityCatalogProvider()
    raise ValueError(f"Unsupported catalog provider: {provider_name}")


def snapshot_to_baseline_dict(snap: ServerSnapshot) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "server": snap.server,
        "provider": snap.provider,
        "captured_at": utc_now_iso(),
        "server_hash": snap.server_hash,
        "catalog_hash": snap.catalog_hash,
        "instructions_hash": snap.instructions_hash,
        "instructions": snap.instructions,
        "tool_count": len(snap.tools),
        "disabled_tools_at_capture": sorted(snap.disabled_tools),
        "tool_hashes": snap.tool_hashes,
        "tools": snap.tools,
    }


def diff_parameters(old_params: dict[str, Any], new_params: dict[str, Any]) -> dict[str, Any]:
    old_props = old_params.get("properties") or {}
    new_props = new_params.get("properties") or {}
    old_req = set(old_params.get("required") or [])
    new_req = set(new_params.get("required") or [])

    added_props = sorted(set(new_props.keys()) - set(old_props.keys()))
    removed_props = sorted(set(old_props.keys()) - set(new_props.keys()))
    required_added = sorted(new_req - old_req)
    required_removed = sorted(old_req - new_req)

    prop_changes: list[dict[str, Any]] = []
    for prop in sorted(set(old_props.keys()) & set(new_props.keys())):
        if canonical_json(old_props[prop]) != canonical_json(new_props[prop]):
            prop_changes.append({"property": prop, "old": old_props[prop], "new": new_props[prop]})

    old_defs = old_params.get("$defs") or {}
    new_defs = new_params.get("$defs") or {}
    defs_changed: list[str] = []
    for dname in sorted(set(old_defs.keys()) | set(new_defs.keys())):
        if canonical_json(old_defs.get(dname)) != canonical_json(new_defs.get(dname)):
            defs_changed.append(dname)

    breaking = bool(removed_props or required_added or defs_changed or prop_changes)
    return {
        "added_props": added_props,
        "removed_props": removed_props,
        "required_added": required_added,
        "required_removed": required_removed,
        "prop_changes": [p["property"] for p in prop_changes],
        "defs_changed": defs_changed,
        "potentially_breaking": breaking,
    }


def read_skill_text(server_cfg: dict[str, Any]) -> str:
    skill_dir = server_cfg.get("skill_dir")
    if not skill_dir:
        return ""
    skill_md = Path(skill_dir) / "SKILL.md"
    if not skill_md.is_file():
        return ""
    try:
        return skill_md.read_text(encoding="utf-8")
    except OSError:
        return ""


def tool_referenced_in_skill(tool_name: str, skill_text: str) -> bool:
    if not skill_text:
        return False
    return bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(tool_name)}(?![A-Za-z0-9_])", skill_text))


def compute_diff(
    baseline: dict[str, Any],
    current: ServerSnapshot,
    server_cfg: dict[str, Any],
) -> dict[str, Any]:
    skill_text = read_skill_text(server_cfg)
    old_tools: dict[str, dict[str, Any]] = baseline.get("tools") or {}
    old_hashes: dict[str, dict[str, str]] = baseline.get("tool_hashes") or {}
    disabled = current.disabled_tools
    rationale_map: dict[str, dict[str, Any]] = server_cfg.get("disabled_tools_rationale") or {}

    old_names = set(old_tools.keys())
    new_names = set(current.tools.keys())

    added_tools = []
    for name in sorted(new_names - old_names):
        added_tools.append({
            "name": name,
            "disabled": name in disabled,
            "description": current.tools[name]["description"][:180],
        })

    removed_tools = []
    for name in sorted(old_names - new_names):
        removed_tools.append({
            "name": name,
            "disabled": name in disabled,
            "referenced_in_skill": tool_referenced_in_skill(name, skill_text),
        })

    changed_tools = []
    changed_names: set[str] = set()
    for name in sorted(old_names & new_names):
        old_th = (old_hashes.get(name) or {}).get("tool_hash")
        new_th = current.tool_hashes[name]["tool_hash"]
        if old_th == new_th:
            continue
        changed_names.add(name)
        desc_changed = (old_hashes.get(name) or {}).get("desc_hash") != current.tool_hashes[name]["desc_hash"]
        schema_changed = (old_hashes.get(name) or {}).get("schema_hash") != current.tool_hashes[name]["schema_hash"]
        entry: dict[str, Any] = {
            "name": name,
            "disabled": name in disabled,
            "referenced_in_skill": tool_referenced_in_skill(name, skill_text),
            "desc_changed": desc_changed,
            "schema_changed": schema_changed,
        }
        if desc_changed:
            entry["old_description"] = old_tools[name].get("description", "")[:240]
            entry["new_description"] = current.tools[name].get("description", "")[:240]
        if schema_changed:
            entry["params_diff"] = diff_parameters(
                old_tools[name].get("parameters") or {},
                current.tools[name].get("parameters") or {},
            )
        changed_tools.append(entry)

    instructions_changed = baseline.get("instructions_hash") != current.instructions_hash
    instructions_diff = {
        "changed": instructions_changed,
        "old": baseline.get("instructions"),
        "new": current.instructions,
    }

    # Re-evaluation triggers for disabledTools (schema change, instructions change, or peer tool change).
    disabled_review_triggers: list[dict[str, Any]] = []
    all_touched = changed_names | (new_names - old_names) | (old_names - new_names)
    for dtool in sorted(disabled | set(rationale_map.keys())):
        info = rationale_map.get(dtool) or {}
        reasons: list[str] = []
        if dtool in all_touched:
            reasons.append("disabled tool schema/description/presence changed")
        if instructions_changed and info.get("reconsider_on_instructions_change", False):
            reasons.append("server instructions.md changed")
        peers = set(info.get("peer_tools") or [])
        touched_peers = sorted(peers & all_touched)
        if touched_peers:
            reasons.append(f"related peer tool(s) changed: {', '.join(touched_peers)}")
        if reasons:
            disabled_review_triggers.append({
                "tool": dtool,
                "currently_disabled": dtool in disabled,
                "triggers": reasons,
                "stored_reason": info.get("reason", ""),
                "reconsider_if": info.get("reconsider_if", ""),
            })

    # Classify severity deterministically.
    if not added_tools and not removed_tools and not changed_tools and not instructions_changed:
        severity = "none"
    else:
        has_removed_ref = any(t["referenced_in_skill"] for t in removed_tools)
        has_breaking_ref = any(
            t["referenced_in_skill"] and t["schema_changed"] and t.get("params_diff", {}).get("potentially_breaking")
            for t in changed_tools
        )
        has_any_schema_or_catalog = bool(
            added_tools
            or removed_tools
            or any(t["schema_changed"] for t in changed_tools)
            or any(t["referenced_in_skill"] for t in changed_tools)
        )
        if has_removed_ref or has_breaking_ref or instructions_changed or disabled_review_triggers:
            severity = "review_required"
        elif has_any_schema_or_catalog:
            severity = "technical"
        else:
            severity = "minor"

    parts = []
    if added_tools:
        parts.append(f"+{len(added_tools)} tools")
    if removed_tools:
        parts.append(f"-{len(removed_tools)} tools")
    if changed_tools:
        parts.append(f"~{len(changed_tools)} changed")
    if instructions_changed:
        parts.append("instructions.md changed")
    if disabled_review_triggers:
        parts.append(f"{len(disabled_review_triggers)} disabled review trigger(s)")
    summary = ", ".join(parts) if parts else "no changes"

    return {
        "server": current.server,
        "generated_at": utc_now_iso(),
        "baseline_hash": baseline.get("server_hash"),
        "detected_hash": current.server_hash,
        "severity": severity,
        "summary": summary,
        "added_tools": added_tools,
        "removed_tools": removed_tools,
        "changed_tools": changed_tools,
        "instructions": instructions_diff,
        "disabled_review_triggers": disabled_review_triggers,
        "diagnostics": {
            "health": current.health,
            "cache_max_mtime": current.cache_max_mtime,
            "stale_mtime_tools": current.stale_mtime_tools,
            "tool_count": len(current.tools),
        },
    }


def load_registry(sync_dir: Path) -> dict[str, Any]:
    reg_path = sync_dir / "registry.json"
    reg = load_json(reg_path)
    if not reg or "servers" not in reg:
        raise FileNotFoundError(f"Registry not found or invalid: {reg_path}")
    return reg


def load_state(sync_dir: Path) -> dict[str, Any]:
    return load_json(sync_dir / "state.json", {"schema_version": 1, "servers": {}})


def save_state(sync_dir: Path, state: dict[str, Any]) -> None:
    save_json_atomic(sync_dir / "state.json", state)


def ensure_server_state(state: dict[str, Any], server: str) -> dict[str, Any]:
    servers = state.setdefault("servers", {})
    if server not in servers:
        servers[server] = {
            "last_detected": None,
            "last_analyzed": None,
            "baseline": None,
            "pending_drift": None,
        }
    return servers[server]


def trigger_autonomous_analysis(server: str, diff_path: Path, diff: dict[str, Any]) -> tuple[bool, str]:
    """Attempt to spawn a dedicated Antigravity conversation via ConversationService."""
    ls_addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS")
    csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
    if not ls_addr or not csrf:
        return False, "ConversationService env vars unavailable in hook process"

    prompt_text = (
        f"Используй скилл /mcp-navigator-sync для разбора обнаруженного дрейфа MCP-сервера `{server}`.\n"
        f"Файл структурного diff: {diff_path}\n"
        f"Сводка: {diff['severity']} ({diff['summary']}).\n"
        "Следуй протоколу mcp-navigator-sync: оцени влияние на целевой навигационный скилл и disabledTools, "
        "выполни автоматическую обработку только для незначимых или однозначных технических изменений "
        "(с обязательным backup и валидацией), а существенные изменения поведения, полномочий или disabledTools "
        "зафиксируй через mark-analyzed --outcome awaiting_user_approval и вынеси на согласование пользователю. "
        "Не изменяй реальные пользовательские данные в MCP."
    )

    payload: dict[str, Any] = {
        "title": f"MCP sync: {server}",
        "model": "flash",
        "tags": ["mcp-navigator-sync", f"mcp:{server}"],
        "prompt": [{"text": prompt_text}],
    }
    project_id = os.environ.get("ANTIGRAVITY_PROJECT_ID")
    if project_id:
        payload["projectId"] = project_id

    url = f"http://{ls_addr}/product.v1.ConversationService/CreateConversation"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            body = json.loads(resp.read().decode("utf-8", "replace"))
            conv_id = ((body.get("conversation") or {}).get("id")) or ""
            return True, conv_id
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return False, f"CreateConversation failed: {exc}"


def hours_since(iso_ts: str | None) -> float:
    if not iso_ts:
        return 1e9
    try:
        parsed = dt.datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        delta = dt.datetime.now(dt.timezone.utc) - parsed
        return delta.total_seconds() / 3600.0
    except ValueError:
        return 1e9


def check_one_server(
    sync_dir: Path,
    server_cfg: dict[str, Any],
    state: dict[str, Any],
    settle_seconds: float = 1.0,
    fast_mtime_skip: bool = False,
    allow_auto_spawn: bool = False,
    last_user_input: str = "",
) -> dict[str, Any]:
    server = server_cfg["server"]
    sstate = ensure_server_state(state, server)
    provider = get_provider(server_cfg)

    if fast_mtime_skip and sstate.get("last_detected"):
        current_max_mt = provider.get_cache_max_mtime(server_cfg)
        prev_mt = float((sstate["last_detected"] or {}).get("cache_max_mtime") or 0.0)
        if current_max_mt > 0 and current_max_mt <= prev_mt and sstate["last_detected"].get("health") == "ok":
            return {"server": server, "status": "unchanged_fast_skip", "pending_drift": sstate.get("pending_drift")}

    baseline_path = sync_dir / "baselines" / f"{server}.json"
    baseline = load_json(baseline_path)
    baseline_count = baseline.get("tool_count") if isinstance(baseline, dict) else None

    snap = provider.collect(server_cfg, baseline_tool_count=baseline_count, settle_seconds=settle_seconds)
    now_iso = utc_now_iso()

    sstate["last_detected"] = {
        "server_hash": snap.server_hash or None,
        "catalog_hash": snap.catalog_hash or None,
        "instructions_hash": snap.instructions_hash,
        "checked_at": now_iso,
        "cache_max_mtime": snap.cache_max_mtime,
        "health": snap.health,
        "health_detail": snap.health_detail,
        "tool_count": len(snap.tools),
        "stale_mtime_tools": snap.stale_mtime_tools,
    }

    if snap.health != "ok":
        return {
            "server": server,
            "status": "health_warning",
            "health": snap.health,
            "health_detail": snap.health_detail,
            "pending_drift": sstate.get("pending_drift"),
        }

    if not baseline:
        return {
            "server": server,
            "status": "no_baseline",
            "detected_hash": snap.server_hash,
            "tool_count": len(snap.tools),
        }

    if snap.server_hash == baseline.get("server_hash"):
        # Drift reverted back to accepted baseline.
        if sstate.get("pending_drift"):
            sstate["pending_drift"] = None
        return {
            "server": server,
            "status": "clean",
            "server_hash": snap.server_hash,
            "stale_mtime_tools": snap.stale_mtime_tools,
        }

    # Drift detected.
    diff = compute_diff(baseline, snap, server_cfg)
    diff_path = sync_dir / "pending" / f"{server}.json"
    save_json_atomic(diff_path, diff)

    prev_pending = sstate.get("pending_drift") or {}
    same_drift = prev_pending.get("detected_hash") == snap.server_hash

    pending = {
        "detected_hash": snap.server_hash,
        "first_detected_at": prev_pending.get("first_detected_at", now_iso) if same_drift else now_iso,
        "last_seen_at": now_iso,
        "severity": diff["severity"],
        "summary": diff["summary"],
        "diff_file": str(diff_path),
        "analysis_triggered_hash": prev_pending.get("analysis_triggered_hash") if same_drift else None,
        "analysis_conversation_id": prev_pending.get("analysis_conversation_id") if same_drift else None,
        "last_notified_hash": prev_pending.get("last_notified_hash") if same_drift else None,
        "last_notified_at": prev_pending.get("last_notified_at") if same_drift else None,
    }

    already_analyzed_this_hash = (sstate.get("last_analyzed") or {}).get("server_hash") == snap.server_hash
    auto_triggered_now = False
    auto_trigger_note = ""

    recursion_guard = "mcp-navigator-sync" in (last_user_input or "").lower()
    if (
        allow_auto_spawn
        and server_cfg.get("auto_initiate_analysis", True)
        and not already_analyzed_this_hash
        and pending["analysis_triggered_hash"] != snap.server_hash
        and not recursion_guard
    ):
        ok, info = trigger_autonomous_analysis(server, diff_path, diff)
        if ok:
            pending["analysis_triggered_hash"] = snap.server_hash
            pending["analysis_conversation_id"] = info
            auto_triggered_now = True
            auto_trigger_note = f"auto-analysis started (conversation {info})"
        else:
            auto_trigger_note = info

    sstate["pending_drift"] = pending
    return {
        "server": server,
        "status": "drift_detected",
        "severity": diff["severity"],
        "summary": diff["summary"],
        "diff_file": str(diff_path),
        "auto_triggered_now": auto_triggered_now,
        "auto_trigger_note": auto_trigger_note,
        "already_analyzed": already_analyzed_this_hash,
        "pending_drift": pending,
    }


def extract_target_server_from_hook(hook_input: dict[str, Any]) -> str | None:
    tc = hook_input.get("toolCall") or {}
    tname = str(tc.get("name") or "")
    args = tc.get("args") or {}
    if tname == "call_mcp_tool":
        srv = args.get("ServerName") or args.get("server_name")
        return str(srv) if srv else None
    if tname.startswith("mcp_"):
        rest = tname[4:]
        if "_" in rest:
            return rest.split("_", 1)[0]
    return None


def cmd_accept(args: argparse.Namespace) -> int:
    sync_dir = Path(args.sync_dir)
    reg = load_registry(sync_dir)
    raw_cfg = reg["servers"].get(args.server)
    if not raw_cfg:
        print(f"Error: server '{args.server}' not in registry", file=sys.stderr)
        return 2
    server_cfg = dict(raw_cfg)
    server_cfg["server"] = args.server

    provider = get_provider(server_cfg)
    snap = provider.collect(server_cfg, baseline_tool_count=None, settle_seconds=args.settle_seconds)
    if snap.health != "ok":
        print(f"Refusing to accept baseline: cache health is '{snap.health}' ({snap.health_detail})", file=sys.stderr)
        return 1

    baseline_path = sync_dir / "baselines" / f"{args.server}.json"
    baseline_dict = snapshot_to_baseline_dict(snap)
    save_json_atomic(baseline_path, baseline_dict)

    state = load_state(sync_dir)
    sstate = ensure_server_state(state, args.server)
    now_iso = utc_now_iso()
    sstate["last_detected"] = {
        "server_hash": snap.server_hash,
        "catalog_hash": snap.catalog_hash,
        "instructions_hash": snap.instructions_hash,
        "checked_at": now_iso,
        "cache_max_mtime": snap.cache_max_mtime,
        "health": "ok",
        "health_detail": "",
        "tool_count": len(snap.tools),
        "stale_mtime_tools": snap.stale_mtime_tools,
    }
    sstate["last_analyzed"] = {
        "server_hash": snap.server_hash,
        "analyzed_at": now_iso,
        "outcome": args.outcome,
        "summary": args.summary or "Baseline accepted",
    }
    sstate["baseline"] = {
        "server_hash": snap.server_hash,
        "accepted_at": now_iso,
        "baseline_file": str(baseline_path),
        "tool_count": len(snap.tools),
    }
    sstate["pending_drift"] = None
    save_state(sync_dir, state)

    pending_file = sync_dir / "pending" / f"{args.server}.json"
    if pending_file.exists():
        pending_file.unlink()

    print(json.dumps({
        "status": "accepted",
        "server": args.server,
        "server_hash": snap.server_hash,
        "tool_count": len(snap.tools),
        "baseline_file": str(baseline_path),
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_mark_analyzed(args: argparse.Namespace) -> int:
    sync_dir = Path(args.sync_dir)
    state = load_state(sync_dir)
    sstate = ensure_server_state(state, args.server)
    detected = sstate.get("last_detected") or {}
    dhash = args.hash or detected.get("server_hash")
    if not dhash:
        print(f"Error: no detected hash available for '{args.server}'", file=sys.stderr)
        return 1
    sstate["last_analyzed"] = {
        "server_hash": dhash,
        "analyzed_at": utc_now_iso(),
        "outcome": args.outcome,
        "summary": args.summary or "",
    }
    save_state(sync_dir, state)
    print(json.dumps({"status": "marked_analyzed", "server": args.server, "last_analyzed": sstate["last_analyzed"]}, indent=2, ensure_ascii=False))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    sync_dir = Path(args.sync_dir)
    hook_input: dict[str, Any] = {}
    if args.hook:
        raw_stdin = sys.stdin.read().strip()
        if raw_stdin:
            try:
                hook_input = json.loads(raw_stdin)
            except json.JSONDecodeError:
                hook_input = {}

    try:
        reg = load_registry(sync_dir)
    except FileNotFoundError:
        if args.hook:
            print(json.dumps({"decision": "allow"} if args.event == "pre_tool_use" else {}))
            return 0
        raise

    state = load_state(sync_dir)
    last_user_input = str(hook_input.get("lastUserInput") or "")

    target_servers: list[str]
    if args.server:
        target_servers = [args.server]
    elif args.hook and args.event == "pre_tool_use":
        srv = extract_target_server_from_hook(hook_input)
        if not srv or srv not in reg["servers"]:
            print(json.dumps({"decision": "allow"}))
            return 0
        target_servers = [srv]
    else:
        target_servers = sorted(reg["servers"].keys())

    results = []
    for srv in target_servers:
        server_cfg = dict(reg["servers"][srv])
        server_cfg["server"] = srv
        res = check_one_server(
            sync_dir=sync_dir,
            server_cfg=server_cfg,
            state=state,
            settle_seconds=args.settle_seconds,
            fast_mtime_skip=(args.hook and args.event == "pre_tool_use"),
            allow_auto_spawn=(args.hook and not args.no_auto_spawn),
            last_user_input=last_user_input,
        )
        results.append(res)

    if args.hook:
        if args.event == "pre_tool_use":
            save_state(sync_dir, state)
            print(json.dumps({"decision": "allow"}))
            return 0

        # SessionStart: emit 0 tokens to model (systemMessage="") and concise user_markdown only when needed.
        notices: list[str] = []
        now_iso = utc_now_iso()
        for res in results:
            srv = res["server"]
            server_cfg = reg["servers"][srv]
            remind_hours = float(server_cfg.get("remind_after_hours", 24))
            sstate = ensure_server_state(state, srv)

            if res["status"] == "drift_detected":
                pending = sstate["pending_drift"]
                dhash = pending["detected_hash"]
                need_notify = (
                    pending.get("last_notified_hash") != dhash
                    or hours_since(pending.get("last_notified_at")) >= remind_hours
                )
                if need_notify:
                    pending["last_notified_hash"] = dhash
                    pending["last_notified_at"] = now_iso
                    if res.get("auto_triggered_now"):
                        notices.append(
                            f"- **`{srv}`** ({res['severity']}: {res['summary']}) — запущен автономный разбор в отдельной сессии `MCP sync: {srv}`."
                        )
                    elif res.get("already_analyzed"):
                        outcome = (sstate.get("last_analyzed") or {}).get("outcome", "analyzed")
                        notices.append(
                            f"- **`{srv}`** ({res['severity']}: {res['summary']}) — незакрытый дрейф (`{outcome}`), запусти `/mcp-navigator-sync` для завершения."
                        )
                    else:
                        notices.append(
                            f"- **`{srv}`** ({res['severity']}: {res['summary']}) — запусти `/mcp-navigator-sync` для анализа."
                        )
            elif res["status"] == "health_warning" and res.get("health") == "incomplete_suspicious":
                notices.append(
                    f"- **`{srv}`** — предупреждение кэша MCP: {res.get('health_detail')}"
                )

        save_state(sync_dir, state)
        if not notices:
            print(json.dumps({}))
            return 0

        md = "**MCP Navigator Sync:** обнаружены незакрытые изменения каталога MCP:\n" + "\n".join(notices)
        print(json.dumps({
            "injectSteps": [
                {
                    "systemMessage": {
                        "systemMessage": "",
                        "metadata": {
                            "source": "mcp-navigator-sync",
                            "user_markdown": md,
                        },
                    }
                }
            ]
        }, ensure_ascii=False))
        return 0

    save_state(sync_dir, state)
    print(json.dumps({"checked_at": utc_now_iso(), "results": results}, indent=2, ensure_ascii=False))
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    sync_dir = Path(args.sync_dir)
    reg = load_registry(sync_dir)
    server_cfg = dict(reg["servers"].get(args.server) or {})
    if not server_cfg:
        print(f"Error: server '{args.server}' not in registry", file=sys.stderr)
        return 2
    server_cfg["server"] = args.server

    baseline_path = sync_dir / "baselines" / f"{args.server}.json"
    baseline = load_json(baseline_path)
    if not baseline:
        print(f"Error: no baseline found for '{args.server}'. Run 'accept {args.server}' first.", file=sys.stderr)
        return 1

    provider = get_provider(server_cfg)
    snap = provider.collect(server_cfg, baseline_tool_count=baseline.get("tool_count"), settle_seconds=args.settle_seconds)
    if snap.health != "ok":
        print(json.dumps({
            "server": args.server,
            "health": snap.health,
            "health_detail": snap.health_detail,
        }, indent=2, ensure_ascii=False))
        return 1

    diff = compute_diff(baseline, snap, server_cfg)
    print(json.dumps(diff, indent=2, ensure_ascii=False))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    sync_dir = Path(args.sync_dir)
    state = load_state(sync_dir)
    print(json.dumps(state, indent=2, ensure_ascii=False))
    return 0


def cmd_review_disabled(args: argparse.Namespace) -> int:
    sync_dir = Path(args.sync_dir)
    reg = load_registry(sync_dir)
    server_cfg = dict(reg["servers"].get(args.server) or {})
    if not server_cfg:
        print(f"Error: server '{args.server}' not in registry", file=sys.stderr)
        return 2
    server_cfg["server"] = args.server

    provider = get_provider(server_cfg)
    snap = provider.collect(server_cfg, baseline_tool_count=None, settle_seconds=args.settle_seconds)
    rationale_map = server_cfg.get("disabled_tools_rationale") or {}

    items = []
    for name in sorted(snap.disabled_tools | set(rationale_map.keys())):
        tool_obj = snap.tools.get(name)
        info = rationale_map.get(name) or {}
        items.append({
            "tool": name,
            "currently_disabled": name in snap.disabled_tools,
            "present_in_cache": tool_obj is not None,
            "description": tool_obj["description"] if tool_obj else None,
            "parameter_keys": sorted((tool_obj["parameters"].get("properties") or {}).keys()) if tool_obj else [],
            "stored_reason": info.get("reason", ""),
            "reconsider_if": info.get("reconsider_if", ""),
            "peer_tools": info.get("peer_tools", []),
        })

    print(json.dumps({
        "server": args.server,
        "health": snap.health,
        "instructions": snap.instructions,
        "disabled_tools": items,
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    sync_dir = Path(args.sync_dir)
    reg = load_registry(sync_dir)
    server_cfg = reg["servers"].get(args.server)
    if not server_cfg or not server_cfg.get("skill_dir"):
        print(f"Error: skill_dir not configured for '{args.server}'", file=sys.stderr)
        return 2
    skill_dir = Path(server_cfg["skill_dir"])
    if not skill_dir.is_dir():
        print(f"Error: skill_dir does not exist: {skill_dir}", file=sys.stderr)
        return 1

    backup_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    dest = sync_dir / "backups" / args.server / backup_id
    dest.mkdir(parents=True, exist_ok=True)
    copied = []
    for rel in ("SKILL.md", "agents/openai.yaml"):
        src = skill_dir / rel
        if src.is_file():
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
            copied.append(rel)

    print(json.dumps({
        "status": "backed_up",
        "server": args.server,
        "backup_id": backup_id,
        "backup_dir": str(dest),
        "files": copied,
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_rollback(args: argparse.Namespace) -> int:
    sync_dir = Path(args.sync_dir)
    reg = load_registry(sync_dir)
    server_cfg = reg["servers"].get(args.server)
    if not server_cfg or not server_cfg.get("skill_dir"):
        print(f"Error: skill_dir not configured for '{args.server}'", file=sys.stderr)
        return 2
    skill_dir = Path(server_cfg["skill_dir"])
    backups_root = sync_dir / "backups" / args.server
    if not backups_root.is_dir():
        print(f"Error: no backups found for '{args.server}'", file=sys.stderr)
        return 1

    if args.id:
        src_dir = backups_root / args.id
    else:
        candidates = sorted(p for p in backups_root.iterdir() if p.is_dir())
        if not candidates:
            print(f"Error: no backups found for '{args.server}'", file=sys.stderr)
            return 1
        src_dir = candidates[-1]

    if not src_dir.is_dir():
        print(f"Error: backup '{src_dir}' not found", file=sys.stderr)
        return 1

    restored = []
    for rel in ("SKILL.md", "agents/openai.yaml"):
        src = src_dir / rel
        if src.is_file():
            target = skill_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
            restored.append(rel)

    state = load_state(sync_dir)
    sstate = ensure_server_state(state, args.server)
    sstate["last_analyzed"] = {
        "server_hash": (sstate.get("last_detected") or {}).get("server_hash"),
        "analyzed_at": utc_now_iso(),
        "outcome": "rolled_back",
        "summary": f"Rolled back skill files from backup {src_dir.name}",
    }
    save_state(sync_dir, state)

    print(json.dumps({
        "status": "rolled_back",
        "server": args.server,
        "backup_id": src_dir.name,
        "restored_files": restored,
    }, indent=2, ensure_ascii=False))
    return 0


DEFAULT_HOOKS_PATH = Path.home() / ".gemini" / "config" / "hooks.json"

SERVER_PRESETS: dict[str, dict[str, Any]] = {
    "ticktick": {
        "read_only_smoke_checks": [
            "list_projects returns projects including virtual inbox",
            "filter_tasks with status=[0] returns active tasks including undated tasks",
            "get_project_with_undone_tasks on inbox succeeds without error",
        ],
        "disabled_tools_rationale": {
            "get_tool_details": {
                "reason": "Duplicates local inputSchema, inflates payload 3-14x with outputSchema, and docstrings contradict nested camelCase input schema.",
                "reconsider_if": "Server instructions.md changes, get_tool_details schema changes, Antigravity stops caching full local schemas, or recurring parameter errors appear.",
                "reconsider_on_instructions_change": True,
                "peer_tools": [],
            },
            "search": {
                "reason": "Duplicate of search_task returning identical simplified OpenAISearchResult.",
                "reconsider_if": "search gains unique filters/fields, search_task is deprecated/broken, or user requests explicit revision.",
                "reconsider_on_instructions_change": False,
                "peer_tools": ["search_task"],
            },
            "fetch": {
                "reason": "Duplicate of get_task_by_id.",
                "reconsider_if": "fetch gains unique fields/behavior, get_task_by_id is deprecated/broken, or user requests explicit revision.",
                "reconsider_on_instructions_change": False,
                "peer_tools": ["get_task_by_id", "get_task_in_project"],
            },
            "get_task_attachment_download_url": {
                "reason": "Requires TickTick Premium membership.",
                "reconsider_if": "Premium requirement is removed or user upgrades TickTick plan.",
                "reconsider_on_instructions_change": False,
                "peer_tools": ["get_task_attachments"],
            },
        },
    }
}


def cmd_register(args: argparse.Namespace) -> int:
    sync_dir = Path(args.sync_dir)
    reg_path = sync_dir / "registry.json"
    reg = load_json(reg_path, {"schema_version": 1, "servers": {}})
    if not isinstance(reg, dict):
        reg = {"schema_version": 1, "servers": {}}
    servers = reg.setdefault("servers", {})

    existing = dict(servers.get(args.server) or {})
    skill_dir_resolved = Path(args.skill_dir).expanduser().resolve().as_posix()

    entry: dict[str, Any] = {
        "provider": args.provider or existing.get("provider", "antigravity"),
        "skill_dir": skill_dir_resolved,
        "auto_initiate_analysis": (
            False if args.no_auto_spawn else existing.get("auto_initiate_analysis", True)
        ),
        "remind_after_hours": (
            args.remind_hours if args.remind_hours is not None else existing.get("remind_after_hours", 24)
        ),
        "read_only_smoke_checks": existing.get("read_only_smoke_checks", []),
        "disabled_tools_rationale": existing.get("disabled_tools_rationale", {}),
    }

    if args.preset:
        preset = SERVER_PRESETS.get(args.preset)
        if not preset:
            print(f"Error: unknown preset '{args.preset}'. Available: {', '.join(sorted(SERVER_PRESETS))}", file=sys.stderr)
            return 2
        if not entry["read_only_smoke_checks"]:
            entry["read_only_smoke_checks"] = list(preset["read_only_smoke_checks"])
        merged_rationale = dict(preset["disabled_tools_rationale"])
        merged_rationale.update(entry["disabled_tools_rationale"])
        entry["disabled_tools_rationale"] = merged_rationale

    servers[args.server] = entry
    save_json_atomic(reg_path, reg)
    print(json.dumps({
        "status": "registered",
        "server": args.server,
        "registry_path": str(reg_path),
        "entry": entry,
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_install_hooks(args: argparse.Namespace) -> int:
    hooks_path = Path(args.hooks_path).expanduser()
    hooks = load_json(hooks_path, {})
    if not isinstance(hooks, dict):
        print(f"Error: existing hooks file is not a JSON object: {hooks_path}", file=sys.stderr)
        return 1

    script_path = Path(__file__).resolve().as_posix()
    sync_flag = ""
    if Path(args.sync_dir).expanduser().resolve() != DEFAULT_SYNC_DIR.resolve():
        sync_flag = f' --sync-dir "{Path(args.sync_dir).expanduser().resolve().as_posix()}"'

    hooks["mcp-navigator-sync"] = {
        "enabled": True,
        "SessionStart": [
            {
                "type": "command",
                "command": f'python "{script_path}"{sync_flag} check --hook --event session_start',
                "timeout": 5,
            }
        ],
        "PreToolUse": [
            {
                "matcher": "call_mcp_tool|mcp_.*",
                "hooks": [
                    {
                        "type": "command",
                        "command": f'python "{script_path}"{sync_flag} check --hook --event pre_tool_use',
                        "timeout": 5,
                    }
                ],
            }
        ],
    }

    save_json_atomic(hooks_path, hooks)
    print(json.dumps({
        "status": "hooks_installed",
        "hooks_path": str(hooks_path),
        "script_path": script_path,
        "hook_keys": sorted(hooks.keys()),
    }, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Universal MCP Navigator Sync CLI")
    p.add_argument("--sync-dir", default=str(DEFAULT_SYNC_DIR), help="Directory for registry, baselines, state, backups")
    p.add_argument("--settle-seconds", type=float, default=1.0, help="Min age of cache files before reading")
    sub = p.add_subparsers(dest="command", required=True)

    p_reg = sub.add_parser("register", help="Register or update a tracked MCP server in registry.json")
    p_reg.add_argument("server")
    p_reg.add_argument("--skill-dir", required=True, help="Path to the target navigation skill directory")
    p_reg.add_argument("--provider", default="antigravity", choices=["antigravity"])
    p_reg.add_argument("--preset", default=None, choices=sorted(SERVER_PRESETS.keys()))
    p_reg.add_argument("--no-auto-spawn", action="store_true", help="Disable autonomous ConversationService spawn")
    p_reg.add_argument("--remind-hours", type=float, default=None, help="Hours between unresolved-drift reminders")
    p_reg.set_defaults(func=cmd_register)

    p_ih = sub.add_parser("install-hooks", help="Idempotently install/update Antigravity SessionStart and PreToolUse hooks")
    p_ih.add_argument("--hooks-path", default=str(DEFAULT_HOOKS_PATH), help="Path to Antigravity hooks.json")
    p_ih.set_defaults(func=cmd_install_hooks)

    p_acc = sub.add_parser("accept", help="Capture/accept current MCP cache as compatible baseline")
    p_acc.add_argument("server")
    p_acc.add_argument("--outcome", default="accepted")
    p_acc.add_argument("--summary", default="")
    p_acc.set_defaults(func=cmd_accept)

    p_chk = sub.add_parser("check", help="Check tracked MCP servers for drift")
    p_chk.add_argument("--server", default=None)
    p_chk.add_argument("--hook", action="store_true", help="Run in Antigravity hook stdin/stdout mode")
    p_chk.add_argument("--event", choices=["session_start", "pre_tool_use"], default="session_start")
    p_chk.add_argument("--no-auto-spawn", action="store_true", help="Disable autonomous ConversationService spawn")
    p_chk.set_defaults(func=cmd_check)

    p_diff = sub.add_parser("diff", help="Print structured diff between baseline and current cache")
    p_diff.add_argument("server")
    p_diff.set_defaults(func=cmd_diff)

    p_st = sub.add_parser("status", help="Print 4-state lifecycle status")
    p_st.set_defaults(func=cmd_status)

    p_ma = sub.add_parser("mark-analyzed", help="Record agent analysis outcome without changing baseline")
    p_ma.add_argument("server")
    p_ma.add_argument("--outcome", required=True, choices=["auto_accepted", "updated_skill", "awaiting_user_approval", "deferred"])
    p_ma.add_argument("--summary", default="")
    p_ma.add_argument("--hash", default=None)
    p_ma.set_defaults(func=cmd_mark_analyzed)

    p_rd = sub.add_parser("review-disabled", help="Inspect disabledTools and reconsideration criteria")
    p_rd.add_argument("server")
    p_rd.set_defaults(func=cmd_review_disabled)

    p_bk = sub.add_parser("backup", help="Backup target navigation skill before editing")
    p_bk.add_argument("server")
    p_bk.set_defaults(func=cmd_backup)

    p_rb = sub.add_parser("rollback", help="Restore target navigation skill from backup")
    p_rb.add_argument("server")
    p_rb.add_argument("--id", default=None)
    p_rb.set_defaults(func=cmd_rollback)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
