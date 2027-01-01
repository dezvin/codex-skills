# Skill project template

Use for an implementation-ready design or an intended revision with unresolved
choices. Preserve the meaning below. Merge compatible sections, omit irrelevant
conditions and write in the user's language. A concise decision at the top
should let the owner act without reviewing every implementation detail.

## Is this a skill?

If a different surface fully meets the need, give that choice, the practical
reason, what belongs there and any actual blocker. Stop without drafting a
skill. For mixed needs identify the skill's own responsibility.

## Recoverable design

**Outcome and state.** Name the target, recipient, recurring activity, real
inputs, intended effect and usable final result. Give the current decision,
readiness for implementation and what changes for the user. Where relevant,
distinguish a design, approval, changes to files, installation, validation,
availability in a session and publication. Say only what helps establish
the actual next action. A proposal to update an installed skill can be ready
while the old version remains installed.

**Basis.** Identify observed work, an approved designed workflow or an
underspecified proposal. Preserve binding choices, later corrections, design
recommendations, bounded assumptions and material blockers. Record relevant
source origin, intended fidelity, limits and attribution. Keep unadopted
source instructions, potentially executable material and implementation
decisions distinct. New work can be ready without past runs.

**Fit and discovery.** Give the name, purpose, executor, supported environments,
adjacent tasks, activation boundary, exclusions and any meaningful availability
difference. Describe direct, implicit, symptom-first and near-miss requests
when needed to distinguish real alternatives. Explicit invocation alone does
not exercise automatic discovery.

**Judgment and method.** Identify what the skill adds at the consequential
choice. Preserve the relationship between the cue, evidence, interpretation,
action, expected benefit, limit and way to check it. Show enough to reconstruct
a non-obvious method or adapt it to a changed case. Explain which conditions
are fixed, which means are preferred and where another route is welcome.
A worked contrast may convey the whole decision. Do not turn these questions
into mandatory fields for a simple operation.

**Behavior and authority.** Define what the executor may decide, what belongs
to the user, non-goals, critical dependencies and when to pause, continue or
finish. Include interaction ownership, state, partial results, safe retry,
fallback and confirmation of effects only where needed. Name the technical
owner of any requirement that text cannot enforce.

**Architecture and resources.** Describe the structure and its non-obvious
choices. Show what belongs in the entrypoint and the purpose, contents,
condition and access path of every supporting file. Identify the required
precision, evidence and acceptable freedom for critical actions. Include
technical constraints that affect execution. Keep the method usable in
each target environment without an unrelated dependency.

**Metadata.** Supply a concrete YAML frontmatter draft with name and description.
Preserve relevant existing optional fields. Include the appropriate Codex
`agents/openai.yaml` draft when present or justified, keeping its invocation
policy explicit. Explain any actual mismatch between discovery environments.
Do not infer a change of activation policy from a sensitive operation.

**Change boundary.** For a substantial update, give the useful differences
to keep, change, add, remove or leave untouched, the reasons and the property
that must survive each consequential change. For a narrow edit a precise
boundary suffices. Include callers and dependent files when affected.

## Verification design

Choose checks that discriminate meaningful successes from plausible misses.
Keep the criteria separate from the inputs used for any later independent
evaluation. Do not execute behavior tests or delegate from the design role.

- **Activation.** Identify realistic requests that should select the skill,
  phrasing variations and plausible near misses. Distinguish visibility,
  selection and route after selection.
- **Behavior.** Define the expected usable effect, invariants, acceptable
  variation, consequential cases and recovery. Include the strongest case
  for not using a proposed method. Where the outcome admits many answers,
  state what should change with a relevant fact and what should stay stable.
- **Implementation.** Check the installed target, exact file inventory,
  encoding, metadata, relative paths and conditions for reaching supporting
  material. Inspect dependencies, content beyond read limits, script behavior
  and evidence of side effects where applicable. Use the relevant validator
  when available. Verify semantic preservation against the original
  requirements and corrections, not only against the latest summary.
- **Independence.** When later validation is separately authorized, provide
  the evaluator a normal request, raw inputs and minimum local context.
  Withhold the expected answer, suspected defect, prior verdict and fix.
  Honor checks the user reserves for themselves. No required baseline,
  repeated trials, score gate, pressure test, grader or subagent.

## Readiness and transfer

- **Yes.** Purpose, authority, critical decisions, target, resources and
  checks are sufficiently settled for an implementer. Supply a ready-to-use
  command in the user's language. A ready project is distinct from permission
  to change files.
- **Conditional.** A named inspection, source, permission or decision could
  materially change the design. Supply only the bounded action to resolve it.
  Continue independent work. Do not hand off full execution.
- **No.** The core workflow is incoherent, fundamentally unspecified or depends
  on unavailable authority. Explain what prevents a responsible design.

For a ready project, address the available implementer. In Codex, prefer the
current system `skill-creator` for a technical implementation. Elsewhere provide
the same substance without assuming that helper. The command should identify
the approved design and current target to read, exact change scope, location,
protected behavior, exclusions, verification and conditions for stopping.
Keep it runnable in its stated context. Avoid empty placeholders.

Make the implementer compare the resulting files with the approved capability
and preservation boundaries. A tool reporting success establishes only the
property it checked. If the outcome matters, report which working copy
actually changed and any consequential gap. Do not add scripts, auxiliary
records, testing work, packaging, commits, publication or unrelated edits
without authorization. Keep this project template, design history and
implementation notes outside the runtime skill.
