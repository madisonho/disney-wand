# Painted swatches

Replaces the glossy color balls on the booth's color rail with Mickey-shaped watercolor blots that pool darker at their edges.

- `daubs/wc-mickey-*.png`: the swatches, one watercolor blot in the Disney ears shape per wand color.
- `daubs/wc-shutter-*.png`: the round watercolor blot the shutter wears. Both are painted by `../tools/paint_watercolor.py swatches`.
- `daubs/mickey-*.png`, `daubs/shutter-*.png` and `daubs/<color>.png` are the older oil-paint dabs from `tools/paint_daubs.py`, no longer used.
- `palette.css`: styles for painted swatches. Every rule is scoped to `.swatch.painted`, so it wins over the booth's own `.swatch` styles whatever order they load in.
- `palette.js`: finds every `.swatch` button (by its `data-name`), adds the paint plus an SVG overlay with a sketched ring. It also paints the `.shutter` as a round blot of whichever color is picked (`daubs/wc-shutter-<name>.png`) with a little inked camera on it. It watches the page, so it works even if the swatches are built after it loads.
- `preview.html`: a standalone page with the rail and a toggle to compare with the old swatches.
- `tools/paint_daubs.py`: regenerates the PNGs (`python3 tools/paint_daubs.py daubs`). Colors and seeds live in `DAUBS`.

## Hooking it into index.html

Add two lines and change nothing else:

```html
<!-- in <head>, after the existing <style> block -->
<link rel="stylesheet" href="palette/palette.css">

<!-- right before </body> -->
<script src="palette/palette.js"></script>
```

The hover ring still runs on the booth's existing `--fill` value and `aria-pressed`, so `updateHoverPick()`, `setColor()` and `buildSwatches()` don't change. To undo, remove the two lines.

A new color in `COLORS` needs a matching `daubs/<name>.png`, so add it to `DAUBS` in the script and rerun it.
