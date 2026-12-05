# Chapter 1: the jewelry archive

*For the maker with decades of photographs of her work and no single place that holds them.*

Heather Reilly is a jewelry artist who makes rings, bangles and custom pieces. Her photographs of that work, back to
2005, outlived the cameras and computers that made them and the websites that once showed them. By
the autumn of 2026 they sat on two external drives, in portfolio folders, phone rolls, backups of backups and the media
folder of an old WordPress site, with family pictures in the same folders. Her new site,
[heather-reilly.com](https://heather-reilly.com), needed a portfolio built from them, and most of what came to hand
first was the worst version of each picture.

> "we have genuinely crap OOOLD low-res photos, some already poorly edited and then matched to old originals that have better chance of being better with modern editing."
>
> — **John** · 2026-12-01

That is the job this chapter follows: find every photograph once, match each tired web copy back to the original it
came from, let a model take the first pass through thousands of them, and give a person the final word on every one.
It took seven weeks, from the first scan on October 4 to a portfolio of 228 pieces on November 23, which went live
with her new site on November 28.

## Finding every photograph once

The first step touched nothing. The read-only scan of both drives counted **354,283 image files**: 117,367 on one drive
and 236,916 on the other, every format from phone photos to Canon RAW and layered Photoshop files. Path rules sorted
the likely jewelry into tiers. The strongest tier held folders named for a house line, a metal or a karat, and in it
there were about four files for every distinct image, because the same folders had been copied from one backup to the
next for years. Folders where jewelry sat beside family photographs were sorted by eye where they lay, and only the
jewelry was copied out.

Ingest then read every candidate, hashed it with SHA-256 and kept one original per hash, along with every path where
that hash had been found. The result was **4,038 unique jewelry images**. The filenames carried more than anyone had
written down elsewhere: metal and karat (`18kwht`, `omGOLDY22k`), the year, and the names of her house lines. The
engine in this repo keeps that pattern: `src/photocuration/archive/ingest.py` opens sources read-only and fails
loudly if any of them changed during the run.

## Old copies, better originals

SHA-256 finds only identical files. The harder copies were the ones that had been resized for a 2009 website, saved
again as a smaller JPEG or edited by hand years ago, each a different file showing the same shot. Of the photographs
kept by mid-November, 296 were under 600 pixels on the long edge, most of them web images from that era. The difference
hash groups those versions with the camera file they came from, and the engine proposes keeping the best of the group,
measured by size and sharpness, so the work starts from the original instead of its weakest descendant.

Modern editing could do a great deal for those originals, and the team wrote down what it must never do. The first
rule of the workflow reads:

> **Never invent the piece.** No generative model touches the jewelry: not hammer marks, facets, stones, engraving or
> chain links.

Each small photo was cleaned before it was enlarged, given one careful pass at most, and checked at 100% beside the
original. John's instruction for the smallest was to "get those 2× carefully before going to 1920". Where a photo
had already been upscaled once, the next attempt ran again from the original, never on top of the earlier result.
In the end **133 upscales** were approved by a person, every one of the 196 curated pieces from the archive had a
cover, and one ring stayed small, at 600 pixels from a 300-pixel original, because nothing sharper existed.

## Claude reads the contact sheets

Four thousand photographs are too many to send one at a time and too many for a person to tag. The engine prints them
as contact sheets instead, up to thirty numbered cells to a page, and Claude answers each sheet with a category, a
short note on what it sees and a quality call for every cell. Those answers filed the photographs into galleries by
category.

John, who designed the new site, then went through each gallery page and removed what Claude had gotten wrong,
near-repeats of a piece already shown among them. Every removal was written to a log with the photograph's hash and
the time, so a rebuild of the gallery could never bring it back, and the original in the library was never deleted.
By mid-November the galleries held about 1,140 kept photographs. The removal log was written to protect the work, and
it became the source of the measurement below: the one place where a model's judgement and a person's sit side by
side, photograph by photograph.

## Three crops that looked worse

Every published piece needed a cover framed around it. The first attempt was a machine crop that found the piece and
framed it. Three passes followed, one on the piece's percentile extent, one on its full extent with centring, and one
that treated plain and busy grounds differently. Each fixed one failure and exposed another, and John's verdict on the
result was two words: "looks worse". The team's notes from that day name the cause:

> Framing a piece is judgement; the detector could not tell a white ring from a white ground or a ring from the
> fingers holding it.

The fourth attempt was a hand editor in the browser: drag a frame, pick an aspect, adjust brightness, contrast and a
tone curve, and see the result on black. Edits are stored as parameters and applied to the untouched original, so
nothing is lost by trying. The same notes record that building the editor first would have saved three rounds, and the
team took a standing rule from it: once a person has corrected a machine twice on a matter of taste, the next step is a
screen for that person, never another pass.

## The editor

The editor is a step of the engine here: `python3 -m photocuration edit` serves it on this machine only, at
`http://127.0.0.1:8771/crop/`, over the demo's own output in `out/`. The first page shows every gallery photo on one
contact sheet. A click opens a photo with a crop frame to drag and resize, aspect presets, quarter turns, brightness,
contrast and a curves editor, and the result previewed on black.

The reason for working by hand is in that day's records: three passes of machine framing misread a white ring on white
and counted the holding fingers as the piece. The editor's header, written on November 23, gives it in one line:

> The last 20% is a person's eye.

Nothing the editor does is destructive. An edit is stored as parameters (the crop box, the turn and the tone settings)
in `out/crop/edits.json`, and every save applies them again to the untouched original, never to an earlier result. The
page turns the sliders and the curve into a 256-step tone table and previews with it; the server applies that same
table, so the saved file is the one the person saw. Reset removes the edit and its result. Two tests hold those
promises: one fails if a save writes the original or stacks on an earlier edit, and one fails if the saved image departs
from the previewed table. The code is `src/photocuration/archive/cropper.py`, with its security model written at the top.

## What "silver" meant

Claude's notes on the photographs became the first drafts of each piece's title and materials. Five of those titles
called platinum and white-gold pieces silver, because the note had used "silver" to describe a colour. The project's
log puts it in one line:

> Claude's photo notes describe; they don't assay.

From then on, Heather's own filename outranked Claude's note in titles and materials. Where both were silent, the
materials were published as best guesses for her to correct, and her edit wins over the next rebuild.

## 228 pieces

On November 23, 228 pieces were published to her new portfolio across four category pages, every photograph linked to
its piece and every piece ending with its metals and stones. The site went live on November 28 at
[heather-reilly.com](https://heather-reilly.com).

## Measuring the model against the person

The removal log turned seven weeks of work into a labelled set: every photograph Claude placed in a gallery, and
whether a person kept it. `evals/` holds the harness that scores a model's picks against those labels, with the bar it
must clear written in code and the model ID and the prompt's SHA-256 on every score row.

Photographs of customers' hands, of pieces held in a hand, of Heather at her bench and of her family never enter this
repo or its numbers. They are left out for the sake of the people in them: 553 photographs by their category, and 35
more taken out when two of the team's AI agents, Pete and then Orly on a second look, checked every photograph before
it shipped. Those showed a hand or a person in the frame, a cufflink worn on a shirt cuff, a name, a phone number or a
private paper, and one was a trade-show case nobody could confirm as her work. The 267 trinkets, built but never
reviewed, have no label and are left out too. That leaves a public set of **504** photographs that Claude placed in a
gallery. As run, the person kept 188 of them, a precision of **0.373**: fewer than two in five of Claude's picks survived.

The same task then ran again through the API on `claude-sonnet-5-5`, twice, so the change could be measured rather
than assumed. The first prompt was a plain description of the job. The second added a rubric written from the
removals themselves: what the person had taken out, and why.

| Run | Prompt | Precision | Removals caught |
|---|---|---|---|
| As run | the original tagging | 0.373 (188 of 504) | none: all 504 were its picks |
| Rerun v1 | plain | 0.363 | 26 of 316 |
| Rerun v2 | rubric from the removals | 0.648 | 254 of 316 (0.804) |
| Rerun v2, held-out half | rubric from the removals | 0.622 | 0.812 |

The plain prompt did no better than the original pass. The gain came from writing down what the person removed.
Because the rubric was written from half the labels, the held-out half is the fair number, and on it the model's
agreement with the person is **0.723** against a bar of 0.70. The reruns were first scored on 539 photographs, before
the last 35 came out, and there the same half scored 0.698 and missed the bar by 0.002. The model's answers did not
change between the two; the set did. Read it as at the bar, not over it. `evals/jewelry/baseline.md` gives both
tables. Every API call in the measurement, the two reruns and two small checks, cost about **USD 2.70** in all.

What these numbers cannot tell you:

- The rubric was counted on half the labels, so only the other half tests it. The rubric prompt also gives the model
  each photograph's original pixel size, which the plain prompt never saw.
- Each prompt ran once; a second run of the same prompt would move the numbers by an amount nobody has measured yet.
- One person did all the reviewing, so the labels are one person's taste.
- Only removals were labelled. Nothing records a photograph the person would have added.
- The scoring judges each photograph alone, and some of what the person removed was redundancy: a good photo of a
  ring already shown three times. Per-photo scoring cannot see that.

`python3 -m photocuration eval score` re-scores the recorded runs with no API key, and `eval run` reruns the picks on
the published photographs in `demo/heather/eval/`, so anyone with an API key can check these numbers or try a better
prompt against the same labels.

## What came into this repo

The tools from this archive are the engine here, with every gallery name and path moved into one config file: the
SHA-256 ingest, the near-repeat groups, the sharpness tiers, the contact sheets and the step that records the model's
answers, the review page and its removal log, the crop editor and the upscale check. Each file's header names its source,
a script in `heather-reilly/`. The demo set in `demo/heather/` is photographs of her pieces: the 504 the measurement
scores, kept and removed alike, and old copies beside the originals they came from.
