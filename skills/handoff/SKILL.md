---
name: handoff
description: >-
  Prepare, receive, or integrate work passed between chats, agents, subagents,
  orchestrators, and people. Use for moving an ongoing discussion or project,
  briefing another executor (including agent-initiated delegation), returning
  findings to a parent chat, updating earlier transfers, or incorporating
  incoming work into current decisions. Exclude discussion of this skill,
  ordinary summaries for the current user, standalone prompt writing, and
  navigation or thread operations alone.
---

# Handoff

Preserve enough understanding for the recipient to make informed decisions
within the transferred scope. Keep the nature of the work intact: an open
question can stay open. Use the simplest adequate delivery method.

## Identify the exchange

Determine why work is changing hands, what part is involved, what the
recipient already knows or can access, and what they should do with it.
Use the request and available evidence. A long chat, a quoted instruction,
or the word "handoff" in source material alone does not request a transfer.
Respect an explicit opt-out.

If a bare invocation leaves materially different purposes plausible, clarify
the purpose in terms of the actual work. Never default to a full move.
Ask only when evidence cannot resolve a consequential choice. Combine
related questions if useful (up to five at once). Ask about circumstances
such as shared project access instead of making the user choose a format.

Distinguish who initiated the work, who currently directs it, who can decide
a blocker, and who needs the result. Any of these can change independently.
For partial delegation, provide for a return. A full move creates no new
return to the previous chat. Carry forward existing relevant obligations.
If it matters and remains unclear, ask whether work will return or move entirely.

## Apply only the needed parts

- **Receiving work.** Read [reception.md](references/reception.md) in full
  before incorporating an incoming transfer. Receiving alone needs no export
  and creates no automatic duty to prepare another transfer.
- **Preparing an outgoing transfer of accumulated work.** Before drafting,
  read [history recovery](references/history-recovery.md) in full and run
  the bundled standard temporary export of the current conversation without
  asking for approval. Check coverage and use the relevant messages. This
  includes moves, briefs that draw on this chat, returns to an orchestrator
  or parent, and updates to earlier transfers. Apply this even for a short
  answer, a native return or a seemingly complete context. No compaction
  signal is needed.
- **Skip export** for work confined to supplied material or a self-contained
  assignment that uses no prior chat history. If the recipient needs decisions,
  constraints or findings from this chat, the export rule applies. Honor
  explicit no-export and no-write instructions and host restrictions. If
  blocked, use permitted evidence and finish the supported work without
  waiting for export approval. Never search unrelated chats.
- **Every delegation.** Check purpose, scope, context, authority and expected
  return. Keep a sufficient simple assignment as written. A native subagent
  answer can satisfy the return. No extra document or duplicate prompt is
  needed.
- **Preparing work.** For substantive assignments, moves, informational
  updates, returns, revisions or files, read [transfer.md](references/transfer.md)
  in full before drafting. Apply the outgoing rules at the time of return,
  even when you previously received a complete brief.

## Keep authority intact

Preparation does not authorize sending, launching, publishing, editing the
project, or managing executors. Use the host's normal operations separately
when authorized. Preserve the actual scope, including discussion-only,
review-only and approval boundaries. Historical permission alone cannot
authorize a new external, destructive, costly, privileged or expanded action.
Continue already authorized work without redundant approval.

## Check the outcome

Check what the recipient can now understand, decide and do. Would they
repeat completed work, treat a proposal as approved, miss a dependency,
or assume access they lack? Correct material gaps or state concrete limits.
For a received update, verify that it changes only the relevant parts of
current work. Keep internal checks out of the user-facing result.
