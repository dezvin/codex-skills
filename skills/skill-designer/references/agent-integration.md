# Agent integration, state and completion

Use the relevant parts when work crosses a skill, participant, tool, time or
service boundary. A single-session task with no such dependency needs none
of this infrastructure.

## Who owns the outcome?

Follow the result from initiation to use. Distinguish who requests the work,
who directs it, who can approve a consequential choice, who executes it,
who checks it and who needs the result. Roles may coincide or change.
A person can carry information manually between unrelated environments.

Give each significant action and result one owner at a time. Define why a
handoff occurs, the receiving side's next decision, what it can access,
the required evidence and limits, and whether a result must return. A partial
assignment may require a return. A complete move can end that obligation.
If the distinction matters and remains unknown, ask about the intended use.
A built-in return can satisfy the need without a second report.

Where independent judgment matters, share relevant facts, criteria and raw
material without revealing the preferred answer. Combine unique observations,
conflicts and source dependencies after the independent work. Several reports
based on one source add little independent evidence. Where independence has
no benefit, visible ownership of pending work can prevent duplication.

## Which capabilities belong together?

For each genuine dependency, specify the call condition, input, output,
authority, return point and failure behavior. A supporting skill may supply
a method without owning the final output. Resolve conflicting instructions by
their actual priority and purpose. Keep required order, silence and exact
formats where use depends on them. Adapt presentation that has no such role.
A helper's authority cannot enlarge the caller's scope.

Trace the resulting calls in both directions. If two participants expect the
other to start, finish or approve the same action, assign ownership explicitly.
Break cycles with a terminal result or return to the owner. Avoid repeated
interviews, summaries and validations that answer the same question.

Use existing capabilities directly where they suffice. An independent role,
a separate context or a specialized tool may justify another agent. Identify
what that separation adds and what information it loses. A design describing
delegation never authorizes launching it. If a helper is missing, retain the
function through an authorized equivalent or expose the exact limitation.
Keep independent review independent. One agent rereading itself is a different
kind of check.

## What must survive interruption?

For long work, identify the minimum state needed by the next decision. Prefer
an existing record that the intended recipient can access. Establish which
source settles user intent, current implementation, external state and delivery
when those differ. Store only authorized information. Do not create a standing
log, database or separate handoff file by default.

Preserve consequential decisions with reasons, current evidence, unresolved
observations and affected dependencies. A deferred commitment needs an
observable cue and a discharge condition. On resumption, recover the latest
applicable decision, actual progress, changes since the record, relevant
pending actions and any facts needing refresh. Invalidate dependent conclusions
when their premise changes. Keep unrelated work.

For incremental updates, track what actually reached this recipient. Preparing,
sending and incorporating an update are different states. An unsent draft
cannot serve as the recipient's baseline. Use a consolidated replacement if
the recipient lacks context or changes have become inseparable.

## External effects and reliable completion

Design the evidence of success before the operation. A request accepted, a
job finished, a file created, a recipient reached and a useful result may
all be different claims. Use the narrowest reliable check that proves the
required effect. Keep evidence relevant to consequences and avoid boilerplate.

For an operation with side effects, distinguish:

- **Not started or confirmed failed without effect.** Retry only within existing
  authority when the cause has changed or the route is now viable.
- **Confirmed complete.** Reuse the result. Avoid repeating the mutation.
- **Partial.** Identify the applied subset and outstanding work. Resume only
  what is missing. A compensating action needs its own authority.
- **Unknown.** Reconcile with the authoritative target, transaction record
  or other reliable evidence before retrying. Where the service explicitly
  supports safe deduplication, preserve the same operation identity and verify
  the scope and validity of that guarantee. Otherwise suspend only the
  dependent action and name the evidence or decision needed.

For example, an order creation request times out. The operation may already
have succeeded. A lookup by the original request identity can reveal the
order, a pending operation or a definite failure. An empty result from a
delayed index may settle nothing. A repeated request with a new identity
could create a second order.

Place any needed permission check before the effect. Specify a stopping
condition, a usable partial outcome and escalation for an unresolved material
risk. Where a technical guarantee matters, identify the actual enforcement
mechanism and the uncovered paths. An instruction by itself cannot enforce
a privilege boundary.
