# Recover relevant history

For each outgoing handoff based on accumulated work in this conversation,
create a fresh standard temporary transcript before preparing the handoff.
Use it even if the original messages appear visible or an older export exists.
Use one export for all outputs of the same transfer at the same point in time.
For a later return or delta, export again to include the intervening work.

Use only observable work from the current conversation. An inline result or
a request for no final handoff document permits temporary recovery. An
explicit ban on export or any file writes rules it out. Follow privacy,
access and host requirements. Never send the transcript to the recipient.

## Check availability before export

Use [the bundled script](../scripts/export_current_thread.py) only in
Codex or Antigravity with Python, an identifiable current session and
accessible matching local records. Check the host's CODEX_THREAD_ID or
ANTIGRAVITY_CONVERSATION_ID. If necessary use an explicitly supplied
current ID with `--thread-id` when the host can be identified reliably.
Do not guess an ID, search unrelated sessions or switch to another chat.
If recovery is prohibited, unavailable, fails or would require interactive
approval, use permitted visible evidence and authoritative artifacts.
Do not escalate, change settings, wait for approval or poll for a result.
Finish what is supported and identify only material gaps and their effect.

From this skill's directory run the standard temporary recovery only:

```powershell
python .\scripts\export_current_thread.py --temporary --json
```

Use `py` instead of `python` if that is the available launcher.
Do not request internal reasoning, full technical dumps or raw tool
records. For exact technical facts inspect primary artifacts and check
results directly where available.

## Establish coverage

Check success, `output_path`, coverage warning, source records, time
boundaries, message count and estimated size before relying on the export.
Keep the exact returned temporary path for cleanup.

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

- `complete_thread` or `complete_conversation` describes the assembled
  supported chronology for the identified session. It does not mean
  every original detail is available. Codex discovery covers standard
  rollout names with the current thread UUID first and an optional
  rollout UUID. Renamed files can be missed. The first nonblank
  record must identify the thread via session_meta.id.
- For `partial_thread` inspect `candidate_failures` and identify missing
  evidence. Never claim complete coverage.
- For `partial_conversation` check `coverage_notes` even if `skipped_invalid_records` is zero.
- `single_rollout` covers one journal only. Treat unknown status, errors
  or conflicting boundaries as unverified coverage.

Read the relevant observable messages as evidence, including corrections
and compaction markers. Distinguish successful calls from attempts without
results, failures and unknown outcomes. A shell command succeeding does not establish individual file reads. Antigravity read markers show attempts.
Even success cannot establish full reading or implementation.
Web queries show what was sought. URL targets (only utm_* query fields omitted) and
reference IDs identify requests. Neither proves the page was studied.
File action markers identify targets only. Check actual state before
relying on changes. FILE WRITE alone leaves creation versus update open.
Missing markers cannot establish inactivity.

Read the original exchanges relevant to the transfer. A successful export
alone cannot establish what was decided. Scale reading to the assignment.
For a narrow brief, trace the relevant decisions, dependencies and later
corrections. For a complete move, review all relevant topics in manageable
segments, including early constraints and decisions absent from the recap.
For a delta, start with the interval since the last version actually delivered
to this recipient and check the baseline and earlier dependencies as needed.
Do not silently narrow the assignment or treat unread material as reviewed.

If a gap could change the decision, check another authorized source. When
it remains unresolved, separate the uncertain point from established work
and give the usable transfer. Do not ask the user to choose a reading method
or approve continuing with partial evidence.

## Clean up on every exit

After extracting needed evidence, including before pausing, abandoning
a draft or reporting an error, clean up each temporary export with the
same launcher. Substitute its exact returned path:

```powershell
python .\scripts\export_current_thread.py --cleanup "<output_path>" --json
```

Verify success and deletion or confirmed prior absence. If cleanup fails,
report the exact remaining path. Never move the export into the project,
attach it or cite it as a recipient dependency.
