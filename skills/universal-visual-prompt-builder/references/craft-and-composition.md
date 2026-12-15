# Craft, Composition, And Ratios

Read this reference for substantive new visuals, refactors, adaptations, or whenever composition and aspect ratio shape the prompt.

## 1. Deriving Form From The Encounter

Never pick a style from a menu, format stereotype, or past habit. Derive the entire visual language from the specific viewer encounter and brief:

- **Unbounded Medium Space:** Every artistic and visual language—photographic, drawn, painted, printed, sculptural, tactile, spatial, typographic, diagrammatic, digital, or a coherent hybrid (one dominant medium plus at most one bounded secondary layer)—is equally available whenever it makes the visual's job land hardest. Never default to photography or repeat a prior medium out of inertia.
- **Concrete Reality Over Category Symbols:** Ground the image in something particular enough that swapping the topic breaks it. Avoid substituting abstract states ("speed", "growth", "chaos vs order") with interchangeable category props.
- **Cover Line vs Pure Visual (When Accompanying Prose):** Include a short, sharp cover line whenever a few exact words make the half-second hook unmistakable alongside the visual (load `text-and-series.md` to govern placement, contrast, and exact script rendering); omit text when the frame already delivers its full hook silently. Never replace an editorial visual with a plain summary text-card unless explicitly requested.
- **Clean Simplicity When Earned:** Never force conceptual gimmicks onto factual diagrams, product fidelity shots, clean portraits, or typographic statements where direct clarity is the job.
- **Source Translation:** When a specific movement, era, or visual tradition serves the brief, translate it into observable craft traits—process, mark-making, space, light, surface, finish—rather than stacking artist or style buzzwords. Only use bounded external discovery when an explicit user reference involves an unfamiliar medium; extract craft logic and never copy external prompts.

## 2. Medium-Native Controls

Replace vague prestige adjectives ("cinematic masterpiece", "high quality", "ultra realistic") with observable traits native to the chosen medium:

1. **Carrier & Process:** state how the image exists physically or digitally and how marks, edges, or exposures behave natively in that medium.
2. **Form & Reading Path:** define silhouette clarity, focal hierarchy, spatial depth vs flatness, and intentional density or breathing room so the eye lands immediately on the hook.
3. **Light & Color Binding:** bind every color and verified HEX value directly to a named target (`"deep slate blue #0F172A reserved for the vertical accent bar only"`), specify gradient direction when used, and never invent unverified brand HEX codes. Separate base object color from lighting temperature so ambient light never distorts verified brand or product colors.
4. **Surface Truth vs Functional Precision:**
   - Let living scenes, people, everyday objects, and tactile media carry organic, medium-native asymmetry, variation, and real trace of use—derived from the specific subject, never from a recycled prop checklist.
   - Use crisp studio, commercial, or spotless graphic finish only when the task's own function requires precision (product fidelity, brand poster, legible UI/diagram, or an explicit user request).
   - **Coherence rule:** texture, grain, or grading never rescues a weak concept; surface traits belong natively to the subject and medium.

## 3. Prompt Construction & Binding

- **Length & Structure:** Let the scene's actual control needs govern length—compact natural prose for single-focus scenes, clearly zoned structure for multi-zone layouts, JSON only when explicitly requested. Default order: deliverable & aspect ratio -> primary subject and concrete action/hook -> chosen medium -> spatial composition & attention path -> lighting & color binding -> verbatim in-image text (if any) -> reference preservation -> concise constraints.
- **Positive, Observable Language:** Describe what *is* visible and how it behaves. Avoid appending long negative lists that risk pulling unwanted concepts into the generation; reserve targeted exclusions for observed recurring failures.
- **Graphic Typography Overlay Split:** When placing graphic copy over imagery, separate **1. Visual composition** (scene, medium, spatial hierarchy, readable quiet pockets) from **2. Typography overlay** (exact quoted copy, zone, scale contrast, legibility controls).
- **Exact Subject Binding:** Bind attributes, exact counts, and spatial zones directly to named subjects. Avoid ambiguous pronouns (`he`, `she`, `it`, `they`) when multiple subjects share the frame.
- **Factual Grounding:** Preserve verified proportions and structure for real interfaces, objects, or events; never invent fake UI controls, authority stamps, badges, or metrics.
- **Refactor & Adaptation:** Before rewriting an existing prompt, identify whether it needs a targeted constraint fix, reframing for a new ratio/format, or a concept rebuild; keep what works and change only what fails the new task.

## 4. Aspect Ratio & Framing

Include aspect ratio early whenever it governs layout:
- `4:5` — vertical social feed visuals and carousel cards (strong mobile presence; balances visual mass with vertical scroll).
- `9:16` — mobile-first vertical stories and full-screen frames (vertical flow, clean top/bottom safe zones).
- `1:1` — balanced centered cards, avatars, or product shots.
- `3:4` / `2:3` — editorial portraits, print-like covers, posters.
- `16:9` / `4:3` — presentation slides, wide banners, horizontal comparisons.
- `21:9` / extreme ratios (`1:4`, `4:1`, `1:8`, `8:1`) — only when genuinely required by the deliverable; verify current web-interface support before promising an extreme ratio.

Match ratio to copy density and keep faces, key objects, and critical text well inside safe margins. When framing or crop issues appear inside a user-requested ratio, solve composition and hierarchy within that ratio rather than silently changing it.
