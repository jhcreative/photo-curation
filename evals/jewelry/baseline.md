# The as-run baseline

George, 2026-12-01; recomputed by Roy the same day on the 504 photos that ship. From `labels.tsv` (504 labelled
images; how they were counted, and the 35 taken out after each photo was looked at, is in `RECONCILE.md`). Every
number here is reproduced by `python3 -m photocuration eval score`, which needs no API key, and checked by
`tests/test_evals.py`.

Claude's picks as they ran in November 2026 put every one of these photos in a gallery, so the as-run precision is the
share of its picks the reviewer kept: **kept / built**. Intervals are Wilson 95%.

## Precision of the as-run picks

| Gallery | Kept | Built | Precision | 95% interval |
|---|---:|---:|---:|---|
| Rings | 98 | 195 | 0.503 | 0.433–0.572 |
| Wedding & Engagement | 20 | 52 | 0.385 | 0.265–0.520 |
| Bespoke | 27 | 173 | 0.156 | 0.110–0.218 |
| Bangles & Cuffs | 43 | 79 | 0.544 | 0.435–0.650 |
| Recent work (removed before filing) | 0 | 5 | 0.000 | 0.000–0.434 |
| **All** | **188** | **504** | **0.373** | **0.332–0.416** |

The two sorts, apart:

| Batch | Kept | Built | Precision | 95% interval |
|---|---:|---:|---:|---|
| Contact sheets of the 20-year archive | 131 | 440 | 0.298 | 0.257–0.342 |
| A folder of recent work, sorted the next day | 57 | 64 | 0.891 | 0.791–0.946 |

The archive sort is the hard one, and on it about two of every three photos Claude put in a gallery came out. The
recent-work folder was already a maker's own selection of finished pieces; nearly everything in it belonged.

Contact-sheet picks only, by gallery: Rings 67 / 163 (0.411), Wedding 14 / 46 (0.304), Bespoke 21 / 167 (0.126),
Bangles 29 / 64 (0.453).

## Known flaws, stated plainly

1. **Only removals are labelled, not misses.** The reviewer saw Claude's picks, not the archive. A good photo Claude
   never picked has no label, so recall of the good photos cannot be measured here, and precision is the only honest
   number. 20 picks queued for Bangles were never built and 225 were hidden behind a larger near-duplicate; none of
   them is labelled.
2. **Most removals happened on one day, before quality tiers existed.** 259 of the 316 public removals are dated
   2026-11-14, the first pass, before the 2026-11-22 tiers (ready, upscale, look, cut) and the same-piece dedupe
   existed. A removal that day can mean "not good enough", "not this gallery's piece" or "we have a better shot of
   this one"; the log does not say which. 26 public removals were the dedupe's own proposals, applied; without them,
   precision is 188 / 478 = 0.393 (0.351–0.438).
3. **One reviewer.** Every label is one person's call on one pass (two passes for Rings, Wedding and Bespoke). There
   is no second rater, so no agreement figure between people to set a ceiling for the model.
4. **The picks have no model version.** They were made in chat sessions from contact sheets on 2026-11-14 and
   2026-11-15, with no model ID or prompt recorded. The baseline is "Claude in chat, November 2026", not a
   reproducible run. The recorded rerun below exists to fix that.
5. **Kept is a state, not a vote.** Kept means "not removed by 2026-11-22". Bangles had one pass; Bespoke kept 27 of
   173. Later edits on the live site are not in this record.
6. **The context differed.** The as-run picks were made from contact sheets of about 36 thumbnails, with the whole
   sheet in view; the rerun sees one photo at a time and cannot see that a better shot of the same piece exists.

The plan's exclusions (worn, in-hand and bench shots: 553 reviewed items, 448 of them removed) leave the public set
with a higher precision than the full record. The 35 photos taken out after the two looks (21 kept, 14 removed: mostly
process photos with her hands in them, then six cufflinks worn on a cuff) pull it the other way, from 0.388 on 539 to
0.373 on 504. Over all 1,092
reviewed items, kept / built is 314 / 1,092 = 0.288.

## Against the recorded rerun

Same photos, one at a time, `claude-sonnet-5-5` at effort low, scored by `evals/score.py`. Precision means the same
thing in every row: of the photos the model would keep, the share the reviewer kept.

**On the shipped set (504 photos, `demo/heather/eval/`).** The recorded predictions, re-scored against the 504 labels;
no model was called again for this table.

| Run | Precision | Removals caught | Agreement | Keeps | Bar |
|---|---|---|---|---:|---|
| As run, in chat (above) | 0.373 (0.332–0.416) | 0 of 316 | 0.373 | 504 | not met |
| `pick-v1.md`, plain | 0.363 (0.320–0.408) | 26 of 316, 0.082 | 0.379 | 455 | not met |
| `pick-v2.md`, rubric from the record | 0.648 (0.575–0.714) | 254 of 316, 0.804 | 0.730 | 176 | met, in sample |
| `pick-v2.md`, held-out half only (256) | 0.622 (0.514–0.719) | 0.812 | 0.723 | | met |

**As recorded (539 photos, before the looks).** The rows in `evals/runs/scores.jsonl`, unchanged; `evals/score.py`
reproduces them exactly from the same predictions against the 539-row labels (SHA-256 `d05571921527…`).

| Run | Precision | Removals caught | Agreement | Keeps | Bar |
|---|---|---|---|---:|---|
| As run, in chat | 0.388 (0.348–0.430) | 0 of 330 | 0.388 | 539 | not met |
| `pick-v1.md`, plain | 0.369 (0.327–0.414) | 31 of 330, 0.094 | 0.382 | 474 | not met |
| `pick-v2.md`, rubric from the record | 0.638 (0.567–0.704) | 262 of 330, 0.794 | 0.709 | 188 | met, in sample |
| `pick-v2.md`, held-out half only | 0.621 (0.516–0.715) | 0.807 | 0.698 | | agreement just under 0.70 |

v1 asked plainly and kept nearly everything: no better than the original picks. v2's rubric was counted from the
derive half of the 539 labels (ids 0–7), and it also hands the model the original pixel size, which v1 never saw; the
held-out half (ids 8–f) is the fairer read. On the 539 it missed agreement by 0.002; on the 504 it clears all three,
but only because 35 photos left the set, not because the model changed, so read it as "at the bar", not "over it".
Both are one run each; neither has been repeated for variance.

**The demo set is the same input.** A live check on 2026-12-01 sent the first 10 photos from `demo/heather/eval/`
with `pick-v2.md`: all 10 decisions and every input-token count matched the recorded run (USD 0.0311, in
`evals/runs/spend.jsonl`). Rerun it yourself with `ANTHROPIC_API_KEY` set:
`python3 -m photocuration eval run --prompt evals/prompts/pick-v2.md --limit 10`.

The v2 rubric's own counts ("43 / 48 removed" and the like) were taken from the 539 and are left as the prompt was
run: changing them would change the prompt's SHA-256 and make the recorded run unreproducible.
