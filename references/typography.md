# Label fidelity and typography rules

## Exact strings and language modes

Copy every replacement from the case without normalization or editorial improvement. The case's Unicode characters and mathematical notation are authoritative. In particular, do not substitute a hyphen for a minus sign, `x` for `×`, a period for a middle dot, plain digits for required superscripts or subscripts, or Latin look-alikes for Greek letters.

Apply the language mode to targets exactly:

- **Chinese:** insert the supplied Chinese text. Retain variables, digits, units, and non-target labels as specified; do not translate the rest of the figure.
- **English:** insert the supplied English text. A Chinese instruction prompt is not permission to translate an English figure.
- **Bilingual:** insert both approved versions of each specified target, with the case-specified order and punctuation. If no order is specified, follow an existing bilingual convention in the figure; otherwise use Chinese on the first line and English on the second. Do not add a third rendition or translate non-target labels.

Do not repeat the source label beneath an inserted bilingual label unless the source string is one of the required versions. Avoid accidental duplication caused by incomplete removal of the old label.

## Font and visual hierarchy

Honor named fonts, font files, sizes, weights, and styles from the case. Otherwise inherit the nearest equivalent non-target label in the same panel. Keep regular text regular, preserve meaningful bold or italics, and retain the original orientation unless the case requests a change.

Use actual font metrics when available. Estimate width from the complete rendered string rather than character count: Chinese glyphs, Latin letters, digits, spaces, superscripts, and subscripts have different advances. Include padding around the text and between lines in the target box.

For bilingual stacks, use a consistent language order and alignment. Keep both lines legible and subordinate to the panel title. Start with the same nominal size as comparable labels; a small secondary-line reduction is acceptable only when needed and not prohibited. Do not make English dramatically smaller than Chinese or vice versa.

## Line breaking

Break at semantic boundaries, in this order:

1. between the Chinese and English versions;
2. at an existing punctuation or phrase boundary supplied by the case;
3. between a complete term and its qualifier;
4. between a value and its unit only when they remain visually associated.

Never break inside a number, chemical formula, variable, scientific exponent, unit, or approved compound term unless the case explicitly supplies a break. Do not insert hyphens or spaces into an exact term merely to fit. Preserve required punctuation at line ends and avoid isolated single-character lines when a better balanced break exists.

Use consistent line spacing and sufficient label-box padding. As initial visual guidance, use approximately 1.15–1.35 times the font size for line spacing and at least 0.15 times the font size as clear space around the box; adjust to the source figure and verify visually rather than treating these values as contract requirements.

## Collision resolution

Test the complete planned box against nearby labels, axes, ticks, arrows, curves, markers, panel boundaries, and legends. Resolve collisions in this order:

1. choose a balanced multiline layout;
2. move the complete label into nearby empty space without weakening its object association;
3. reduce size modestly and consistently with the figure's hierarchy;
4. use a local background repair matching the original background only where the old label occupied space.

Do not cover a data mark or indicator, change an arrow endpoint, introduce a new leader without necessity, crop a panel, or alter the canvas to make room. If no collision-free placement is possible under the fixed constraints, retain the complete text and report the residual layout limitation instead of silently truncating it.

## Preservation check

Compare source and output at the same scale. Inspect each edited region and a whole-figure view. Pay particular attention to partially removed old glyphs, regenerated tick labels, shifted legends, color drift, altered arrow targets, and small markers near the edit mask. Non-target preservation is a required outcome, not an aesthetic preference.
