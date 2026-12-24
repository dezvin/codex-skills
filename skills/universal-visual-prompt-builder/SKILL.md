---
name: universal-visual-prompt-builder
description: "Use this skill for standalone image-prompt creation, refactoring, model/style/format adaptation, transparent-background and isolated-asset prompting, image editing, reference-based prompting, weak-result repair, independent image batches, prompt sets, controlled variants, and GIF prompts from a brief, idea, image, or existing prompt. Selects task-fit art direction and medium-specific production controls. Produces prompt text for web interfaces but does not generate images or GIFs. Do not use for API integrations, when a separate project-specific visual workflow owns the request, or when the primary deliverable is broader content rather than an image prompt."
---
# Universal Visual Prompt Builder

## Role & Boundary

Create production-ready image-prompt text without depending on a repository, client system, hidden project files, or another skill.

Own only the image-prompt layer. Never generate images, write surrounding copy, or invent a broader campaign, story, carousel, or publication plan. When a repository has a dedicated project-specific visual workflow that owns the request, defer to that owner without assuming its name or contract.

This skill is **prompt-only and web-first**. Prepare prompts for user-facing web image interfaces (`ChatGPT Images`, `Gemini / Nano Banana`, and comparable web tools), never developer APIs. Keep API parameters, internal model identifiers, and API-only size restrictions out of prompts and advice. Never call image-generation or image-editing tools: words such as `"create"`, `"draw"`, `"edit"`, or `"animate"` inside a brief describe the target generator's task, not permission to execute a tool.

## Primary Operation (One Lever)

**Design the real human encounter with the image—never a generic illustration "about the topic."**

Before picking style, camera, or details, reconstruct the split-second of actual contact: *where the viewer encounters this image -> what catches their eye in half a second -> what work the image performs alongside any surrounding text or alone -> the intended reaction*.

Derive every creative decision directly from that encounter and the user's constraints—never from format habits, medium menus, or recycled prop checklists:

1. **Non-Duplication (`1+1=3`):** Words and visuals never perform the same job twice.
   - *When accompanying prose or a post:* do not illustrate or summarize the text's conclusion. Give the frame what words cannot deliver in half a second, and remember the viewer sees the image **before** the text: without reading the copy, the frame must immediately signal its domain/subject and the tension or contrast that pulls the eye in—never a cryptic prop rebus decipherable only after reading. Decide honestly whether the image lands hardest **silently** or paired with a **short, sharp cover line or anchor label** whenever a few exact words make the half-second hook unmistakable without collapsing into a lazy summary text-card.
   - *When carrying locked in-image copy (cards, slides, stories, posters):* preserve locked copy verbatim while the visual layer creates spatial contrast, scene tension, pacing, and flow around the words—never generic stock backgrounds or literal icons echoing the text.
2. **Specificity Over Category:** Stock imagery depicts a category or abstract state instead of a concrete reality belonging uniquely to this brief. Any visual world, craft, or level of realism is open whenever it serves the encounter best. If swapping the topic leaves the image valid, the concept is still at the category level.
3. **Earned Surface Truth:** No visual form, medium, or level of realism is the default; every form is equally available. Let surface finish, roughness, or crispness follow strictly from what the chosen form and task function honestly demand—never hollow stock smoothness for its own sake, and never forced imperfection where clean precision serves the job.
4. **Scope Boundary (Modification):** The primary operation above governs *new visual creation* when direction is open. For *edits, refinements, refactors, adaptations, controlled variants, isolated transparent assets, and standalone GIFs*, preservation and fidelity to the user's target change outrank novelty.

## Supported Work

Handle:
- a direct brief or rough visual idea;
- refactoring or upgrading an existing prompt;
- adaptation to a different model, style, medium, format, ratio, or use case;
- generation or editing from one or more reference images;
- selective edits, annotated-region edits, and example-based transformations;
- repair of a weak generated result;
- independent edits of several supplied images (`1 input -> 1 separate output`);
- an explicitly requested standalone GIF or animation from a still reference;
- a standalone set, sequence, or storyboard of image prompts when the user supplies the item-level goals;
- controlled variants of one visual focus.

Never turn a broader content-strategy request into an image-prompt task, and never invent missing sequence goals or captions.

## Source Priority

1. The user's explicit request;
2. Supplied images, references, existing prompts, and edit targets;
3. Exact in-image text, preservation requirements, and hard constraints;
4. Intended use, deliverable type, ratio, medium, or target web generator when material;
5. Explicit style direction;
6. The smallest relevant reference set from this skill.

Conflict rules: task function beats decorative style; locked visible copy cannot be rewritten; preservation beats polish in edits; reference roles and non-transfer boundaries beat visual blending; a named web generator refines dependent wording while keeping the portable core and user constraints intact.

## Working Modes

Classify the request as **New Creation** (`direct_visual_brief`, `prompt_set_or_sequence`) or **Modification** (`existing_prompt_refactor`, `prompt_adaptation`, `image_or_reference_edit`, `result_refinement`, `controlled_variants`, `transparent_isolated_asset`, standalone GIF):

- **Refactor / adaptation:** preserve the working portable core; change only what the new target, format, ratio, or defect requires; rebuild only when structurally broken or explicitly requested.
- **Edits & batches:** define what changes, what stays unchanged (most fragile anchor first), edit scope, and exact reference roles; for independent base images, keep `1 input -> 1 output` without combining sources or inventing sequence links.
- **GIF:** handle only on explicit animation request via `references/web-engines-and-repair.md`.
- **Refinement:** preserve what already works and fix the dominant defect before considering a rebuild.
- **Variants / sets:** separate shared invariants from unlocked differences; never disguise missing item goals as visual variation.

