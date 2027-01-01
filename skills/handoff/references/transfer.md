# Prepare a transfer

## Work backwards from the recipient

Identify the next activity, decisions it involves, and the understanding
needed to make them. Establish what the recipient already has, including
accessible instructions and documents. Fill the gap. Do not assume shared
history, workspace, tools or installed skills.

Check only evidence that can change the result. For project work this can
include the root, branch and commit, pending changes, untracked artifacts,
running processes, errors and actual checks. Inspect significant current
artifacts where possible. User decisions establish intent, current artifacts
establish implementation, and checks establish only what was verified.
Keep discrepancies visible. Refer to approved plans rather than designing
unresolved work during transfer.

For each omission ask whether a competent recipient could reasonably choose
differently, misunderstand the user, repeat a failure, lose a result or
reopen a settled issue. Preserve meaning over brevity. In particular:

- Retain material reasons, evidence, alternatives and why they were rejected,
  changes of understanding, assumptions, open questions and failed attempts.
  Distinguish facts, hypotheses, recommendations, approvals, implementation,
  verification and superseded decisions. Include whose judgment mattered.
- When a decision depends on circumstances and a material change that
  would alter the choice is known, briefly include it with the decision.
  Don't invent triggers or require one for every decision.
- For continuation, preserve progress, remaining work and the resumption
  point. For a next stage, include the accepted prior output and dependencies.
  For delayed work flag facts needing a freshness check.
- For exploration, retain the original interest, live tensions and promising
  directions without inventing a deliverable or deadline. For an independent
  review, supply raw evidence, scope and criteria while withholding judgments,
  verdicts or proposed fixes that would bias it.
- Carry forward relevant user corrections and collaboration preferences
  appropriate for this audience. Distinguish explicit requests from inferences
  and local constraints from enduring preferences. Omit credentials, secrets
  and unnecessary private information.

Include critical decisions, dependencies and constraints up front. For large
sources, distinguish what must be read before starting from what can wait.
Give a usable path or URL and explain when and why to consult it. If a
source is inaccessible, include the necessary substance where authorized
or identify exactly what must be supplied and what depends on it.

## Assign work and arrange a return

State the purpose, boundaries, desired result and observable completion
condition when one exists. Preserve required order and stop conditions
without prescribing an invented implementation. Explain who directs the
work and where results belong. Anticipate known needs of the parent while
leaving room for unexpected findings.

Where continuity depends on another agent, include a short role-specific
instruction to use Handoff if available for intake and/or the eventual
return. Explain the obligation in plain language so the task works without
the skill. For humans omit agent instructions. Let an executor working
with the user know which evidence to retain during collaboration.

Prepare the agreed return when the main assignment is complete. Include
the actual outcome, evidence, remaining limits and implications for the
parent. Identify significant departures from the brief, their causes,
user decisions versus executor proposals, and affected earlier conclusions.

For an interim request, return current progress. Otherwise keep working
through solvable obstacles. When the participating user can resolve a
blocker, ask them directly. If an outside decision is needed or findings
materially affect parallel work, prepare a timely interim update with
progress, attempts, the decision needed, and conditions for resuming.
Do not imply the assignment is finished.

After the first return, let discussion continue uninterrupted. Offer an
update when further work reaches a meaningful result. Prepare one on request.

## Update an earlier transfer

Find the last version actually delivered to this recipient. Drafting,
delivery and incorporation are distinct. Use reliable delivery evidence
or the user's account. Do not demand proof of incorporation. If the
baseline matters and is unknown, ask which version was passed on.
When offering an update, mention that an unsent draft can be replaced
with a complete current version.

- If nothing was sent, produce one complete updated transfer.
- Otherwise give changes since delivery, including additions, corrections,
  withdrawals, reasons and effects. Identify what they replace. If changes
  are too intertwined, provide a clear consolidated replacement.
- If prior information was visibly misunderstood, restate what is needed.
  When updating a standing document keep it coherent for a fresh reader.
  A separate message to a returning reader may contain only the changes.

## Choose delivery after selecting content

Honor an explicit format. First reuse accessible sources. Prefer a direct
message when it carries the remaining material as well as a file. Create
a separate document only on request or when it materially improves
completeness, usability, accessibility, retention, updating or reuse after
accounting for copying, sharing and maintenance. A writable directory or
a long conversation alone proves no benefit.

For a file, check recipient access and required lifetime. Never rely on a
local path outside the recipient's reach. Use an accessible attachment
if available and authorized, or deliver the substance inline. If the user
requested a file for manual sharing, identify what to attach.

- Read a specified existing handoff before updating it in place. Preserve
  unrelated content. For a new file use the user's destination if supplied,
  otherwise create `<project-root>/.handoffs/handoff-<topic>.md` only when
  needed. Use a short lowercase kebab-case topic and suffix collisions
  with `-2`, `-3`, etc. Never overwrite an existing file for a new transfer.
- Outside a project use the OS temporary directory if its lifetime suffices.
  If durable storage matters and no destination is evident, clarify where
  the material should remain accessible. Leave project configuration,
  `AGENTS.md` and `.gitignore` alone.

## Deliver the usable result

Write in the requested or recipient's language, defaulting to the user's.
Use only sections that help this recipient. Do not narrate the chronology.
For a manual AI prompt give one complete fenced `prompt` block. For an
informational return give a ready-to-paste message without manufacturing
a task. For a file give its absolute path and a short companion message
explaining its purpose and expected response without repeating the file.
For authorized native delegation use the assignment directly. Add only
material access or coverage notes. Do not activate product-specific modes.
