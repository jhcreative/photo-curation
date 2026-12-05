# photo-curation

One engine for curating photos with a model and a person: code and Claude do the reading, sorting and drafting,
and a person makes every decision that matters, with each one logged. Three real jobs shaped it, and each is told
here as a case study from the records: a jewelry artist's archive back to 2005, an event gallery, and licensed images
for an article.

Shown working on [johnhiemstra.com/services/content-curation](https://johnhiemstra.com/services/content-curation).

Built by **John Hiemstra** (design, architecture and every call a person made in these stories), working with a team
of AI agents whose decisions and reviews are on the record in `docs/`.

[![Photo Curation, the demo's opening card](docs/delivery/video/stills/still-0003-open-card.png)](https://www.youtube.com/watch?v=qeBPlsLBCbw)

**[Watch the demo on YouTube](https://www.youtube.com/watch?v=qeBPlsLBCbw)**, two and a half minutes, silent and captioned: the archive deduped, tiered and
read by the model, then a person's removal, crop and the score against John's removals. The same video is in the repo
as an [MP4](docs/delivery/video/photo-curation-demo.mp4).

## Who it serves

- **The maker with decades of photos of her work.** They sit on old drives, in backups of backups and in a dead
  website's media folder, with the best version of each picture buried under its worst. The engine finds every image
  once, matches old copies back to their originals, lets a model sort them, and puts the choosing in a person's hands.
  In chapter 1, 354,283 image files on two drives became 4,038 unique images and then a portfolio of 228 pieces; a
  person removed what Claude got wrong, and every removal was logged.
  [Chapter 1: the jewelry archive](docs/chapters/01-jewelry-archive.md).
- **The event business with a day's shots and a post due.** The model drafts the alt text, captions and the story of
  the event; code checks every draft before anyone reads it; a person approves each one. In chapter 2, 162 photos from
  a two-day street event became a nineteen-photo gallery, a post draft and a carousel, and the person accepted none of
  the 19 suggested crops as they stood.
  [Chapter 2: the event gallery](docs/chapters/02-event-gallery.md).
- **The editor who needs images an article can legally carry.** The search returns public-domain and CC0 candidates
  only, each with its licence, author and credit line, and each must carry its own plant's name before it counts. In
  chapter 3, eighteen free plant photographs went to Rockstar Blends' ingredient pages, and three wrong-species first
  picks were caught and replaced before anything was published.
  [Chapter 3: images for an article](docs/chapters/03-article-images.md).

## Start here

```bash
git clone https://github.com/jhcreative/photo-curation && cd photo-curation
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
python3 -m photocuration demo
```

The demo runs the whole archive pipeline on `demo/heather/`, 556 photographs from Heather Reilly's archive
(chapter 1), into `out/` (git-ignored), in under twenty seconds on a laptop: one original per SHA-256, galleries by
category, a sharpness tier for every photo, near-repeat groups that match old copies to their originals, contact sheets
ready for a model, an upscale check page and a review page per gallery. It ends by checking itself against
`demo/heather/SOURCES.tsv`: of 31 old copies, it pairs 30 with their originals and proposes the original as the keeper,
and it names the one it misses. It needs Python 3.11 or later and Pillow, and nothing else: no model, no key, no
network. Open any gallery's `index.html` under `out/galleries/`, or run `python3 -m photocuration review` to serve the
pages and remove photos for real.

Then frame and tone a photo by hand:

```bash
python3 -m photocuration edit
```

That opens the crop and tone editor at `http://127.0.0.1:8771/crop/` on the demo's galleries: every photo on one contact
sheet, then for each one a crop frame to drag, aspect presets, quarter turns, brightness, contrast and a curves editor,
with the result previewed on black. Edits are stored as parameters in `out/crop/edits.json` and always applied to the
untouched original; results go to `out/crop/out/`, and Reset takes an edit back. The server listens on this machine only
and writes nowhere but `out/`.

Then score a model against the person:

```bash
python3 -m photocuration eval score
```

That re-scores every recorded run against the person's 504 labels, with no API key, and prints the table chapter 1
reports. Claude's picks as they ran kept a precision of 0.373; a prompt with a rubric written from the removals reached
0.648, and 0.622 on the half of the photographs its rubric was not written from: at the bar, not over it. Each run's
model ID and prompt SHA-256 are in `evals/runs/scores.jsonl`, recorded on 539 labels before the last 35 photographs
came out; `eval score` re-scores the same predictions on the 504 that ship (`evals/jewelry/baseline.md` has both). To rerun the picks on the published
photographs, or try a better prompt against the same labels, set a key (ten photographs cost about three US cents):

```bash
pip install -e '.[eval]'
ANTHROPIC_API_KEY=... python3 -m photocuration eval run --prompt evals/prompts/pick-v2.md --limit 10
```

### Run it on your own folder

With the package installed (`pip install -e .` above), copy `demo/heather/photocuration.toml` next to your photos,
set `workspace = "out"`, and edit the sources, categories and galleries. Nothing in the engine knows about jewelry.
Then, from that folder:

```bash
python3 -m photocuration ingest                # one original per SHA-256, into the workspace's library
python3 -m photocuration build                 # file the catalog into galleries
python3 -m photocuration quality               # measure and tier every photo
python3 -m photocuration dedupe candidates     # near-repeat groups to confirm; then: dedupe score
python3 -m photocuration sheets make           # contact sheets and PROMPT.md for a model
python3 -m photocuration sheets apply 001.json # record what the model said about sheet 001
python3 -m photocuration review                # the review page, http://127.0.0.1:8771/
python3 -m photocuration edit                  # the hand crop and tone editor, http://127.0.0.1:8771/crop/
```

The library keeps your originals byte-for-byte, EXIF and GPS location included; publish the gallery pages and
thumbnails, never `out/library/originals/`. Sending a contact sheet to a model is a separate, deliberate step: the
sheets are files, and nothing leaves the machine on its own.

## What to look at

| If you're asking… | Read |
|---|---|
| How well does a model's eye match a person's taste? | `evals/` (the scorer, its bar in code, a model ID and prompt hash on every row) · [chapter 1](docs/chapters/01-jewelry-archive.md) |
| Where does the model stop and the person start? | `src/photocuration/archive/review.py` (every removal to `removed.tsv`) · `src/photocuration/archive/catalog.py` (a human tag outranks every other source) · the section below |
| How does a model tag thousands of photos? | `src/photocuration/archive/sheets.py` (numbered contact sheets out, the model's JSON back, an unanswered cell reported and never guessed) · `out/sheets/PROMPT.md` after a demo run |
| How does an old web copy find its original? | `src/photocuration/archive/ingest.py` (SHA-256, sources opened read-only and re-checked at the end) · `src/photocuration/archive/dedupe.py` (difference hash, notes and colour, average linkage, then the sharpest keeper) |
| How does it judge a soft photo? | `src/photocuration/archive/quality.py` (Laplacian sharpness at a fixed size, JPEG quality from the quantization table) · `src/photocuration/archive/upscale_qc.py` (an upscaler's result beside the original at 100%) |
| Why crop by hand? | `src/photocuration/archive/cropper.py` (its security model at the top) · `tests/test_archive.py` (a save that writes the original, stacks edits or departs from the previewed table fails) · [chapter 1](docs/chapters/01-jewelry-archive.md) (three machine passes, then a hand editor) |
| How do you keep a model's words in line? | `src/photocuration/words/gates.py` · `tests/test_words.py` (each planted defect caught by the gate that guards it) · [chapter 2](docs/chapters/02-event-gallery.md) |
| How do you know an image is free to use? | `src/photocuration/commons/licence.py`, `src/photocuration/commons/search.py` · `tests/test_commons.py` · `demo/commons/` · [chapter 3](docs/chapters/03-article-images.md) |
| Do the tests catch anything? | `tests/` plants the defect each check guards: a copy under a new name, a removal a rebuild must not undo, a cross-site write, a non-free licence, a draft that speaks for someone |

## Where the model stops and the person starts

Each step hands over at a named point, and the code holds the line there.

- **Copies.** Exact copies need no judgement: ingest keeps one original per SHA-256. Near-repeats do. The engine
  proposes groups, a person confirms them in `process/groups.tsv`, and only then does it propose a keeper.
- **Tags.** Claude reads contact sheets and its answers are stored as `claude` tags. Any person's tag outranks them, and
  no script ever writes one.
- **Removals.** A person selects photos on the review page and saves. Each removal is appended to `removed.tsv`, a
  rebuild never brings it back, and the library original is never deleted.
- **Quality.** Code measures sharpness and size and sorts each photo into ready, upscale, look or cut. The look tier
  exists for the photos a number cannot settle. The upscale check page shows what a model added and records nothing on
  its own; a person names the rejects.
- **Framing.** Cropping is by hand, in the browser, stored as parameters and applied to the untouched original.
- **Words.** The model drafts; the gates in `src/photocuration/words/gates.py` reject a draft that describes the photos in the story,
  speaks for a person, names someone who wasn't tagged or links somewhere the facts didn't supply. Then a person approves
  what passes.
- **Licences.** Public domain and CC0 pass; everything else is rejected. Widening the rule is a person's call, never
  the script's.

## Run the tests

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
.venv/bin/pytest
```

The tests use made-up photos, a made-up event with one made-up consenting person, and a faked Commons API. Nothing
reaches a real service. For article images against the real API, `python3 -m photocuration commons "Cannabis sativa
Köhler" --binomial "Cannabis sativa"` returns the free candidates with their licence and credit.

## Licence

The code and the docs are MIT (`LICENSE`). Heather Reilly's photographs are used with her permission and are not
licensed for reuse. The Commons images are public domain or CC0, each listed with its source in
`demo/commons/SOURCES.tsv`.
