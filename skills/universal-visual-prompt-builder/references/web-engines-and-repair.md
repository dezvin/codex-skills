# Web Engines, GIFs, And Repair

Read this reference when targeting specific web-interface capabilities (`ChatGPT Images`, `Gemini / Nano Banana`), building standalone GIF prompts, or diagnosing and repairing weak generations.

## 1. Web-First Boundary

Prompts serve **user-facing web interfaces**, never developer APIs:
- Never inject API parameters (`quality`, `complexity`, `input_fidelity`, `alpha`, `output_format`, `n`, resolution knobs, or endpoint model IDs), API aspect-ratio constraints, or internal model codenames into prompts or advice.
- Do not assume a user's plan, rollout access, or saved references. Do not promise that naming an internal model selects it, promise editable SVG output from a raster generator, or guarantee pixel-perfect typography solely from prompt wording.
- When a critical web-interface capability is uncertain, verify against current official documentation before asserting it (lookup never authorizes tool execution or uploading private references).

## 2. Current Web Engines (Verified: November 2026)

*Engine capabilities are revisable over time and must not govern the entire skill by default; update only this section when target web-UI features change.*

- **ChatGPT Images (`2.6` generation):**
  - Supports generation, multi-turn local editing, natural-language exact text, region annotations, and transparent backgrounds with strong detail preservation across edits.
  - Region selection / drawn annotations provide conceptual guidance rather than a pixel-exact mask—edits can spill outside, so always name preserved external anchors explicitly and ask to remove temporary marks.
  - **Saved references:** use a saved photo or named style reference **only** when the user explicitly supplies an actual saved reference identifier; otherwise rely on attached images with explicit roles—never invent saved identities or assume cross-chat access.
  - GIF generation / still-image animation is rolling out (do not assume access on every account): describe motion clearly in plain language, noting that an uploaded animated GIF cannot currently be edited directly as an animation—offer animating from a still frame or writing a fresh animation prompt instead.
  - Official sources checked (6 November 2026): `https://help.openai.com/en/articles/11084440-images-in-chatgpt`, `https://help.openai.com/en/articles/6825453-chatgpt-release-notes`, `https://deploymentsafety.openai.com/chatgpt-images-2-6/safety-evaluations`.
- **Gemini (`Nano Banana 2.1` generation) & other web generators:**
  - Supports multi-image workflows, structured text/layout prompts, and conversational refinements through portable natural language.
  - Label each reference's exact target, role (`Identity`, `Base Scene`, `Product`, `Material`), priority, and non-transfer limits so traits never blend; avoid platform-specific OpenAI tags in portable prompts.

## 3. Standalone GIF Prompts & Repair

Use only when the user explicitly asks for an animation (never animate a static brief by habit). Specify:
- starting appearance (and still-reference role if supplied);
- exact moving parts, trajectory, amplitude, and observable state change (intentional camera motion or coordinated actions are valid when requested);
- stationary elements, camera behavior, lighting, counts, and exact text kept fixed (if diegetic text sits on a moving object, keep it cleanly anchored to that moving surface);
- pace in natural words (`slow`, `steady`, `quick`—never API frame counts or durations);
- seamless loop return path when looping is requested (non-looping motion is valid when explicitly requested).

**Loop Animation Pattern:** `"Animate the supplied still frame with [one clear primary motion], keeping camera, background, lighting, and static elements locked, returning smoothly to the opening pose for a seamless loop."`

**GIF Repair:**
- *Looks static:* state moving part + clear contrast between start and peak states.
- *Sudden jumps / object teleportation:* specify continuous start -> mid -> return states so objects transition smoothly.
- *Competing simultaneous motions:* commit to one primary moving action and keep secondary motion minimal or still.
- *Frame wobbles:* lock camera, background, and static geometry explicitly unless motion is intended.
- *Identity or object drift:* lock subject geometry, proportions, clothing, counts, and facial likeness explicitly across motion frames.
- *Loop seam / jump:* describe continuous return trajectory matching the opening frame.
- *Text flickers:* anchor graphic text motionless in its zone; keep diegetic text bonded to its moving object.

## 4. Weak-Result Diagnosis & Repair Ladder

When a generated image disappoints, compare it against **both** the brief and the original prompt (when provided) to distinguish a **prompt flaw** from **model drift**; if no original prompt is supplied, diagnose only observable defects without inventing causes and proceed with useful local repair. A subjectively disliked yet technically valid style is not a structural defect. Decide whether the failure is **local**, **structural**, or **Concept Weakness**—never escalate repairs mechanically by piling extra words or switching to JSON:

1. **Step 1 — Tighten one weak constraint** (e.g., strengthen text contrast, simplify background behind headline, bind color to target).
2. **Step 2 — Add surgical preservation:** name **What Already Works** explicitly (exact working composition, identity, lighting, colors) rather than using vague `"keep everything else unchanged"` while fixing only the defect.
3. **Step 3 — Split into passes** if competing constraints (dense text + likeness + strict product) overloaded a single prompt, following the multi-pass rescue order: `structure -> preservation -> readability -> natural finish`.
4. **Step 4 — Rebuild concept/architecture** for structural failure or Concept Weakness: choose a stronger visual mechanism and composition from `craft-and-composition.md`.

**Targeted Failure Fixes:**
- *Concept weakness (clean, readable, yet generic, thesis-repeating, or stock-polished):* replace the central meaning carrier with a specific visual moment or tension that complements the copy (`1+1=3`) rather than repeating its conclusion—never patch a weak concept by adding textures, dramatic lighting, or studio polish (move: `"Keep the working medium and exact copy, and replace only the generic scene/object with [concrete complementary subject or moment]."`).
- *Text unreadable / Cyrillic drift:* enforce dark/light contrast pocket or solid color slab behind letters, exact quoted spelling, and zero Latin character substitutions.
- *Weak color fidelity:* bind verified HEX codes directly to named object parts, separate local object color from lighting temperature/global grade, and state gradient direction explicitly.
- *Weak product / reflection fidelity:* lock silhouette geometry and control specular reflection angles/surface roughness on glass, metal, and packaging.
- *Information visual fails (diagrams/charts):* verify arrow endpoints and direction, exact units/values, section reading order, and zero invented labels or sources; add consistency check `"Ensure object count, grouping, sequence, and reading path are internally consistent before rendering."`
- *Series monotony / fragmented series:* for monotony, vary unlocked axes (`craft`, framing, focal scale, composition); for fragmentation, re-unify reading discipline, typographic tone, hierarchy, and visual coherence across frames.
- *Style collision:* commit to one dominant medium plus at most one explicit bounded secondary layer.
- *Overloaded composition:* remove competing clutter while preserving intentional visual density rather than forcing minimalism.
- *Over-editing:* narrow edit scope back to the target region with explicit preservation locks before regenerating.
- *Identity or geometry drift:* separate identity/product reference from scene/style prompts and lock proportions explicitly.
