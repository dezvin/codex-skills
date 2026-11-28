# Craft, Composition, And Ratios

Read this reference for substantive new visuals, art-direction selection, medium-native craft, refactor/adaptation, or when aspect ratio and framing shape the design.

## 1. Art Direction From The Full Repertoire

Select one artistic world that makes the core visual goal immediate and compelling. Deliverable names (`post`, `slide`, `cover`, `banner`) never dictate a style—let the meaning choose the medium:

- Documentary, editorial, staged, or studio photography
- Cinematic still or architectural/spatial framing
- Product / tactile still-life / object-led composition
- Drawing, ink, printmaking, painting, or tactile illustration
- Collage, assemblage, cut-paper, or mixed-media work
- Poster, typographic sculpture, or editorial layout
- Technical, schematic, or explanatory diagramming
- 3D render, digital object, screen-native, or UI artifact
- Intentional hybrid (one dominant base + one clear secondary layer)

Compare sufficiently distant visual hypotheses silently (differing in how the image is made or understood, not color swaps) and assess each candidate's primary execution risk. Pick the leader by: (1) semantic precision and immediate visual stopping power; (2) exact text and constraint fit; (3) user brand/style compatibility; (4) distance from obvious stock metaphors. Never expose unused candidates. If all initial candidates feel generic, expand once into more distant production logics before deciding. Previously used directions remain valid whenever one independently achieves the strongest fit for the current task. **Distinctiveness never beats task fit:** simplicity and familiarity are valid whenever they serve the task best, and a clean typographic composition without illustration is valid for text-carried deliverables (cards, quote posters, slides, announcements, or explicit typographic requests). Never globally ban gloss, plastic, or natural grain; evaluate surrealism or stylization by internal logic.

### Visual-Idea Mechanisms
When an initial idea feels flat or stock-like, sharpen it with one mechanism—never force conceptual metaphors or scale inversion onto factual diagrams, portraits, product fidelity shots, or clean typographic statements:
- **Visual metaphor:** a concrete object or physical action embodies the relationship.
- **Scale inversion:** unexpected proportions expose priority or imbalance.
- **Substitution:** replacing one expected element makes the tension visible.
- **Negative-space double reading:** a second meaning emerges cleanly in the counterform or negative space between elements.
- **Contextual juxtaposition or humor:** unexpected, precise pairing of familiar objects or visual codes creates immediate insight.
- **Object-led layout:** the subject's geometry, shadow, or cut builds the composition.
- **Typography as actor:** letterforms interact physically with the scene or carry structural tension.
- **Meaningful action / contrast:** show the actual failure, turning point, or before/after state.

### Source Translation & External Discovery
- Named artists, directors, studios, movements, or eras (when permitted by the user's request) are compressed references: translate them into visible production controls (process, form/mark-making, space, light/color, surface/finish) instead of stacking names as decorative keywords. Use one dominant source plus at most one explicit secondary layer.
- Use bounded external discovery when available only for an unfamiliar or culturally specific medium or an explicit user reference; extract production logic, never copy external prompts. When discovery is unavailable, use only production behavior you can describe responsibly—never invent specialist terminology.

## 2. Medium-Native Controls

Translate the selected world into concrete, observable prompt language (avoid empty hype like "8K cinematic masterpiece"):

1. **Carrier / substrate:** camera frame, uncoated poster stock, matte archival paper, brushed aluminum, studio cyclorama, screen UI.
2. **Image-making process:** studio flash exposure, risograph print, tactile cut-paper collage, architectural 3D render, woodcut, oil impasto.
3. **Form & space:** silhouette clarity, focal hierarchy, reading path, depth vs flatness, deliberate density vs breathing room.
4. **Light & color binding:** bind every color and verified HEX value to a named target (`"deep slate blue #0F172A reserved for the vertical accent bar only"`), specify gradient direction and zones when gradients are used, and never invent unverified brand HEX codes. Separate base object color from lighting temperature so mood lighting never distorts exact brand/product colors.
5. **Finish & process-native imperfection:** crisp edges, matte paper grain, slight print registration shift, trace of the maker's hand, or optical lens falloff belonging natively to the chosen process. **Production coherence:** surface texture, grain, or color grading never repairs a weak composition—imperfections belong to the process, not as prestige polish.

**Generic-Finish Repair:** If a prompt names a distinctive medium but describes it with interchangeable adjectives, replace them with how that medium actually behaves (edges, surface interaction, light, finish).

## 3. Core Prompt Engineering Controls

- **Build Triad (internal check):** separate `locked_constraints` (verbatim text, identity, facts, geometry), `flexible_variables` (secondary props, minor atmosphere), and `success_criterion` (what makes the result work).
- **Prompt Architecture & Build Order:** conciseness never imposes a hidden word or token limit—prompt length is governed strictly by the controls the scene needs. Choose architecture to fit the task: compact natural language for simple scenes; structured brief for multi-zone layouts; JSON only when explicitly structured/requested; `reasoning-oriented` action verbs (`classify`, `separate`, `arrange`, `align`, `transform`, `reorganize`, `compare`) for complex multi-step compositions; keep simple jobs direct without artificial escalation. Default linear order: deliverable/use & aspect ratio -> visual idea / core subject & action -> chosen art direction & medium -> composition & attention path -> lighting & color binding -> verbatim in-image text (if any) -> references/preservation -> concise positive constraints. Front-load subject, action, and strongest control. For graphic typography overlays, use an explicit two-part structure: **1. Visual composition** (scene, medium, spatial hierarchy, readable text pockets) and **2. Typography overlay / rules** (exact quoted copy, placement, scale contrast, legibility controls).
- **Subject Binding, Exact Counts & Spatial Anchors:** bind attributes, colors, counts (`"exactly three ceramic cups"` rather than vague plurals), and spatial positions directly to named objects or zones (`"the left column"`, `"in the upper third"` rather than vague `"nearby"` or `"somewhere"`). Avoid ambiguous pronouns (`he`, `she`, `it`, `they`) whenever multiple subjects or objects share the frame.
- **Factual Grounding:** for real interfaces, products, or events, stick to verified visual structure and proportions; never invent fake UI buttons, data, badges, or credentials.
- **Refactor & Adaptation:** before refactoring an existing prompt, diagnose whether it is salvageable as-is, overly vague, mis-framed for another format, or needs an architecture shift (e.g., freeform -> structured brief); keep its working core and change only what the new format, ratio, or defect requires.

## 4. Aspect Ratio & Framing

Choose aspect ratio by platform and visual hierarchy; include it early in the prompt when it shapes composition:

- `4:5` — primary vertical social feed visuals and carousel cards (strong mobile presence; balances visual mass with vertical reading).
- `9:16` — mobile-first vertical stories and full-screen frames (vertical flow, clean top/bottom safe zones).
- `1:1` — balanced centered cards, avatars, or product shots.
- `3:4` / `2:3` — editorial portraits, print-like covers, posters.
- `16:9` / `4:3` — presentation slides, wide banners, horizontal comparisons.
- `21:9` / extreme ratios (`1:4`, `4:1`, `1:8`, `8:1`) — only when genuinely needed; verify current web-interface support before assuming or promising an extreme ratio.

Match ratio to text density (avoid cramming multi-block copy into narrow or extreme frames) and guard against crop pressure: keep faces, products, and critical text well inside safe margins, matching background complexity behind focal subjects to the chosen ratio. When framing or crop issues occur, adjust composition, margins, and reading path *inside* the user-requested aspect ratio first—never silently alter a requested ratio.
