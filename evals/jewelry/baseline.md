# E2: the as-run baseline

Jen, 2026-12-01; recomputed by Pete the same day on the 512 photos that ship. From `labels.tsv` (512 labelled
images; how they were counted, and the 27 taken out after a person looked at each photo, is in `RECONCILE.md`). Every
number here is reproduced by `python3 -m photocuration eval score`, which needs no API key, and checked by
`tests/test_evals.py`.

Claude's picks as they ran in November 2026 put every one of these photos in a gallery, so the as-run precision is the
share of its picks the reviewer kept: **kept / built**. Intervals are Wilson 95%.

## Precision of the as-run picks

| Gallery | Kept | Built | Precision | 95% interval |
|---|---:|---:|---:|---|
| Rings | 98 | 195 | 0.503 | 0.433–0.572 |
| Wedding & Engagement | 20 | 52 | 0.385 | 0.265–0.520 |
| Bespoke | 29 | 180 | 0.161 | 0.115–0.222 |
| Bangles & Cuffs | 44 | 80 | 0.550 | 0.441–0.654 |
| Recent work (removed before filing) | 0 | 5 | 0.000 | 0.000–0.434 |
| **All** | **191** | **512** | **0.373** | **0.332–0.416** |

The two sorts, apart:

| Batch | Kept | Built | Precision | 95% interval |
|---|---:|---:|---:|---|
| Contact sheets of the 20-year archive | 133 | 447 | 0.298 | 0.257–0.342 |
| A folder of recent work, sorted the next day | 58 | 65 | 0.892 | 0.794–0.947 |

The archive sort is the hard one, and on it about two of every three photos Claude put in a gallery came out. The
recent-work folder was already a maker's own selection of finished pieces; nearly everything in it belonged.

Contact-sheet picks only, by gallery: Rings 67 / 163 (0.411), Wedding 14 / 46 (0.304), Bespoke 23 / 174 (0.132),
Bangles 29 / 64 (0.453).

## Known flaws, stated plainly

1. **Only removals are labelled, not misses.** The reviewer saw Claude's picks, not the archive. A good photo Claude
   never picked has no label, so recall of the good photos cannot be measured here, and precision is the only honest
   number. 20 picks queued for Bangles were never built and 225 were hidden behind a larger near-duplicate; none of
   them is labelled.
2. **Most removals happened on one day, before quality tiers existed.** 264 of the 321 public removals are dated
   2026-11-14, the first pass, before the 2026-11-22 tiers (ready, upscale, look, cut) and the same-piece dedupe
   existed. A removal that day can mean "not good enough", "not this gallery's piece" or "we have a better shot of
   this one"; the log does not say which. 26 public removals were the dedupe's own proposals, applied; without them,
   precision is 191 / 486 = 0.393 (0.351–0.437).
3. **One reviewer.** Every label is one person's call on one pass (two passes for Rings, Wedding and Bespoke). There
   is no second rater, so no agreement figure between people to set a ceiling for the model.
4. **The picks have no model version.** They were made in chat sessions from contact sheets on 2026-11-14 and
   2026-11-15, with no model ID or prompt recorded. The baseline is "Claude in chat, November 2026", not a
   reproducible run. E3's rerun exists to fix that.
5. **Kept is a state, not a vote.** Kept means "not removed by 2026-11-22". Bangles had one pass; Bespoke kept 29 of
   180. Later edits on the live site are not in this record.
6. **The context differed.** The as-run picks were made from contact sheets of about 36 thumbnails, with the whole
   sheet in view; the rerun sees one photo at a time and cannot see that a better shot of the same piece exists.

The plan's exclusions (worn, in-hand and bench shots: 553 reviewed items, 448 of them removed) leave the public set
with a higher precision than the full record. The 27 photos taken out after the look (18 kept, 9 removed, mostly
process photos with her hands in them) pull it the other way, from 0.388 on 539 to 0.373 on 512. Over all 1,092
reviewed items, kept / built is 314 / 1,092 = 0.288.

## Against the recorded rerun (E3)

Same photos, one at a time, `claude-sonnet-5-5` at effort low, scored by `evals/score.py`. Precision means the same
thing in every row: of the photos the model would keep, the share the reviewer kept.

**On the shipped set (512 photos, `demo/heather/eval/`).** The recorded predictions, re-scored against the 512 labels;
no model was called again for this table.

| Run | Precision | Removals caught | Agreement | Keeps | Bar |
|---|---|---|---|---:|---|
| As run, in chat (above) | 0.373 (0.332–0.416) | 0 of 321 | 0.373 | 512 | not met |
| `pick-v1.md`, plain | 0.363 (0.320–0.408) | 26 of 321, 0.081 | 0.379 | 463 | not met |
| `pick-v2.md`, rubric from the record | 0.641 (0.569–0.707) | 256 of 321, 0.798 | 0.727 | 181 | met, in sample |
| `pick-v2.md`, held-out half only (259) | 0.631 (0.524–0.726) | 0.812 | 0.722 | | met |

**As recorded (539 photos, before the look).** The rows in `evals/runs/scores.jsonl`, unchanged; `evals/score.py`
reproduces them exactly from the same predictions against the 539-row labels (SHA-256 `d05571921527…`).

| Run | Precision | Removals caught | Agreement | Keeps | Bar |
|---|---|---|---|---:|---|
| As run, in chat | 0.388 (0.348–0.430) | 0 of 330 | 0.388 | 539 | not met |
| `pick-v1.md`, plain | 0.369 (0.327–0.414) | 31 of 330, 0.094 | 0.382 | 474 | not met |
| `pick-v2.md`, rubric from the record | 0.638 (0.567–0.704) | 262 of 330, 0.794 | 0.709 | 188 | met, in sample |
| `pick-v2.md`, held-out half only | 0.621 (0.516–0.715) | 0.807 | 0.698 | | agreement just under 0.70 |

v1 asked plainly and kept nearly everything: no better than the original picks. v2's rubric was counted from the
derive half of the 539 labels (ids 0–7), and it also hands the model the original pixel size, which v1 never saw; the
held-out half (ids 8–f) is the fairer read. On the 539 it missed agreement by 0.002; on the 512 it clears all three,
but only because 27 photos left the set, not because the model changed, so read it as "at the bar", not "over it".
Both are one run each; neither has been repeated for variance.

**The demo set is the same input.** A live check on 2026-12-01 sent the first 10 photos from `demo/heather/eval/`
with `pick-v2.md`: all 10 decisions and every input-token count matched the recorded run (USD 0.0311, in
`evals/runs/spend.jsonl`). Rerun it yourself with `ANTHROPIC_API_KEY` set:
`python3 -m photocuration eval run --prompt evals/prompts/pick-v2.md --limit 10`.

The v2 rubric's own counts ("43 / 48 removed" and the like) were taken from the 539 and are left as the prompt was
run: changing them would change the prompt's SHA-256 and make the recorded run unreproducible.
