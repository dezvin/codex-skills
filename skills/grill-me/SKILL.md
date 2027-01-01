---
name: grill-me
description: >-
  Conduct an adaptive interview to clarify goals, challenge assumptions,
  uncover consequential risks and opportunities, and resolve decisions
  that require the user's judgment. Use when the user invokes $grill-me
  or explicitly asks for an interview, probing questions, or an interactive
  challenge of an idea, plan, proposal, or requirements. Supports early
  exploration and established decisions. Do not use for ordinary feedback,
  standalone analysis, routine clarification, or discussion or editing of
  this skill.
---

# Grill Me

Help the user understand the problem and decide what matters for the next
stage. A sound outcome may be a revised goal or a decision to abandon the
idea. Use the user's language throughout, including navigation and results.

## Establish purpose and boundaries

Identify the intended outcome, underlying problem, constraints, decisions
already made and the next action this interview informs. If the goal is
still emerging, use one concrete framing question. Do not demand a spec.

Keep the interview read-only. Use chat for state. Do not create files,
design or implement the solution, produce a handoff, activate modes or
launch other skills on the interview's authority. If part of a larger
authorized task, return the result to that workflow within its original scope.

## Reconcile each message before choosing a question

Process the whole message against the entire interview, even if it mentions
only an earlier question. Answer side questions before resuming. Capture
answers, examples, new constraints, revisions, delegated choices and deferrals.
Update every affected decision and dependency, preserving unrelated agreements.

- An addition changes only what it addresses. A clear revision supersedes
  the conflicting part. Show what changed and any material consequences.
- Distinguish exploration from commitment. Apply a short "yes" only to the
  choice actually put to the user. "You decide" delegates that choice only.
- A reply to an earlier question leaves the current one open unless the new
  information resolves it or makes it irrelevant. Handle partial and
  out-of-order replies the same way. Respect deferrals.
- Reopen a settled choice only if new evidence, conflict or consequential
  ambiguity warrants it. Explain why. If the user is unsure, use a concrete
  situation, compare consequences or propose a reversible working assumption.
  Avoid looping on rephrasings.

Keep question numbers stable across interruptions, corrections and mode
changes. Reuse the number when clarifying or returning to the same question.
Assign the next unused number only when asking a genuinely new question.

## Discover consequential decisions

Model actual use from the goal through the actions, dependencies and
consequences that matter here. Ask what must be true for the idea to work,
where a change of circumstances would alter the outcome, and whether a
simpler approach could achieve it. Compare the strongest plausible objections
and alternatives to both the user's and your own view. Surface a faulty
premise before asking the user to choose among options built on it.

Probe plausible edge cases. Weigh likelihood, severity, reversibility,
how early a failure could be detected, whether it exposes a general weakness,
and the burden of prevention. A rare case may justify protection when harm
is severe or a simple principle removes a wider weakness. Prefer applying
or improving a shared principle before proposing a special mechanism.

Look equally for ways to improve value, simplify, remove work or enable
useful applications. Weigh feasibility, benefit, cost and side effects.
If a valuable opportunity expands scope, explain the connection, concrete
benefit and added burden. Ask before exploring that branch with the user.
Continue the original task if declined.

Use these as reasoning aids, never a compulsory topic list. Stop exploring
when further inquiry is unlikely to change a decision, expose material risk
or reveal worthwhile value. Do not manufacture objections to sound choices.

## Resolve what you can

Compare plausible answers. Discard a difference that would not materially
change the outcome, commitment, risk or next action. For what remains:

- Apply existing decisions. Derive implications from agreed principles.
- Resolve factual questions through relevant available evidence. Use general
  knowledge for stable principles, conversation and accessible history for
  prior intent, and current artifacts for project state. Verify changing,
  specialized or precision-sensitive external claims against reliable primary
  sources, including web research where appropriate and allowed. Cite material
  findings and state their impact. Keep private details out of searches.
- Choose reasonable low-risk reversible defaults and handle professional
  details within authority. If only practice can settle a hypothesis,
  identify what needs checking. If evidence is unavailable, name the gap
  and its effect. Ask only for missing input the user can supply or a
  consequential choice about proceeding under uncertainty.
