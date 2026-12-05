# The labelled set, reconciled

George, 2026-12-01. Built by `evals/jewelry/build_labels.py` from the private archive's records (read-only); every count
below is in `counts.json`, written by the same run as `labels.tsv`.

> **Consent.** These labels are the removal statistics for one maker's own work. Heather Reilly said yes on
> 2026-12-01 (`docs/consent/2026-12-01-heather-reilly.md`): her pieces, her name and these counts are public. Worn,
> in-hand and bench photos stay out whatever her answer, and so does any photo with a person, a hand or a private name
> in it (below).

## What a label is

Claude sorted contact sheets by eye into `picks.tsv` (sheet, cell, category, ground, a short description, an optional
gallery to move to). A builder turned the picks into galleries: per category, photos within dhash distance 8 of each
other collapse to the largest file. The reviewer then went through each gallery in a review page that could only
remove or move what the gallery showed; every removal was appended to that gallery's `removed.tsv` with a time.

So the unit is **a built gallery item**: a photo Claude picked that a gallery showed. Its label is `removed` if it is
in a `removed.tsv`, else `kept`. Every kept item is in a gallery manifest today; there is no third state.

| Column | Meaning |
|---|---|
| `id` | `sha256("photo-curation:" + sha256 of the original file)[:12]`. The salt is fixed and public. It hides nothing from someone who holds the original; the IDs point at nothing public |
| `gallery` | The gallery where the reviewer judged it: where it was removed, or where it sits today |
| `category` | Claude's category: F finished piece, M several pieces on black, P process, G web card |
| `claude_quality_tag` | Claude's earlier catalog tag (good, weak, hero), `none` for photos never cataloged |
| `label` | `kept` or `removed` |
| `removed_at` | The date only |
| `dedupe_flag` | What the later same-piece dedupe proposed for it (`keep`, `remove`, blank when it was in no group) |
| `batch` | `contact-sheet` (the archive sort) or `recent-import` (a folder of recent work sorted the next day) |
| `filed_by_claude` | The gallery Claude filed or suggested it for, before any move by the reviewer |

Removal notes, file names, descriptions and paths stay private. The photos themselves ship in `demo/heather/eval/`,
one per label, named by `id`, each byte for byte the JPEG the model was sent.

## From picks to built items

| Gallery | Pick rows | Claude moved in | Claude moved out | Filed here | Hidden as near-duplicates | First built |
|---|---:|---:|---:|---:|---:|---:|
| Rings | 246 | 4 | 46 | 204 | 2 | 202 |
| Wedding & Engagement | 234 | 51 | 4 | 281 | 7 | 274 |
| Bespoke | 333 | 3 | 33 | 303 | 15 | 288 |
| Trinkets | 291 | 5 | 0 | 296 | 29 | 267 |
| Bangles (promo) | 160 picks + 262 bench cells | 0 | 0 | 422 | 172 | 250 |
| Recent work | 78 | 0 | 0 | 78 | 0 (not collapsed) | 78 |
| **All** | **1,604** | | | | **225** | **1,359** |

- Every one of the 1,604 rows resolves to a distinct image; none is picked twice and none points at an empty cell.
- **20 picks never reached a gallery.** Claude marked 20 (19 from Bespoke, 1 from Wedding) for Bangles; the builder
  queued them in `moved-to-bangles.tsv`, and the Bangles build never read that file. They have no label.
- **225 picks were hidden** as near-duplicates behind a larger copy and never shown on their own. They have no label.
- The first-build counts match the records: the 2026-11-14 commit names Wedding 274, Rings 202, Trinkets 267 and
  Bespoke 144 shown after 144 removed (288); the Bangles commit names 250.

## From built items to labels

1,359 items were built. 1,359 = 778 logged removals + 581 items in a manifest today, with no item in neither and none
in both. Checked against every manifest in the archive's git history: no image ever shown is missing from the count.

One identity differs from the reconstruction: two worn shots of one piece tie on pixel area, and the real build
showed the other one of the pair. It is category W, so it leaves the public set either way.