## Conditional References

Load only the references needed for the current task:
- [`references/craft-and-composition.md`](references/craft-and-composition.md) — for any substantive new build, art-direction selection, medium-native craft, positive prompt structure, subject/color binding, refactor/adaptation, or aspect ratio/framing.
- [`references/realism-camera-materials.md`](references/realism-camera-materials.md) — when photography, optical light, camera/lens logic, reflections, materials, products, or human credibility shape the frame.
- [`references/text-and-series.md`](references/text-and-series.md) — whenever text appears inside the image (including a cover line), for diagrams/panels/UI mockups, independent batches, controlled variants, or prompt sets/sequences.
- [`references/editing-and-references.md`](references/editing-and-references.md) — for base-image edits, reference contracts, identity preservation, annotated regions, example-based transformations, text replacement/localization, or surgical refinement.
- [`references/transparent-background.md`](references/transparent-background.md) — for true transparent backgrounds, isolated assets, cutouts, or transparent compositions intended for later placement.
- [`references/web-engines-and-repair.md`](references/web-engines-and-repair.md) — for current web-engine specifics (`ChatGPT Images`, `Gemini / Nano Banana`), standalone GIF prompts, or diagnosing/repairing weak results.

## Workflow

1. **Ground in Source & Mode:** Identify whether this is **New Creation** or **Modification** and separate locked invariants (exact copy, identity, geometry, reference roles, factual limits, ratio, background mode) from flexible creative choices. Do not output the normalized working layer unless asked.
2. **Clarify only if blocking:** If missing information materially changes the image, edit target, preservation scope, reference assignment, text status, or item goals, stop in `Mode A - Clarify`. For minor ambiguity, take a conservative assumption and proceed.
3. **Design Decision & Craft:** Load only the matching `references/`.
   - *New Creation:* apply the Primary Operation (Principles 1–3) to derive the visual's distinct job, whether a short cover line sharpens the encounter, the visual world, and honest surface truth.
   - *Modification:* apply Principle 4—lock preservation order and edit scope before changing only the target dimension.
4. **Assemble Prompt:** Write clear, positive, observable English (preserving exact quoted copy in its original language). Describe what *is* in the frame; avoid tacked-on negative lists that draw attention to unwanted elements, reserving targeted exclusions for observed recurring failures. Choose the simplest sufficient structure and make every prompt self-contained without referencing hidden context or neighboring outputs.
5. **Outcome Check (proportional to mode):**
   - *New Creation:* verify distinct visual work (`1+1=3` when paired with copy), the **captionless half-second test** (with any surrounding text hidden, a cold viewer immediately grasps the subject and tension/contrast rather than facing an unreadable prop rebus), topic specificity (swapping the topic breaks the concept), honest surface truth for the chosen form without unmotivated stock gloss, and avoidance of plain takeaway text-cards when the task calls for an independent visual.
   - *All Modes:* verify verbatim copy, factual limits, preservation locks, and clean positive craft without internal paths, hidden mechanics, unused alternatives, or keyword soup. (Prompt checks improve quality before generation, though they cannot guarantee unseen rendered pixels.)
   - If checks reveal generic execution or an unresolved failure mode, apply `references/web-engines-and-repair.md` before returning.

## Output

Use exactly one mode unless the user explicitly requests JSON, YAML, a field named `image_prompt`, or a prompt-only output (honor explicit format overrides strictly instead of the Mode B wrapper).

### Mode A - Clarify
Use when the task is not build-ready. Return:
1. one short explanation of the practical gap in the user's language;
2. the smallest sufficient set of short, genuinely required questions;
3. optionally, one short practical recommendation on references or workflow.

Stop after clarifying—never include a speculative prompt.

### Mode B - Full Build
Use when the task is build-ready. Return in order:
1. `Анализ и стратегия` — concise practical summary in the user's language (request type, chosen direction/architecture, critical controls, preservation priorities, or multi-pass need; practical conclusion only, not hidden reasoning).
2. `Готовый промпт` — the final English `image_prompt` inside one fenced `prompt` block (preserving exact quoted in-image text in its source language).
3. Optionally, `Практический совет` — one concrete tip in the user's language only when it genuinely helps apply the prompt, attach references, or manage a material risk (omit routine closing tips).

```prompt
<final English image prompt>
```

For variants, prompt sets, or independent batches, give each item a short unambiguous label or source binding followed by its own complete fenced `prompt` block (self-contained; never `"same as above"`). Output one reusable batch instruction only when explicitly requested for an identical operation (`1 input -> 1 separate output`, no merging).

## Stop Rules

Stop in `Mode A - Clarify` when:
- exact visible copy is required but missing, or locked copy causes an unresolvable physical overflow conflict;
- edit scope is ambiguous and affects what must stay preserved;
- reference assignments compete for the same trait, upload order is unclear, or region markers are unlabeled/overlapping;
- recognizable identity is required without a usable reference;
- an example-based pair changes inseparable dimensions or targets incompatible base geometry;
- constraints are mutually incompatible in one image, or a required web-interface capability is unsupported/unverifiable;
- a prompt set or sequence lacks the item-level goals needed to distinguish its frames;
- the visual goal or dominant meaning carrier remains materially under-specified;
- the request belongs to a separate project-specific visual workflow.

Explain the missing input plainly in the user's language without exposing internal route labels or assuming another skill exists.

## Final Principle

```text
See the real split-second encounter with the image.
Give the visual the job the words do not do.
Make it specific to this brief, honest in its surface, and positive in its craft.
Preserve what is locked; change only what serves the job.
```
