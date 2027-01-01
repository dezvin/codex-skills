---
name: export-current-thread
description: Use this skill only when the user explicitly invokes $export-current-thread, /export-current-thread, or directly asks to export or save the current Codex thread or Antigravity conversation as a local txt file. Create a readable recovery transcript by default and offer a separate full command-and-result export only after the transcript is ready. Do not invoke implicitly for ordinary logging, summaries, handoffs, or unrelated file exports.
---

# Export Current Thread

Export the observable work from the current Codex thread or Antigravity conversation to a persistent UTF-8 `.txt` file. The default transcript preserves messages, available compaction markers and recognizable file actions, web queries and requested pages in order. It omits other tool activity, reasoning and raw tool outputs.

Require a live explicit request to save this conversation. A mention, discussion, summary or handoff alone does not authorize export. This skill is intentionally explicit-only because even a recovery transcript can contain private text, local paths, and project information.

## Host Detection & Dual-Environment Support

The skill automatically detects its runtime environment via process environment variables:
- **Google Antigravity**: `ANTIGRAVITY_AGENT` can identify the host. Use `ANTIGRAVITY_CONVERSATION_ID` to identify the conversation. The exporter looks for `transcript_full.jsonl`, then `transcript.jsonl`, in the conversation's logs.
- **OpenAI Codex**: `CODEX_THREAD_ID` identifies the thread. Automatic discovery selects standard rollout names with this UUID first and an optional distinct rollout UUID. The first nonblank record must confirm the same `session_meta.id` before the script reads the history. Renamed files can be missed. Only verified inherited prefixes may cross the current thread boundary. Never scan unrelated chat content.

## Procedure

1. Check script and interpreter availability, current host and conversation identity and permission to write locally. Resolve `<skill-directory>` from this loaded `SKILL.md` in either environment. Run this skill's own bundled script:

```powershell
python "<skill-directory>\scripts\export_current_thread.py" --json
```

2. If `python` is unavailable but `py` exists, substitute `py`.

3. Check `ok`. On failure, report the error and stop. On success, check `coverage_status`, `coverage_warning`, timestamps, `message_count`, `output_path`, event counts and estimated token counts. Do not read the generated file into chat context unless the user asks to read or analyze it.

Check `source_status`, `branch_status`, `material_status` and `coverage_notes`
separately. `ok` confirms file creation. Complete coverage describes supported
records only. A single legacy journal does not independently establish UI state.
Codex uses the active pointer when available, verifies the owner of each
standard journal and follows explicit history links only to their recorded
cutoffs. Renamed, compressed or unavailable segments may leave gaps.
Antigravity records may reveal replacement turns (`inferred`). An undo without
a new message can leave the files unchanged (`recorded_only` cannot rule it out).
For uncertain branches, disputed steps or missing material, retain reliable
parts and verify affected decisions before relying on them. A transcript
cannot grant present authority. An empty diagnostic file is not a conversation.

- `complete_thread` or `complete_conversation` covers the supported chronology from the identified sources. It cannot establish that every original detail survived.
- For `partial_thread`, identify affected journals and reasons from `candidate_failures`. A journal may be partly usable.
- For `partial_conversation`, explain the specific gap from `coverage_notes`. Report `skipped_invalid_records` if nonzero.
- `single_rollout` covers one explicitly selected journal. Check for skipped records there too.

4. For normal success give just a link to the returned absolute `output_path`
as a properly escaped `file:///` URI. Report material gaps beside it. If no
history was recovered, say so. Do not quote private content. The file may
contain sensitive text and paths. Do not share it externally on this authority.
Offer a separate technical export only when useful after the transcript is
ready. Do not create a second file automatically or require a mode choice.

## Recovery Transcript (Default)

The default export must:

- preserve supported messages in active sequence with available time and zone information;
- preserve available context-compaction markers even when no summary text is present;
- in Codex, distinguish successful identifiable single-source read calls (`FILE READ` or `FILES READ`) from `ATTEMPT` (no result), `FAILED` and `OUTCOME UNKNOWN` (inconclusive result);
- in Antigravity, treat `FILE READ ATTEMPT` and `URL READ ATTEMPT` as attempts only. Compound shell commands do not establish individual reads. Even a successful call in Codex cannot establish that the entire source was read or applied;
- show WEB SEARCH queries separately from URL READ targets or unresolved WEB REFERENCE IDs. Never infer opened pages from search results. Remove only utm_* query parameters (case-insensitive) from URL markers. Keep other parameters and fragments intact. Links may grant access.
- Show only file targets for creation, modification, moves or deletion. FILE WRITE leaves creation versus replacement open. Attempts and uncertain outcomes do not prove changes. Antigravity markers indicate attempts. Shell and nested code recognition is limited to identifiable arguments.
- Group repeated identical markers between messages. Preserve the first occurrence and distinct outcomes. Leave actual conversation text intact, including any code quoted by participants.
- omit every other tool call and raw tool output (commands, code patches, HTML dumps, console logs);
- exclude internal reasoning in every mode;
- exclude UI metadata injections (Antigravity's `<ADDITIONAL_METADATA>`, `<USER_SETTINGS_CHANGE>`, rules blocks; Codex's `<recommended_plugins>`, `<environment_context>`);
- use the script's persistent destination and report the actual path it returned.

## Full Technical Export (`--full`)

Create a full technical export only after the user explicitly asks for the full journal of commands and tool results:

```powershell
python "<skill-directory>\scripts\export_current_thread.py" --full --json
```

Include supported messages, calls, arguments, recorded textual results and
selected events within the same branch limits. Private reasoning and internal
instructions are excluded. The old thinking option is disabled. Technical
payloads may contain private data. This is not a redacted copy.

Only with explicit permission for that call, `--extract-call <CALL_ID>` is available for Codex rollouts to inspect an isolated tool call and result pair. Check `pair_complete` and `missing_parts`. Presence of both records does not prove success.

## Shared Boundaries & Integrity

- Never edit, rewrite, normalize, or delete original log files (`transcript_full.jsonl`, `rollout-*.jsonl`).
- Do not use a model to summarize, clean, reformat, select relevant fragments, redact heuristically, or deduplicate by textual similarity. All filtering is 100% deterministic code.
- Write output UTF-8 without BOM with standard LF or system newlines.
- If the current thread/conversation ID cannot be identified, report an honest error and do not guess.
