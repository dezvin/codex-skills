# Architecture and freedom

## Choose a home for each requirement

Trace representative work from discovery to actual use. Ask what must persist,
what can vary by project, what requires access or computation and what needs
enforcement. A reusable specialized activity can justify a skill. A mixed
workflow may require more than one mechanism.

| Need | Likely home |
|---|---|
| One-time intent or a local exception | Current request |
| Stable project conventions | Project instructions or rules |
| Retained facts, preferences, decisions | Existing authorized context, record or memory with a freshness check |
| Reusable judgment, method or workflow | Skill instructions with focused supporting material |
| An independent role with a distinct context or tool scope | Custom agent or subagent where supported and authorized |
| Exact transformation, reconciliation or validation | Code, schema or service |
| External data or actions | Authorized tool, connector or MCP integration |
| Mechanical restriction | Actual permissions, isolation or a verified policy control covering the action |
| Harness behavior or model settings | Supported configuration |
| Scheduled or monitored work | Available automation or service |
| Distribution of a package | Plugin or other supported distribution channel |

Use the smallest combination that supplies the required capability. Avoid a
skill when another surface fully solves the problem. A skill cannot provide
its own permissions. For a proposed hook, check the event, tool coverage,
failure behavior and whether a skipped or broken hook permits the operation.
An advisory or fail-open check cannot provide a hard guarantee.

## One design across environments

By default design one shared skill for Codex and Google Antigravity. Preserve
an explicit specialization or an actual host-specific requirement. Avoid a
platform questionnaire and parallel copies. Use the same method, vocabulary,
files and completion criteria where possible. Keep the host-specific part
at the actual point of difference.

Check current local settings and the relevant official documentation when a
change in behavior, conflict, capability or limit could alter the decision.
Prefer the target client's evidence over assumptions about a product family.
Useful starting points are the official Codex Skills and Hooks pages and
Antigravity Agent skills documentation. Do not require a fresh platform
survey for every project.

- **Discovery.** Use a distinctive, meaningful folder and skill name. Some
  Codex clients may initially expose only names and locations. Antigravity
  can use descriptions and may reduce what is visible when context is tight.
  Do not rely on an exclusion buried in a long description. Keep an essential
  boundary in the body where a wrong route would matter.
- **Metadata.** For a shared new skill, start with a lowercase hyphenated
  `name` matching the folder and a concise third-person `description` in
  YAML frontmatter. State the purpose and realistic discovery terms. Add
  exclusions for likely collisions. Keep procedure and resource routing out
  of the description. Preserve supported metadata and existing invocation
  policy unless the user changes them. Treat `agents/openai.yaml` as
  optional Codex metadata. Do not rely on its policy to govern another
  client. A hidden menu entry and disabled automatic selection are different
  properties. Separate discovery from permission to perform an action.
- **Placement.** Resolve the intended installed location, scope and name
  collisions before suggesting changes. A shared personal location can be
  `~/.agents/skills/`. Check for higher-priority or duplicate copies, local
  versus remote access and user-specific placement rules. Repository copies,
  plugin caches and installed user skills can differ.
- **Resources.** Use portable relative paths and direct links from
  `SKILL.md` to supporting references. Consider both byte and line limits,
  metadata exposure and whether the client preloads or reads on demand.
  Keep critical routing within what is actually visible. Account for
  platform-specific tool invocation, file access and state lifetime.
- **Parity.** Check each dependency against the target environments.
  Preserve the result and permissions through an equivalent route when
  possible. If no equivalent exists, identify the exact capability affected
  and what remains usable. Do not silently degrade the output or require a
  host-exclusive helper for the shared method.

For changes that rely on a platform limit, distinguish discovery metadata
from preloaded bodies and on-demand reads. When a live check is needed, use
the official Skills documentation for the particular client. Include room
for the material a reader must see at activation. Check the actual encoded
bytes and lines of the affected file. Do not turn a technical limit on one
surface into a global writing target.

## Choose structure by the work

Use these as starting points. A custom structure is appropriate when it
captures dependencies that combinations of existing patterns would obscure.

- **Sequential workflow.** A later action requires a prior output.
  Preserve ordering, prerequisites, failure recovery and evidence of success.
- **Iterative refinement.** Feedback can improve the result. Define the
  comparison that matters, when to switch strategies and when to stop.
  Keep an already useful result recoverable during revision.
- **Context-aware selection.** An observable difference changes the route.
  State what to do when that difference is unknown.
- **Domain intelligence.** Specialized knowledge changes a judgment.
  Make it accessible while it can still affect the result.
- **Multi-service coordination.** State crosses boundaries. Identify who
  owns each result, how partial outcomes are detected and where to resume.

Name what each part produces, how it affects the next part and where the
recipient can use it. A diagram or decision table is useful only if it makes
a dependency easier to see.

## Calibrate freedom by function

For each consequential choice, consider the purpose of the constraint,
the cost of omitting it, the useful strategies it excludes and whether the
same purpose survives a less restrictive form. Keep an explicit requirement
or necessary order exact. A preferred route with legitimate variants can
use a decision rule or example. Where several strategies are sound, specify
the effect, criteria, boundaries and feedback that distinguish good work.
Retire a constraint only if its function is dispensable or preserved elsewhere.

Set knowledge depth, practical support, method freedom and strength of
verification independently. High stakes may call for stronger evidence
and an exact approval boundary while leaving the analysis open. An importer
may require a fixed column order without constraining how the rows are found.

Consider decomposition, reasoning effort, tools, verification and orchestration
independently of instruction detail. Split work for real dependencies,
specialization or independence. More reasoning cannot retrieve an inaccessible
fact. A skill cannot set a model budget or create an independent executor by
declaration. Keep decisions with the environment that controls them.

## Allocate resources

Walk a normal task and a materially different one where useful. Identify what
would otherwise be rediscovered, rewritten or lost. Include only resources
that support those cases.

- Keep purpose, common decisions, critical boundaries and explicit reference
  cues in `SKILL.md`.
- Put substantial conditional methods, examples, schemas or domain knowledge
  in focused references. Give each a real load condition at the point of use.
- Choose scripts for recurring exact or fragile operations when the benefit
  justifies maintenance. Specify inputs, outputs, dependencies and failures.
- Use assets for material that belongs in the result. Avoid empty directories,
  auxiliary authoring records and conventional resources without a job.

Review the actual route under the information available at each step. If a
reference is difficult to locate, improve its cue before adding infrastructure.
