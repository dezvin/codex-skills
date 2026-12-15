#!/usr/bin/env python3
"""Antigravity lifecycle hooks for grounded-web-search plugin.

Modes:
- pre_tool_use:   Guards search_web queries against AND-gluing and bare-year recency queries.
- pre_invocation: Auto-resolves vertexaisearch redirect URLs from newly completed search_web
                  steps in transcript_full.jsonl and injects real domains, titles, URLs, and dates.

Always fails open on unexpected errors so agent execution is never broken.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
FETCH_SCRIPT = SCRIPT_DIR / "fetch_web_sources.py"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

REDIRECT_RE = re.compile(
    r"https://vertexaisearch\.cloud\.google\.com/grounding-api-redirect/[^\s\)\]>\"']+"
)

EN_MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
MONTH_TOKEN_RE = re.compile(
    r"\b("
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"q[1-4]|today|yesterday|this\s+week|last\s+week|changelog|release\s+notes|"
    r"январ[ьяе]|феврал[ьяе]|март[ае]?|апрел[ьяе]|ма[йяе]|июн[ьяе]|"
    r"июл[ьяе]|август[ае]?|сентябр[ьяе]|октябр[ьяе]|ноябр[ьяе]|декабр[ьяе]|"
    r"сегодня|вчера|квартал|поправк[аи]|изменени[яй]"
    r")\b",
    re.IGNORECASE,
)
FRESHNESS_INTENT_RE = re.compile(
    r"\b(latest|newest|current|recent|state\s+of|актуальн\w*|последн\w*|свеж\w*|новейш\w*|сейчас)\b",
    re.IGNORECASE,
)
AND_GLUE_RE = re.compile(r"\s+AND\s+")

MAX_RESOLVE_URLS = 10
TAIL_READ_BYTES = 262_144


def emit_json(payload: dict[str, Any]) -> int:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    sys.stdout.write("\n")
    sys.stdout.flush()
    return 0


def read_stdin_json() -> dict[str, Any]:
    raw = sys.stdin.read()
    if not raw or not raw.strip():
        return {}
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def state_file_for(payload: dict[str, Any]) -> Path | None:
    art_dir = payload.get("artifactDirectoryPath")
    if not art_dir or not isinstance(art_dir, str):
        return None
    conv_id = str(payload.get("conversationId") or "default")
    conv_tag = hashlib.sha256(conv_id.encode("utf-8")).hexdigest()[:12]
    return Path(art_dir) / "scratch" / f".grounded_web_hook_state_{conv_tag}.json"


def load_state(path: Path | None) -> dict[str, Any]:
    if not path or not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(path: Path | None, state: dict[str, Any]) -> None:
    if not path:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".tmp.{os.getpid()}")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def current_month_window() -> str:
    now = datetime.now()
    curr = EN_MONTHS[now.month - 1]
    prev = EN_MONTHS[(now.month - 2) % 12]
    if now.month == 1:
        return f"{prev} {now.year - 1} {curr} {now.year}"
    return f"{prev} {curr} {now.year}"


def handle_pre_tool_use(payload: dict[str, Any]) -> int:
    tool_call = payload.get("toolCall") or {}
    if not isinstance(tool_call, dict) or tool_call.get("name") != "search_web":
        return emit_json({"decision": "allow"})

    args = tool_call.get("args") or {}
    query = str(args.get("query") or "").strip()
    domain = str(args.get("domain") or "").strip()
    if not query:
        return emit_json({"decision": "allow"})

    conv_id = str(payload.get("conversationId") or "default")
    st_path = state_file_for(payload)
    state = load_state(st_path)
    nudged: list[str] = list(state.get("nudged_queries") or [])
    q_hash = hashlib.sha256(f"{conv_id}|{query}".encode("utf-8")).hexdigest()[:16]

    if q_hash in nudged:
        return emit_json({"decision": "allow"})

    reasons: list[str] = []
    if AND_GLUE_RE.search(query):
        reasons.append(
            "Do not combine two separate topics with `AND` in one search_web call; "
            "split them into separate parallel search_web calls so the summarizer does not cut depth in half."
        )

    curr_year = str(datetime.now().year)
    if (
        not domain
        and FRESHNESS_INTENT_RE.search(query)
        and re.search(rf"\b{curr_year}\b", query)
        and not MONTH_TOKEN_RE.search(query)
    ):
        window = current_month_window()
        reasons.append(
            f"Freshness query uses bare year `{curr_year}` without a month, which biases results toward older "
            f"high-PageRank pages from earlier in the year. Add the recent month window (e.g. `{window}`) and "
            "remove any assumed legacy product/lineup names if doing open discovery."
        )

    if not reasons:
        return emit_json({"decision": "allow"})

    nudged.append(q_hash)
    state["nudged_queries"] = nudged[-50:]
    save_state(st_path, state)

    reason_text = " ".join(reasons) + " (If this exact phrasing is intentional, repeat the query once and it will be allowed.)"
    return emit_json({"decision": "deny", "reason": reason_text})


def resolve_transcript_file(payload: dict[str, Any]) -> Path | None:
    tp = payload.get("transcriptPath")
    if not tp or not isinstance(tp, str):
        return None
    compact = Path(tp)
    full = compact.parent / "transcript_full.jsonl"
    if full.exists():
        return full
    return compact if compact.exists() else None


def read_tail_records(path: Path) -> list[dict[str, Any]]:
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            if size > TAIL_READ_BYTES:
                fh.seek(size - TAIL_READ_BYTES)
                raw = fh.read()
                nl = raw.find(b"\n")
                if nl != -1:
                    raw = raw[nl + 1 :]
            else:
                raw = fh.read()
        text = raw.decode("utf-8", errors="replace")
    except Exception:
        return []

    records: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                records.append(obj)
        except Exception:
            continue
    return records


def handle_pre_invocation(payload: dict[str, Any]) -> int:
    inv_num = payload.get("invocationNum", 0)
    if not isinstance(inv_num, int) or inv_num <= 0:
        return emit_json({})

    t_path = resolve_transcript_file(payload)
    if not t_path:
        return emit_json({})

    conv_id = str(payload.get("conversationId") or "default")
    st_path = state_file_for(payload)
    state = load_state(st_path)
    last_step = int(state.get("last_resolved_step_by_conv", {}).get(conv_id, -1))

    records = read_tail_records(t_path)
    if not records:
        return emit_json({})

    new_search_steps: list[tuple[int, str, list[str]]] = []
    max_seen_step = last_step
    for rec in records:
        step_idx = rec.get("step_index")
        if not isinstance(step_idx, int) or step_idx <= last_step:
            continue
        if rec.get("type") != "GENERIC":
            continue
        content = rec.get("content")
        if not isinstance(content, str):
            continue
        q_match = re.search(r'The search for "(.+?)" returned the following summary:', content)
        if not q_match:
            continue
        if "vertexaisearch.cloud.google.com/grounding-api-redirect/" not in content:
            continue
        urls = REDIRECT_RE.findall(content)
        if not urls:
            continue
        q_label = q_match.group(1)[:90]
        new_search_steps.append((step_idx, q_label, urls))
        if step_idx > max_seen_step:
            max_seen_step = step_idx

    if not new_search_steps:
        return emit_json({})

    # Deduplicate redirect URLs across the new search_web batch, capping to keep hook fast.
    unique_urls: list[str] = []
    seen_raw: set[str] = set()
    for _, _, urls in new_search_steps:
        for u in urls:
            if u not in seen_raw:
                seen_raw.add(u)
                unique_urls.append(u)
            if len(unique_urls) >= MAX_RESOLVE_URLS:
                break
        if len(unique_urls) >= MAX_RESOLVE_URLS:
            break

    # Persist step watermark BEFORE resolving so a transient error won't stall future turns.
    by_conv = dict(state.get("last_resolved_step_by_conv") or {})
    by_conv[conv_id] = max_seen_step
    state["last_resolved_step_by_conv"] = by_conv
    save_state(st_path, state)

    try:
        import fetch_web_sources  # type: ignore[import-not-found]
        resolved = fetch_web_sources.resolve_batch(unique_urls, timeout=6.0, concurrency=8)
    except Exception:
        return emit_json({})

    groups = resolved.get("url_groups") or []
    if not groups:
        return emit_json({})

    lines = [
        f"STATUS: DISCOVERY_ONLY — DO NOT CITE search_web SUMMARY AS VERIFIED EVIDENCE.",
        f"[Auto-resolved {len(groups)} unique URL(s) from {len(new_search_steps)} search_web step(s)]",
    ]
    dated_count = 0
    for idx, g in enumerate(groups, start=1):
        st = g.get("resolve_status") or "unknown"
        pub = g.get("published_at") or "date:?"
        if pub != "date:?":
            dated_count += 1
        if isinstance(pub, str) and len(pub) > 10 and "T" in pub:
            pub = pub[:10]
        dom = g.get("domain") or "?"
        title = (g.get("title") or "").strip()
        if len(title) > 75:
            title = title[:72] + "..."
        url = g.get("preferred_url") or ""
        tag = "" if st == "ok" else f" [{st}]"
        title_part = f" — {title}" if title else ""
        lines.append(f"{idx}. [{pub}]{tag} {dom}{title_part} | {url}")

    if dated_count == 0:
        lines.append(
            "Warning: none of the resolved pages exposed publication dates in metadata; verify freshness inside the page text."
        )

    fetch_cmd = f'python "{FETCH_SCRIPT}"'
    lines.append(
        f'Read 1-2 primary URLs directly via `{fetch_cmd} --fetch "<url>"` '
        f'(or `--find "<phrase>" "<url>"` / `--links "<url>"`; HTML & PDF supported; use `playwriter` if JS-blocked) '
        "before relying on any load-bearing claim, figure, date, version, or rule."
    )

    return emit_json(
        {
            "injectSteps": [
                {
                    "systemMessage": {
                        "systemMessage": "\n".join(lines)
                    }
                }
            ]
        }
    )


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = sys.argv[1:] if argv is None else argv
    mode = args[0] if args else ""
    try:
        payload = read_stdin_json()
        if mode == "pre_tool_use":
            return handle_pre_tool_use(payload)
        if mode == "pre_invocation":
            return handle_pre_invocation(payload)
        return emit_json({})
    except Exception:
        # Fail open: never break tool execution or model invocation.
        if mode == "pre_tool_use":
            return emit_json({"decision": "allow"})
        return emit_json({})


if __name__ == "__main__":
    raise SystemExit(main())
