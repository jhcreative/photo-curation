# Chapter 2 facts: the event gallery

The record behind chapter 2. Every number below is quoted from one file, the round report, and nothing here is
rounded or restated:

`rockstar-photos/docs/reports/2026-10-25-round-1/round-1.md` (Anne, 2026-10-25; "Sources for every
figure (counted 2026-10-25, read-only)" is the comment at its head). One line comes from the pass 2 plan,
`rockstar-photos/docs/plans/2026-10-24-pass-2-frame.md`, and is marked where it is used.

No photos and no attendee names appear in this chapter or in this repo.

## The run

One real event, one request, four passes from October 21 to 24, 2026. The words step's gates are in this repo at
`src/photocuration/words/` (lifted from `rockstar-photos/rockstarphotos/words.py`), with planted-defect tests in
`tests/test_words.py`.

## The numbers

| Fact | As the record has it |
|---|---|
| Picked | `162 \| Picked \| 122 on Sat 9/19, 40 on Sun 9/20` |
| Survived the cull | `78 \| Kept by the cull \| 72 near-repeats and 12 blurry pruned` |
| Restored by a person | `1 \| Restored \| by John, from Pruned` |
| Final | `19 \| Final \| John dropped 60` |
| Colour, kept as taken | `13 \| As taken \| his colour pick` |
| Colour, warmer | `8 \| Warmer \| his colour pick` |
| Colour, our recommendation | `6 \| Recommended \| our suggestion` |
| Crops accepted unchanged | `0 \| As suggested \| crops accepted unchanged` (of `19 / 19 \| Framed \| 17 at 4:5, 1 at 1:1, 1 Free`) |
| Words, first-attempt passes | `Drafting \| About 60–70 s per draft. Three drafts on 2026-10-24; each passed the code checks on its first attempt.` |
| Publish checks | `Checks \| 12 of 12 passed: status draft, read-back of every block, title, meta, gallery and media, anonymous 404 through Cloudflare on the page and its API, slug absent from the sitemap and the blog listing.` |

Checked against the file on 2026-12-01: 162, 78, 1, 19, 13, 8, 6, 0 of 19, 3 of 3 and 12 of 12 all match.

**One thing to state, not smooth over.** The colour picks add to 27, not 19. They were counted before the final
cut, over the set pass 1 exported. The pass 2 plan says so: "The first real run (Cannadelic, St. Pete,
2026-09-19/20; 162 picked, 28 saved) was measured by `eval.jsonl`: John kept the photo as taken 13 times, warmer 8,
our recommendation 6, the 4:5 crop 0 times, and tuned none." (`docs/plans/2026-10-24-pass-2-frame.md`). The round
report shows them beside the 19 without that note. Any use of them says "of the 27 he chose in pass 1", not "of 19".

## Where the person overrode the model

Quoted whole from the report's Lessons Learned (ST-10: no quote is edited).

**The narrative described the pictures** (2026-10-24)

> Where we failed | The first narrative described what was in the photos: canopy text, banners, a rainbow.
>
> Our fix | Write about the event: the client's history with it, the organizers and their mission, the listing, the press. Now in event-reels step 8f and the words prompt.

> "the narrative should be about the event not describing the pictures … descriptions of what's in the photos belong in ALT tags not human presentable text"
>
> — **John** · 2026-10-24

**Sentences that speak for someone** (2026-10-24)

> Where we failed | Drafts said what Heather talked about and what these gatherings mean to her. Nobody had a source for either.
>
> Our fix | Cut, not softened; a words check now catches them (`fa8a7fe`). Still open: two remain in the production draft (What's Next).

**Our recommendations lost to John's eye** (2026-10-24)

> Where we failed | John kept the photo as taken 13 times to our recommendation's 6. He accepted 0 of 19 suggested crops as-is and tuned none.
>
> Our fix | Original and Free now start on the whole photo. Retune colour and crop suggestions from `eval.jsonl` in round 2.

**Two names for one event** (2026-10-24)

> Where we failed | The event went by its official listing name, "Cannadelic Block Party & Night Market", and a colloquial one, "Street Fair".
>
> Our fix | Confirm the listing's name before drafting. John chose the official name; the text spells it with "and", since "&" is checked.

## What changed in the lift

- In the original, a sentence that speaks for someone was shown to the reviewer as a warning, and two such
  sentences reached the production draft (the lesson above). Here it fails the draft by default.
- In the original, "never describe the photos" lived in the prompt only. Here a check also catches the phrases
  that do it ("the photos show", "pictured", "in this photo").
- The one named person in the original becomes a config list of the people who said yes to being named
  (`Rules.people`); nobody is named in the code.
