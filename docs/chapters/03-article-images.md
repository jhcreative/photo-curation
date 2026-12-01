# Chapter 3: images for an article

*For the editor who needs a picture of every ingredient and can only publish what the law allows.*

In September 2026, the team rewrote the ingredient pages for Rockstar Blends' skincare line: one card for each plant in
the formulas, and each card needed a photograph. Most of what Wikimedia Commons offers comes with conditions a product
page cannot meet. The team set out to find a real photograph of each plant that anyone may use for anything, and to
prove it was the right plant.

Eighteen photographs were found, all public domain or CC0, and sixteen of them went onto the pages as cards. Three of
the first picks were the wrong species, and all three were caught before anything was published. This chapter is how.

The search is in this repo at `src/photocuration/commons/`, lifted from `rockstar-blends/scripts/botanical-sourcing/`,
with tests in `tests/test_commons.py`. The eighteen thumbnails are in `demo/commons/`, each with its credit in
`demo/commons/SOURCES.tsv`; the three wrong first picks, and why each was wrong, are in
`demo/commons/WRONG-FIRST-PICKS.tsv`.

```bash
python3 -m photocuration commons "Cannabis sativa Köhler" --binomial "Cannabis sativa"
```

## Three rules before a photograph counts

The licence comes first. The sourcing README, `rockstar-blends/scripts/botanical-sourcing/README.md`, gives the rule
and the reason:

> **Licence — public domain or CC0 only.** About 37% of Commons results qualify. CC BY-SA
> would put a share-alike obligation on a commercial product page; CC BY needs visible
> attribution the design has nowhere to put. Neither is a decision to make silently, so
> neither is accepted automatically. Widening is John's call, not the script's.

Then the plant's identity, because Commons search ranks loosely and a picture of the wrong plant on an ingredient page
is a factual error:

> **Identity — a candidate must carry its own genus or common name** in the filename,
> categories or description, and `evidence.py` records the matched text so a human can
> check it on the card. Commons search ranks loosely: a query for hemp fibre returned a Rio
> de Janeiro cable car, `Helichrysum italicum` returned *Anaphalis margaritacea* (wrong
> genus), and "copaiba" returned a plate from a 1900s atlas of skin disease showing a
> copaiba drug eruption. Three of the original eighteen thumbnails were the wrong plant;
> this turns that check from a hope into a filter.

The third rule is fitness for the slot: no file used twice for one plant, no upload whose own filename doubts its
identification, no photographs of signboards about the plant, and, for hemp, nothing seed-derived, since hemp seed oil
is a different material from hemp extract.

## The three that were wrong

The copy document of the same day, `rockstar-blends/docs/copy/ingredients-revision-2026-09-21.md`, names the three
first picks that failed:

> three first picks were the wrong plant: a cativo tree, *Helichrysum foetidum*, a climbing ylang — replaced

The launch story, `rockstar-blends/docs/stories/RSB-CONTENT-01-launch-content-pass.md`, records the cards that went
live:

> **Sixteen plant photos** from Wikimedia Commons, all PD/CC0, chosen against the binomial (three wrong-species
> first picks caught and replaced), square-cropped, uploaded as `botanical-<plant>`; provenance
> `docs/botanicals/thumbnails/manifest.json` + files.

The sixteen are the cards on the pages. The manifest behind them lists eighteen photographs, nine public domain and
nine CC0, and every source agrees on the three.

## Walking categories instead of searching text

Text search kept missing good photographs, so the team switched to walking Commons' own categories, where files are
already sorted by species. The header of
`rockstar-blends/scripts/botanical-sourcing/cat_walk.py` counts what the switch found:

```text
sea buckthorn   keyword ~4 free candidates   ->  category walk 176
copaiba         keyword 0 material shots     ->  category walk 2 (both usable)
copaiba plates  keyword 1                    ->  category walk 11, incl. Riou 1865 and
                                                 a Brazilian manuscript sheet
```

Categories have their own traps, and the same header lists the ones caught:

> Five species traps have already been caught this way
> (Anaphalis under helichrysum, Koehler's B. sacra under serrata, Flora Batava's
> H. arenarium under italicum, Le Moyne's spike lavender, an AI argan under jojoba).

## The botanical plates

The same search found old botanical illustrations, public domain by age, for 17 of the 18 plants
(`rockstar-blends/docs/botanicals/plates-public-domain.json`): three for most, one each for *Boswellia serrata* and
*Helichrysum italicum*, and none for jojoba. The README explains the gap:

> Two plants are genuinely thin under a PD/CC0-only rule — *Helichrysum italicum* and
> *Simmondsia chinensis*. Jojoba is a 20th-century commercial crop rather than a plant of
> the European medicinal canon, which is also why it is the one of eighteen with no
> botanical plate. Fixing that needs a decision (accept fewer candidates, widen the licence
> and carry attribution, or commission the shot), not a better query.

## What this repo keeps

The licence rule and the identity check are code here, and the tests hold them: a licence other than public domain or
CC0 is rejected, a candidate without its plant's own name is dropped, and every survivor carries its licence, author,
credit line and source page, with no alt text written for it. Only plant photographs and botanical plates appear in
this chapter; no other imagery from the same client is used or cited.