**Moves.** The reviewer moved 120 photos Wedding to Rings and 3 Rings to Wedding (2026-11-14), 71 of the 78 recent-work
photos into the four galleries (2026-11-15), and 7 Bespoke photos to Bangles (2026-11-22). A move is not a removal:
the photo is labelled by its fate in the gallery where it landed. Of the 504 public labels, 97 sit in a gallery other than
the one Claude filed them for (51 kept, 46 removed).

**Removals by day**, all categories: 2026-11-14: Rings 206, Wedding 118, Bespoke 232; 2026-11-15: Bespoke 2, Recent 7;
2026-11-22: Bangles 193, Rings 9, Bespoke 9, Wedding 2. Total 778. The 2026-11-22 gallery-state note logged Rings 206,
Wedding 118 and Bespoke 234 (232 + 2) and Bangles unreviewed; the Bangles review and the quality cuts came later that
day.

## What leaves the public set

| Dropped | Kept | Removed | Total | Why |
|---|---:|---:|---:|---|
| Trinkets | 267 | 0 | 267 | Built, never reviewed (parked 2026-11-14): kept means unseen, not chosen |
| W, worn (customers' hands) | 67 | 211 | 278 | The plan: never in this repo |
| H, in hand | 37 | 113 | 150 | The plan: never in this repo |
| S, the maker at the bench | 1 | 124 | 125 | The plan: never in this repo |
| **All dropped** | 372 | 448 | **820** | |

W, H and S together drop **553** reviewed items (105 kept, 448 removed).

## Looked at, one by one

Once the photos themselves were to be published, every process (P) and web-card (G) photo, and every other photo at
contact-sheet size, was looked at one by one before it shipped. Two of the team's AI agents did the looking, on
2026-12-01: Roy first, who took out 27, then Orly on a second look, who took out 8 more (one with fingers in the frame,
six cufflinks worn on a shirt cuff, and one trade-show case not confirmed as the maker's work). That makes 35. Their
IDs and reasons are in `excluded.tsv`; the images are not in this repo.

| Reason | Kept | Removed | Total |
|---|---:|---:|---:|
| A hand or fingers in the frame | 11 | 4 | 15 |
| A person at work in the frame (an arm, a body, a strip of video stills of people) | 5 | 0 | 5 |
| A private printed document in the frame | 1 | 2 | 3 |
| A personal name, as the piece or handwritten beside it | 0 | 2 | 2 |
| The maker at the bench, her face in view | 1 | 0 | 1 |
| Text naming private people (her family), with a portrait | 0 | 1 | 1 |
| A phone number in the frame | 1 | 0 | 1 |
| Worn on a person (a cufflink on a shirt cuff) | 2 | 4 | 6 |
| Not confirmed as the maker's work (a trade-show case) | 0 | 1 | 1 |
| **All** | **21** | **14** | **35** |

By category: P 14 kept / 1 removed, F 7 / 12, G 0 / 1. By gallery: Bangles 17 / 4, Bespoke 2 / 8, Rings 1 / 2,
Wedding 1 / 0. The process photos were mostly kept, and many showed her hands, so this cut falls on the kept side.

## The public set

1,359 built − 820 dropped − 35 looked at = **504 labelled images: 188 kept, 316 removed.** (Before the looks, the set
was 539: 209 kept, 330 removed. The recorded runs in `evals/runs/scores.jsonl` were scored on those 539, whose
labels file had SHA-256 `d05571921527…`; `baseline.md` gives both.)

| Gallery | Kept | Removed | Total |
|---|---:|---:|---:|
| Rings | 98 | 97 | 195 |
| Wedding & Engagement | 20 | 32 | 52 |
| Bespoke | 27 | 146 | 173 |
| Bangles & Cuffs | 43 | 36 | 79 |
| Recent work (removed before filing) | 0 | 5 | 5 |
| **All** | **188** | **316** | **504** |

By category: F 152 kept / 279 removed, P 32 / 14, M 4 / 16, G 0 / 7. By batch: contact sheets 131 / 309, recent
import 57 / 7. Removal dates in the public set: 2026-11-14: 259, 2026-11-15: 6, 2026-11-22: 51.

Reproduce: `python3 evals/jewelry/build_labels.py --root <private archive>` rewrites `labels.tsv` and `counts.json`
byte for byte from the same records and `excluded.tsv`.
