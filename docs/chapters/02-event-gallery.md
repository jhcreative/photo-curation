# Chapter 2: the event gallery

*For the event business with a day's shots, a post due and no time to write either.*

In September 2026, Rockstar Blends spent two days at the Cannadelic Block Party and Night Market in St. Petersburg,
Florida. One month later, John's request that turned the photographs from those two days into a gallery was one plain
sentence:

> "Make a gallery from all the Cannadelic event pictures from the September date"

What came back four passes later, between October 21 and 24, was a curated, framed, described and credited gallery, a
draft post on the client's site and a social carousel. The vision model drafted the words, code checked every draft, and
a person chose, framed and approved every photograph. The interesting part of the record is where the person and the
model disagreed, and the team's round report keeps every one of those moments.

Every number and quote below comes from that report,
`rockstar-photos/docs/reports/2026-10-25-round-1/round-1.md`, except one figure from the pass 2 plan,
`rockstar-photos/docs/plans/2026-10-24-pass-2-frame.md`, marked where it appears. No photograph and no attendee's name
appears in this chapter or in this repo.

## From 162 to 19

The pick gathered **162** photographs, 122 from Saturday and 40 from Sunday. The cull pruned 72 near-repeats and 12
blurry frames, which left **78**. John restored one photograph the cull had pruned, then dropped 60 more by eye, and the
gallery came to **19**.

Every one of the 19 was framed: 17 at 4:5, one square and one in a free crop. The system suggested a crop for each.
John accepted **none of the 19 as suggested**. Colour was counted earlier, in the pass 2 plan, before the final
cut: of the 27 he chose in pass 1, he kept the photograph as taken 13 times, chose the warmer version 8 times and
took the team's recommendation 6 times.

The words went better. Each draft took about a minute, and all three drafts of October 24 passed the code checks on the
first attempt. The publish step ran 12 checks, from the draft status and a read-back of every block to an anonymous
request through Cloudflare that had to return 404, so the post stayed hidden until it was approved, and all 12
passed.

## Where the person overrode the model

Four of the report's six lessons are quoted whole, as written, because they are the point of this chapter.

**The story described the pictures.** The first narrative read the photographs back to the reader instead of telling
the story of the event.

> **Where we failed** The first narrative described what was in the photos: canopy text, banners, a rainbow.
>
> **Our fix** Write about the event: the client's history with it, the organizers and their mission, the listing, the press. Now in event-reels step 8f and the words prompt.

> "the narrative should be about the event not describing the pictures … descriptions of what's in the photos belong in ALT tags not human presentable text"
>
> — **John** · 2026-10-24

**Sentences that spoke for someone.** The drafts put thoughts into the head of Heather, Rockstar Blends' founder, with
nothing to support them.

> **Where we failed** Drafts said what Heather talked about and what these gatherings mean to her. Nobody had a source for either.
>
> **Our fix** Cut, not softened; a words check now catches them (`fa8a7fe`). Still open: two remain in the production draft (What's Next).

**The person's eye beat the recommendations.** The colour figures in this lesson are the pass 1 counts above, over 27
photographs.

> **Where we failed** John kept the photo as taken 13 times to our recommendation's 6. He accepted 0 of 19 suggested crops as-is and tuned none.
>
> **Our fix** Original and Free now start on the whole photo. Retune colour and crop suggestions from `eval.jsonl` in round 2.

**One event, two names.** The model could not know which name was right; a person had to choose.

> **Where we failed** The event went by its official listing name, "Cannadelic Block Party & Night Market", and a colloquial one, "Street Fair".
>
> **Our fix** Confirm the listing's name before drafting. John chose the official name; the text spells it with "and", since "&" is checked.

## What this repo does with those lessons

The words step is in `src/photocuration/words/`, lifted from `rockstar-photos/rockstarphotos/words.py`, with tests in
`tests/test_words.py` that plant each defect and check that the gate guarding it catches it. Three things changed in
the lift, each because of a lesson above:

- In the original, a sentence that speaks for someone was shown to the reviewer as a warning, and two such sentences
  reached the production draft. Here it fails the draft by default.
- In the original, "never describe the photos" lived in the prompt only. Here a check also catches the phrases that
  do it: "the photos show", "pictured", "in this photo".
- The one named person in the original becomes a config list of the people who agreed to be named (`Rules.people`),
  and nobody is named in the code.

The colour and crop counts are where round 2 is set to begin. Every choice the person made is kept in `eval.jsonl`, and
the next colour and crop suggestions will be retuned to match it.
