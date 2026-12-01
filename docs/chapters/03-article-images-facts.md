# Chapter 3 facts: images for an article

The record behind chapter 3: public-domain plant photos and botanical plates for a skincare maker's ingredient
pages, found through the Wikimedia Commons API and checked for licence and species. Plant images only. Each fact
is quoted with the file it comes from (ST-10: no quote is edited).

The search is in this repo at `src/photocuration/commons/` (lifted from
`rockstar-blends/scripts/botanical-sourcing/`), with tests in `tests/test_commons.py`:
`python3 -m photocuration commons "Cannabis sativa Köhler" --binomial "Cannabis sativa"`.

## The result: sixteen picked, three wrong species caught

From `rockstar-blends/docs/stories/RSB-CONTENT-01-launch-content-pass.md`, row 39 (2026-09-21):

> **Sixteen plant photos** from Wikimedia Commons, all PD/CC0, chosen against the binomial (three wrong-species
> first picks caught and replaced), square-cropped, uploaded as `botanical-<plant>`; provenance
> `docs/botanicals/thumbnails/manifest.json` + files.

**Sixteen or eighteen: say which.** The story's sixteen is the cards on the pages. The set it points to has
eighteen: `docs/botanicals/thumbnails/manifest.json` lists 18 photographs (9 public domain, 9 CC0, counted
2026-12-01), the README says "Three of the original eighteen thumbnails were the wrong plant", and the copy
document of the same day says "Eighteen photographs from Wikimedia Commons, every one **public domain or CC0**"
(`rockstar-blends/docs/copy/ingredients-revision-2026-09-21.md`). The three is the same in every
source. Chapter 3 should say "eighteen found, sixteen on the pages" or quote one source by name.

The three wrong first picks, named in that copy document:

> three first picks were the wrong plant: a cativo tree, *Helichrysum foetidum*, a climbing ylang — replaced

## The three rules

From `rockstar-blends/scripts/botanical-sourcing/README.md`:

> **Licence — public domain or CC0 only.** About 37% of Commons results qualify. CC BY-SA
> would put a share-alike obligation on a commercial product page; CC BY needs visible
> attribution the design has nowhere to put. Neither is a decision to make silently, so
> neither is accepted automatically. Widening is John's call, not the script's.

> **Identity — a candidate must carry its own genus or common name** in the filename,
> categories or description, and `evidence.py` records the matched text so a human can
> check it on the card. Commons search ranks loosely: a query for hemp fibre returned a Rio
> de Janeiro cable car, `Helichrysum italicum` returned *Anaphalis margaritacea* (wrong
> genus), and "copaiba" returned a plate from a 1900s atlas of skin disease showing a
> copaiba drug eruption. Three of the original eighteen thumbnails were the wrong plant;
> this turns that check from a hope into a filter.

The fitness rule (no file in two slots, no upload that doubts its own identification, no signboards about the plant,
nothing seed-derived for hemp) is in the same README.

## The species traps the category walk caught

From the header of `rockstar-blends/scripts/botanical-sourcing/cat_walk.py`:

> Five species traps have already been caught this way
> (Anaphalis under helichrysum, Koehler's B. sacra under serrata, Flora Batava's
> H. arenarium under italicum, Le Moyne's spike lavender, an AI argan under jojoba).

and why walking categories beat searching text:

> sea buckthorn   keyword ~4 free candidates   ->  category walk 176
> copaiba         keyword 0 material shots     ->  category walk 2 (both usable)
> copaiba plates  keyword 1                    ->  category walk 11, incl. Riou 1865 and
>                                                  a Brazilian manuscript sheet

## The plates

`rockstar-blends/docs/botanicals/plates-public-domain.json` (the output of `plates.py`, counted
2026-12-01): a public-domain plate found for 17 of the 18 plants, three for most, one each for *Boswellia serrata*
and *Helichrysum italicum*, none for *Simmondsia chinensis*. The README gives the reason:

> Two plants are genuinely thin under a PD/CC0-only rule — *Helichrysum italicum* and
> *Simmondsia chinensis*. Jojoba is a 20th-century commercial crop rather than a plant of
> the European medicinal canon, which is also why it is the one of eighteen with no
> botanical plate. Fixing that needs a decision (accept fewer candidates, widen the licence
> and carry attribution, or commission the shot), not a better query.

## Out of scope

Only plant photographs and botanical plates. No other article imagery from the same client is used or cited here.
