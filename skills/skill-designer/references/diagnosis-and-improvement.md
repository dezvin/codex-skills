# Diagnosis and improvement

Use the available evidence to narrow an existing skill problem before changing
its design. Review improvements as well as failures. A review may end with
a recommendation to preserve the current behavior.

## Find the actual target

Establish the intended effect and the first observable mismatch. Identify the
copy the user meant, its scope, the actual invocation path, relevant callers,
references, scripts, inputs, settings and the delivered artifact. Look for a
duplicate name, stale session or an alternate packaged version when it could
change the diagnosis. Compare the effective files with the relevant design,
not just with a repository timestamp.

Use available evidence. A user report establishes a symptom. A file shows
what is specified. An execution record can show what happened. A downstream
check establishes only the property it actually measures. A recent edit or
an older authoring tool alone proves no defect. Do not infer unseen execution
or require a reproduction run for an actionable static finding.

## Locate the first divergence

Trace a representative request to its use. Enter near the symptom and move
backward until a change could prevent it. Follow the affected dependencies
forward as well. Distinguish the first observed divergence from a proven cause.

| Where the result diverges | What could separate explanations |
|---|---|
| Wrong or missing skill | What the client exposed before selection, explicit versus implicit request, collisions, scope, exclusions |
| Right skill, wrong route | Actual input, branch cue, missing context, instructions competing for the same decision |
| Needed material unused | Was it present, visible, discoverable before the choice, understood and applicable? |
| Poor judgment | Did the method supply the relevant distinction, an alternative, a limit and enough evidence to choose? |
| Valid plan, wrong operation | Actual parameters, script logic, format or version differences, missing data, permission or tool |
| Good intermediate work, poor outcome | Lost state, a late check, insufficient time, a stale handoff or an unusable delivery |
| Claimed success without the effect | What was checked, which record changed and what the intended recipient can observe |

When multiple causes fit, identify an observation that would favor one over
another. Inspect existing artifacts or source behavior where permitted.
If the evidence cannot decide, give the strongest grounded diagnosis and
the missing distinction. A plausible risk is different from a defect visible
in the implementation. Do not assume the model forgot a rule merely because
the final result omitted it.

**Example.** An exporter claims to preserve interruptions. A successful
status accounts for all input files. The source contains an interruption
event but its record type falls through a parser branch. The first repair
belongs in event handling. A separate completeness check can compare
eligible source events with the output in order. A missing summary in the
source is different from a summary the exporter discarded. A stricter
sentence about being thorough fixes neither.

## Choose the reach of a change

- A local mismatch with a clear cause and intact surrounding contract warrants
  a narrow change. Recheck the affected path and adjacent case.
- Repeated failures with a shared dependency suggest a change at the common
  decision, data boundary or resource. Retain working exceptions.
- A partial redesign fits when purpose remains sound but several interacting
  decisions, interfaces or recovery paths no longer support it.
- Reconsider the overall design only if the goal, chosen surface or fundamental
  assumptions make local repair ineffective. Preserve independently useful work.
- If the determinant is outside the skill, identify who controls it and what
  fallback is feasible. Do not compensate with a larger prompt.

Look for value even when the current route succeeds. What effort does the user
or another agent routinely supply? Which unusually good case reveals an
unrecorded cue? What could be eliminated or moved earlier? A capability
already supplied elsewhere may need a better connection rather than a copy.
Prioritize by consequence, reach, recurrence, reversibility, feasibility and
the cost of displacing a useful approach. Separate an in-scope opportunity
from a proposal to change the product.

## Protect useful behavior

Identify the decisions, exceptions, evidence and working fallback that must
survive. Check a representative old success, a case where the decision should
change and a legitimate alternative that should stay available. Use only
the comparisons that matter. For a newly observed failure, ask what a proposed
fix might wrongly block or encourage. Inspect the path from entrypoint through
the actual resource and onward to the recipient. A reference nobody has
reason to open in time does not preserve the method.

For a consequential revision, state what to keep, change, add, remove and
leave untouched as relevant. Tie each change to its reason and the evidence
that would settle it. For a simple change, one precise boundary suffices.
Keep the comparison in the project. The implementer should check the final
files against the user's requirements and corrections as well as the project.

For a group review, establish how candidates entered the set. Distinguish
local edits, first installation, publication, unchanged copies and generated
files. Evaluate each on its own contract. Report shared findings once, with
target-specific evidence and exceptions. An audit of a group is not permission
to rewrite it.
