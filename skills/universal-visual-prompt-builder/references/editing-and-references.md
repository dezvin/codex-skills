# Editing, References, And Identity Preservation

Read this reference when editing an existing image, working with reference images, preserving identity or geometry, localizing text, or refining a close generated result.

## 1. Editing Scope & Preservation Order

Treat editing as controlled modification, not blind regeneration. Before writing, define:
1. **What changes** (exact target region, object, or layer);
2. **What stays unchanged** (list the most fragile preservation anchor first by task—e.g., portrait: face identity > background; product: geometry > mood; poster localization: layout/hierarchy > texture—before lighting, framing, and scene atmosphere);
3. **Edit scope:**
   - `local` — one named region, object, or attribute (`"Replace ONLY..."`);
   - `bounded` — several connected changes or one coherent layer;
   - `broad` — authorized redesign of scene, style, or layout.
   If edit scope is ambiguous and affects what must stay preserved, ask before guessing.

Do not impose artificial two-line or one-change-per-turn limits when related edits work cleanly together; split into passes only when competing constraints (e.g., fragile identity + dense text) risk drift.

## 2. Reference Contracts & Multi-Reference Workflows

When supplying or referencing multiple images, assign a 4-part role contract per reference: **Target** (exact subject, object, or zone), **Control dimension** (geometry, likeness, palette, material, layout), **Priority** (`base` / `primary` / `support` / `optional`), and explicit **Non-transfer boundaries** so traits never bleed (especially across multi-subject scenes). Ask (and propose visible numbering) before proceeding whenever two references compete for the same trait, upload order is unclear, or region markers are unlabeled or overlapping:

```text
Reference Image 1 (Target: scene; Priority: base): Composition, room geometry, and lighting (do not transfer armchair color).
Reference Image 2 (Target: foreground armchair only; Priority: primary): Material and color reference (do not transfer room or lighting).
```

- **Example-based transformation:** `"Analyze the transformation from Image 1 to Image 2, then apply that exact transformation logic to Image 3 while preserving Image 3's identity, geometry, and unrelated details."` Do not imitate surface style alone or apply blindly onto incompatible base geometry; clarify first if the before/after pair changes multiple inseparable dimensions.
- **Annotated regions:** when multiple regions are marked, assign visible numbering and one clear instruction per numbered region; bind each change to its visible marker (`"region 1 inside the blue rectangle"`), require preserving everything outside, and instruct to remove temporary markers in the final image.
- **Text replacement & localization:** `"Replace existing text with \"[new text]\" while preserving original typography tone, placement, alignment, spacing, hierarchy, and layout."` If the replacement or localized copy is noticeably longer than the original, explicitly state whether font resizing, line breaks, or hierarchy adjustments are allowed.

## 3. Identity References

Use a likeness reference only when recognizable identity is part of the visual goal—never make a referenced person the default subject when the brief does not call for them.

- **Separate identity from scene:** clean face or body sheets control identity only, never style, grid layout, crop structure, background, studio lighting, or outfit (define pose, expression, clothing, framing, and lighting from the target scene unless keeping the outfit is explicitly requested).
- **Face + body separation:** when both close-up face and full-body sheets are supplied (or when upload order may be ambiguous), label them descriptively (`"the close-up face reference sheet"`, `"the full-body reference sheet"`):
  `"Use the face sheet for facial structure, eyes, hair, and visible age, and the body sheet for stature and proportions only—do not transfer sheet grid, crop, background, lighting, or reference outfit."`
- **Moderate vs strict preservation:** default to *moderate preservation*—protect facial structure, proportions, **visible age** (prevent beautification/age drift), natural posture/bearing, and stable identity-adjacent accessories (e.g., signature glasses or distinctive jewelry) when they support recognizability, while leaving pose, expression, clothing, and genre free. Use *strict* lock wording (`"Treat the face as untouchable"`) only when exact likeness overrides everything.
- **No generic substitution:** if a specific person's identity is required and no usable reference is supplied, stop and ask rather than substituting a generic person.

## 4. Surgical Refinement

When a generated result is close and only specific defects remain:
- Keep the working concept and structure locked.
- Target the single most damaging defect first (e.g., text legibility > face likeness > product edge > background clutter).
- Instruct to refine only that defect while explicitly naming the working composition, identity, lighting, and areas to preserve.
