# Text In Image, Layouts, And Multi-Image Sets

Read this reference whenever text appears inside an image, for diagrams/panels/UI mockups, or when designing independent batches, controlled variants, or standalone prompt sets and sequences.

## 1. Three Roles Of Supplied Text

Determine authorization before placing or adapting words (treat prior AI-generated text as neither locked nor free by default—let the current request define its status; when lock status has minor ambiguity, act conservatively by protecting explicit names, quotes, and numbers, and clarify only if the distinction materially changes the visual):

1. **Locked visible copy (verbatim):** approved headlines, card/slide text, names, slogans, quotes, or exact labels intended for verbatim display. Preserve every word, number, case, language, and punctuation mark. Never abbreviate, paraphrase, or move locked copy outside the image.
   - **Physical overflow protocol:** solve dense locked copy first through reading path, clear hierarchy, intentional line breaks, relative scale, margins, contrast pockets, and local whitespace. If the target aspect ratio physically cannot hold the locked copy legibly without unreadable microtype, name the exact layout conflict and request the minimum agreed compromise instead of silently shrinking text into noise.
2. **Adaptable source:** long prose or drafts supplied as raw context without verbatim lock (e.g., distilling an optional cover title from a brief). Distill to a punchy, accurate line preserving causality, critical conditions, numbers, and qualifiers without inventing claims.
3. **Information-dense deliverable:** infographics, charts, or dense reference cards where completeness is the job. Solve hierarchy, grouping, wrapping, contrast, and scale first—never strip required data to make a minimal title card.

## 2. Integrating Text & Imagery

Integrate typography and imagery into one cohesive layout where every element earns its space:

- **Typographic Hierarchy & Viewing Scale:** create clear scale contrast between roles (dominant display headline vs clean body copy vs compact label/callout), sizing typography for its actual viewing scale (mobile feed thumbnail vs full-screen preview). Give each text block exact quoted wording in double quotes, language (e.g., Russian Cyrillic), role, explicit zone, and relative scale—never promise pixel-exact font sizes or strict browser safe-zone pixels.
- **Graphic Typography vs Diegetic Text:** treat headlines, cards, slides, and UI callouts as intentional **graphic typography** (high-contrast overlays, clean color blocks, light/shadow pockets inside photography, split compositions, or architectural grids). Use **diegetic lettering** (text physically printed on a book, wall sign, or device screen) only when physically motivated—never demote a main headline into tiny handwriting on a prop.
- **Legibility Controls:** specify crisp letterforms, exact script (e.g., Russian Cyrillic without Latin substitutions), strong foreground-background contrast (dark shadow pocket, bold color-blocked slab, or clean quiet zone inside a richer scene), generous internal margins, and clean separation from busy textures or faces. Use a `letter-by-letter` spelling hint only as a rare fallback for persistently garbled short brand words.

### Infographics, Diagrams, Multi-Panel Layouts & UI Mockups
- **Infographics & diagrams:** define section reading order, exact counts and grouping from supplied content, bind every label to its component/object, and state exact endpoints, direction, and meaning for consequential arrows or connectors. For educational/scientific visuals, match reader level and describe concrete structure without distracting mood effects.
- **Multi-panel compositions** (before/after, comic strips, input -> process -> output): number every panel explicitly, describe each panel's content separately, state reading direction, panel separation/margins, and label bindings.
- **UI mockups:** distinguish verified real screen/dashboard captures from conceptual mockups, grounding interactive elements in real utility rather than generic futuristic HUD ornament.

## 3. Independent Batches, Variants, And Coordinated Sets

Distinguish three multi-image tasks:
- **Independent batch:** separate base images edited or processed individually (`1 input -> 1 separate output`; never merge sources or invent sequence links). Default to `N` separate prompts (one per input); output one reusable template only when explicitly requested. Keep source-file numbering clearly separate from any shared helper style/material references, and preserve each source image's own composition rather than forcing one uniform template onto every input.
- **Controlled variants:** one semantic focus with declared variations only; lock the shared subject, purpose, exact text, constraints, and success criterion, vary only the explicitly named dimension(s), and prevent variants from drifting into a sequential story or carousel.
- **Coordinated series / prompt set** (user-supplied slide/card/storyboard goals): frames share a recognizable visual world and typographic discipline while each frame earns attention through distinct visual work. Apply `1+1=3` and non-stock specificity inside each frame: let composition, scale, scene framing, or graphic contrast create tension around locked copy rather than pasting generic stock photos or literal icons that merely repeat the words. If item-level goals or distinctions are missing, stop and ask instead of inventing sequence logic or writing captions.

### Rules That Prevent Cloning & Fragmentation
1. **Plan the whole rhythm first:** inspect all supplied items in order `1..N` before writing prompt 1, giving each item its own visual archetype/role (`hero`, `explainer`, `process`, `detail`, `contrast`, `result`, `absence`, etc. as driven by the task).
2. **Hold series invariants steady (`anti-fragmentation`):** keep shared reading discipline, typographic tone, visual hierarchy, visual coherence, and attention logic consistent across frames so the set never fractures into unrelated graphics.
3. **Use adjacent context to vary unlocked axes:** check each frame against its immediate neighbors so adjacent frames do not repeat the same workspace, hero object, layout skeleton, camera distance/angle, text placement, or lighting unless template repetition is explicitly requested. Vary only unlocked dimensions (palette/polarity when unlocked, scene class, composition, text-image relationship, focal scale, visual pauses).
4. **Self-contained prompts:** repeat shared style anchors and invariants inside every prompt (`1..N`) so each prompt runs independently without referencing neighboring frames.
5. **Intentional flow cues:** if adding a continuation or swipe cue on non-final cards, integrate it cleanly with the frame's visual movement.
