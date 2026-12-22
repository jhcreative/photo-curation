# ED2: the centre image is the edit

**Ask (John, 2026-12-17):** *"make the central image in editor respond to curve/brightness/crop edits instead of the
preview being secondary - open to different ways to do this, write a story for the best way after deliberation [Roy]
[Toby] [Jim] and we'll do in another window."*

**Why:** On a 50-photo event hand edit (17 edited) John's eye was on the big image, but only the small
panel on the right changed: the big canvas only draws the crop box and never shows tone. A person judges tone at size.

## Story

As the person editing, I see every change on the big image while I make it, curve, brightness, contrast and crop, so I
judge the photo at size and the side panel stops being the place I have to look.

## Today (`archive/static/crop.js`, 102 lines)

- `draw()` paints the untoned source onto `#cv` at `scale` (fit, capped at 1, **no devicePixelRatio**: soft on a Retina
  screen), dims outside the box and draws the box.
- `preview()` reads the crop back with `getImageData`, maps every pixel through `lut()` in JS and paints `#pv`. It runs
  on every slider and curve move. The server applies the same 256-entry table on save (`cropper.py`), and a test holds
  preview equal to saved.

## The ways we weighed

| | How | For | Against |
|---|---|---|---|
| A | Run today's JS LUT loop over the whole main canvas | Smallest change | Per-pixel JS on a 2–3 MP canvas each pointer move: 20–60 ms, drags stutter |
| B | A, at display size on a downscaled copy, throttled to animation frames | Plain canvas, exact parity | Still a JS loop per frame; one more copy to keep in step with rotate |
| C | WebGL: the photo as a texture, the LUT as a 256×1 texture, a 10-line shader | Fastest | A GL context, a fallback path, more code than the feature (V-4) |
| **D** | **An SVG `feComponentTransfer` filter (R, G, B `type="table"`, the 256 values of `lut()`), set on the main canvas with CSS `filter: url(#tone)`** | The browser applies it on the GPU, no pixel loop at all; one attribute write per change; the canvas stays a plain 2D canvas | Must set `color-interpolation-filters="sRGB"` (the default is linearRGB, which would not match the server); the dimming and box must sit on a second canvas above, or they are toned too |

**Roy:** the save path does not change. The page sends the box, the rotation, tone and `lut`, exactly as now, and the
server is still the one that renders. Whatever the screen does, a test must hold it to the server's pixels.
**Jim:** D. `type="table"` with 256 entries interpolates between entries, so at the 256 integer levels it equals
the table: the same numbers the server uses. Two stacked canvases (photo, overlay) also make crop drags cheaper,
because a drag repaints only the overlay.
**Toby:** D, if the parity test passes in Chromium and WebKit; B is the fallback if a browser's filter disagrees by
more than 1 level. C is not worth its weight here. Budget: an input change is on screen within one frame (16 ms) on a
12 MP photo. Hand-rolled, no dependency.

**Decision: D.**

## What changes

1. **Two layers in `#stage`:** `#cv` (the photo, toned by the filter) and `#ov` (dimming, box, thirds, handles),
   the same size, the overlay on top and taking the pointer events. Both drawn at `devicePixelRatio`.
2. **Tone on the big image:** one hidden `<svg>` with `<filter id="tone" color-interpolation-filters="sRGB">` and
   `feFuncR/G/B type="table"`. Every tone input writes `tableValues` from `lut()` (values / 255) once per
   animation frame. Nothing else repaints.
3. **Crop you can see two ways**, one key and one button, `C`:
   - **Crop** (the default when the page opens): the full frame, outside the box dimmed, box handles live, toned.
   - **Result**: the crop alone, filling the stage, toned, no handles. This is the photo as it will save.
   Releasing a crop drag stays in Crop; pressing `C` or the button switches. Save works in either.
4. **The side panel:** the small preview goes. Its space goes to the curve, which gets taller, and a 256-bin
   luminance histogram of the crop behind the curve (drawn once per crop change, from the untoned source, toned
   through the table: a JS loop over a 256-px-wide copy, cheap).
5. **Rotate** keeps working: the source canvas turns as now; the filter does not care.

Out of scope: zoom and pan, per-channel curves, saturation, anything the server does not already apply.

## Acceptance

- Drag a curve point on a 12 MP iPhone photo: the big image changes with the pointer, in Chromium and Safari, with no
  long frames over 16 ms in a performance trace of a 3-second drag.
- Brightness and contrast sliders the same.
- **Parity:** for three photos and three tone settings (a strong S curve, brightness +40, contrast −30), a Playwright
  screenshot of the Result view (DPR 1, scale 1 crop of 400×400 px) equals the server's saved file, resized the same,
  within 1 level per channel on 99.9% of pixels. In Chromium and WebKit. This replaces the preview-equals-saved test.
- `C` toggles Crop and Result; the handles only take input in Crop.
- Crop drags repaint only the overlay.
- The canvas is sharp on a 2× screen.
- Save, Save and next, Reset, Remove and Delete behave exactly as now; the saved file is byte-identical to today's for
  the same box, rotation and tone (`cropper.py` is untouched).
- Existing tests pass.

## Before starting

- `photo-curation` main has another session's **uncommitted** work in `cropper.py`, `review.py`, `crop.css`,
  `crop.js` and `tests/test_archive.py` (the Remove button and Delete key, 6 lines of `crop.js`). ED2 starts after that
  is committed, on its own branch, so the two don't collide.
- Hand editors already running
  import the editor from the main checkout: restart them only when John is off them.

**Owners:** Jim (page), Roy (parity test, server untouched), Toby (review, the frame budget). Size: one session.
