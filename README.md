# photo-curation

One small engine for curating photos with a model and a person: code and Claude do the reading, sorting and drafting,
and a person makes every decision that matters, with each one logged. Three real jobs shaped it, and each is told
here as a case study from the records: a jewelry artist's archive back to 2005, an event gallery, and licensed images
for an article.

Built by **John Hiemstra** (design, architecture and every call a person made in these stories), working with a team
of AI agents whose decisions and reviews are on the record in `docs/`.

<!-- V1: screencast still + link -->

## Who it serves

- **The maker with decades of photos of her work,** spread over old drives, backups of backups and a dead website's
  media folder, with the best version of each picture buried under its worst. The engine finds every image once,
  matches old copies back to their originals, lets a model sort them, and puts the choosing in a person's hands.
  [Chapter 1: the jewelry archive](docs/chapters/01-jewelry-archive.md).
- **The event business with a day's shots and a post due.** The model drafts the alt text, captions and the story of
  the event; code checks every draft before anyone reads it; a person approves each one.
  [Chapter 2: the event gallery](docs/chapters/02-event-gallery.md).
- **The editor who needs images an article can legally carry.** The search returns public-domain and CC0 candidates
  only, each with its licence, author and credit line, and each must carry its own plant's name before it counts.
  [Chapter 3: images for an article](docs/chapters/03-article-images.md).

## Start here

<!-- W1: confirm the commands, the set's size and the run time once demo/heather/ and the eval command land (Pete, Jen) -->

```bash
git clone https://github.com/jhcreative/photo-curation && cd photo-curation
python3 -m pip install Pillow
python3 -m photocuration demo
```

The demo runs the whole archive pipeline on `demo/heather/`, photographs from Heather Reilly's archive (chapter 1),
into `out/` (git-ignored): one original per SHA-256, galleries by category, a sharpness tier for every photo,
near-repeat groups that match old copies to their originals, contact sheets ready for a model, an upscale check page
and a review page per gallery. It needs Python 3.11 or later and Pillow, and nothing else: no model, no key, no
network. Open any gallery's `index.html` under `out/galleries/`, or run `python3 -m photocuration review` to serve the
pages and remove photos for real.

Then score a model against the person:

```bash
ANTHROPIC_API_KEY=... python3 -m photocuration eval
```

That reruns the scored picks on the published photographs and prints the same table chapter 1 reports, with the model
ID and the prompt's SHA-256 on every row, so you can check the numbers or try a better prompt against the same labels.

### Run it on your own folder

Copy `demo/heather/photocuration.toml` next to your photos and edit the sources, categories and galleries. Nothing in
the engine knows about jewelry. Then:

```bash
python3 -m photocuration ingest                # one original per SHA-256, into the workspace's library
python3 -m photocuration build                 # file the catalog into galleries
python3 -m photocuration quality               # measure and tier every photo
python3 -m photocuration dedupe candidates     # near-repeat groups to confirm; then: dedupe score
python3 -m photocuration sheets make           # contact sheets and PROMPT.md for a model
python3 -m photocuration sheets apply 001.json # record what the model said about sheet 001
python3 -m photocuration review                # the review page, http://127.0.0.1:8771/
python3 -m photocuration crop                  # the hand crop and tone editor
```

The library keeps your originals byte-for-byte, EXIF and GPS location included; publish the gallery pages and
thumbnails, never `out/library/originals/`. Sending a contact sheet to a model is a separate, deliberate step: the
sheets are files, and nothing leaves the machine on its own.

## What to look at

| If you're asking… | Read |
|---|---|
| How well does a model's eye match a person's taste? | `evals/` (the scorer, its bar in code, a model ID and prompt hash on every row) · [chapter 1](docs/chapters/01-jewelry-archive.md) |
| Where does the model stop and the person start? | `src/photocuration/archive/review.py` (every removal to `removed.tsv`) · `archive/catalog.py` (a human tag outranks every other source) · the section below |
| How does a model tag thousands of photos? | `archive/sheets.py` (numbered contact sheets out, the model's JSON back, an unanswered cell reported and never guessed) · `out/sheets/PROMPT.md` after a demo run |
| How does an old web copy find its original? | `archive/ingest.py` (SHA-256, sources opened read-only and re-checked at the end) · `archive/dedupe.py` (difference hash, notes and colour, average linkage, then the sharpest keeper) |
| How does it judge a soft photo? | `archive/quality.py` (Laplacian sharpness at a fixed size, JPEG quality from the quantization table) · `archive/upscale_qc.py` (an upscaler's result beside the original at 100%) |
| Why crop by hand? | `archive/cropper.py` and [chapter 1](docs/chapters/01-jewelry-archive.md) (three machine passes, then a hand editor) |
| How do you keep a model's words in line? | `src/photocuration/words/gates.py` · `tests/test_words.py` (each planted defect caught by the gate that guards it) · [chapter 2](docs/chapters/02-event-gallery.md) |
| How do you know an image is free to use? | `src/photocuration/commons/licence.py`, `commons/search.py` · `tests/test_commons.py` · `demo/commons/` · [chapter 3](docs/chapters/03-article-images.md) |
| Do the tests catch anything? | `tests/` plants the defect each check guards: a copy under a new name, a removal a rebuild must not undo, a cross-site write, a non-free licence, a draft that speaks for someone |

## The three chapters

1. [The jewelry archive](docs/chapters/01-jewelry-archive.md). 354,283 image files on two drives became 4,038 unique
   images and then 228 published pieces, many rescued from old low-resolution copies by going back to the original.
   Claude tagged; a person removed what Claude got wrong, and every removal was logged.
2. [The event gallery](docs/chapters/02-event-gallery.md). 162 picked photos from two days of a street event became a
   nineteen-photo gallery, a post draft and a carousel. The person overrode the model's colour and crop suggestions
   more often than not.
3. [Images for an article](docs/chapters/03-article-images.md). Eighteen public-domain and CC0 plant photographs for
   Rockstar Blends' ingredient pages, with three wrong-species first picks caught and replaced.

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
- **Words.** The model drafts; the gates in `words/gates.py` reject a draft that describes the photos in the story,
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