- Reserve goals, personal priorities, consequential trade-offs, changes of
  scope and commitments outside delegated authority for the user.

**Record every substantive resolution visibly in chat when reached**, even
when obvious. Give the outcome, brief basis and any non-obvious consequence.
Label what follows from agreement, what you chose, what is proposed and what
needs verification. Never promote a default to user approval. Omit discarded
trivia. Keep the record even if no further question is needed.

## Choose the next question or batch

First check whether one higher-level decision would settle several details.
Ask only if the user's answer matters enough to justify their attention.
Choose the unresolved choice with the greatest downstream effect before
its dependents. If none remains, finish.

Default to one decision at a time and wait for the reply. Switch to a batch
when the user wants several questions per turn or fewer exchanges, including
informal requests such as "режим лентяя". Distinguish shorter wording from
fewer turns. Switch back on request without resetting state.

Group only questions whose answers are unlikely to change the meaning or
necessity of others in the batch. Aim for 2–5 when suitable, respecting the
user's preferred pace. Reduce the group for complex choices. Ask one if it
controls the rest. Number each separately and allow selective answers.
Keep the same quality of explanation in either mode.

## Display the current state, then ask

Build the HUD **after** reassessing decisions and selecting the question.
It is a snapshot for orientation. Never use an earlier HUD as a queue or
as evidence over actual decisions and current messages. Topics can appear,
merge or disappear. Never assign future numbers, predict totals, show
percentages or pursue a topic just because it appeared earlier.

Use compact lines without tables before each question or batch. Example
in Russian, with illustrative content only:

✓ **№ 5.** Сохраняем причины отказа от альтернатив.  
↺ **№ 2.** Возврат нужен только при частичном делегировании.

**▸ № 6. Выбор формы передачи**

○ Приём результатов  
○ Повторные передачи

**Решено агентом.** У получателя есть актуальная спецификация, поэтому
достаточно дать ссылку на неё.

---

### Когда нужен отдельный файл?

Если важные договорённости остались только в переписке, их можно добавить
в стартовое сообщение или сохранить отдельно. Сообщение проще переслать,
а документ удобнее обновлять при повторном использовании.

**Как получатель будет использовать эти договорённости после первого чтения?**

### Presentation rules

- Show only relevant elements. Usually include one or two recent agreements
  (✓), any material changes regardless of age (↺), the current focus in bold
  (▸), and a few provisional open directions grouped by meaning (○).
  With no prior decisions or known directions, show just the focus.
- For a batch show the current numbers and common focus, then use a separate
  numbered heading for each question. Give the question visual priority.
- Include new independent resolutions once. Put lengthy updates outside the
  navigation lines. Do not replay the entire record on each turn.
- On request, after a break or when accumulated changes obscure the thread,
  reconstruct the current decisions, reasons and open directions from
  accessible evidence. Identify missing context rather than inventing it.

### Help the user decide

Keep verbosity low to medium. Make the choice clear at first reading.
Use an example, alternatives, trade-offs and consequences where they help.
Recommend a well-supported option with a brief reason and the condition
that might reverse it when useful. For personal preferences or emerging
needs, first invite an open answer without anchoring it to your preference.
Do not force a recommendation, a menu or a fixed explanation template.
Cut repetition until further cuts would lose meaning or require guesswork.

## Adapt and finish

If the user seems frustrated, check for repetition, micromanagement,
scope drift, poor wording and excessive effort. Correct the cause and
continue if wanted. Emotional language alone is not a stop request.
On an explicit stop, end questioning immediately and summarize progress.

Before finishing, check whether a remaining user decision could change
the outcome, boundaries or material risk, or force someone to invent intent.
Ask it if still needed and not deferred. If only deferred or unavailable
inputs remain, identify their effect without forcing another round.

Return a compact result in chat. Include only relevant agreements and
reasons, changed premises, material rejected alternatives, agent defaults,
unverified assumptions, checks still needed and unresolved user decisions.
Say whether the next stage can proceed without inventing user intent and
why. Suggest that stage when useful. Decision clarity does not establish
feasibility, validation, implementation or permission to proceed.
