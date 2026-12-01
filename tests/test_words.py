"""The words gates: a clean draft passes, and each planted defect is caught by the gate that guards against it.

The cases follow the gates lifted from `rockstar-photos/tests/test_gallery.py` (the pass 3 words tests), on a made-up
event with one made-up consenting person.
"""

import json
import re

import pytest

from photocuration.words import Rules, check, draft, link_rules, prompt, text_rules, warnings

RULES = Rules.from_config({"people": [{"name": "Ada Example", "aliases": ["Ada", "the organizer"]}]})
FACTS = {"sources": [{"url": "https://example.org/listing"}], "our_posts": [{"url": "https://example.com/blog/last-year"}]}
TAGGED = {1: ["Ada Example"], 2: [], 3: []}


def clean():
    def photo(i):
        who = "Ada Example hands a paper map to a visitor" if i == 1 else "A visitor holds a small paper lantern"
        return {
            "n": i,
            "alt": f"{who} beside a stall of hanging lanterns at dusk, frame {i}.",
            "title": f"At the stall, moment {i}",
            "caption": f"The Harbour Night Market in Portsmouth on a Saturday in June, moment {i}.",
        }

    para = "The market ran from late afternoon into the night with stalls, food and two stages of music. " * 12
    narrative = "\n\n".join(f"## {q}?\n\n{para}" for q in ("What is the market", "Who puts it on", "How did it begin"))
    narrative += "\n\nThe [listing](https://example.org/listing) has the dates, and [last year](https://example.com/blog/last-year) too."
    return {
        "page": {
            "title": "Harbour Night Market | Portsmouth | June 6, 2026",
            "meta_description": "A Saturday at the Harbour Night Market in Portsmouth: the stalls, the music and the evening.",
            "summary": "We spent Saturday at the Harbour Night Market, which Ada Example has run since 2019.",
            "narrative": narrative,
            "slug": "harbour-night-market-june-6-2026",
            "seo_primary": "Harbour Night Market",
            "seo_secondary": "Portsmouth events; night market; summer market",
            "seo_questions": "What is the Harbour Night Market?\nWho runs it?",
        },
        "social": {"carousel_caption": "A Saturday at the Harbour Night Market.", "hashtags": ["#NightMarket", "#Portsmouth"]},
        "photos": [photo(i) for i in (1, 2, 3)],
    }


def errs_of(d, tagged=TAGGED):
    return " | ".join(check(d, tagged, RULES, FACTS))


def test_a_clean_draft_passes():
    assert check(clean(), TAGGED, RULES, FACTS) == []


def plant(path, value):
    def go(d):
        *head, last = path
        node = d
        for k in head:
            node = node[k]
        node[last] = value(node[last]) if callable(value) else value

    return go


NARR = ("page", "narrative")
DEFECTS = [
    # a person named where nobody tagged them: by name, by alias, in a hashtag, on the page when tagged nowhere
    ("untagged name", plant(("photos", 1, "alt"), "Ada Example holds a lantern at a stall."), {}, "photo 2 alt names Ada Example"),
    ("untagged alias", plant(("photos", 2, "caption"), "The organizer at the market in June."), {}, "photo 3 caption names Ada Example"),
    ("hashtag", plant(("social", "hashtags"), ["#MarketOrganizer"]), {1: [], 2: [], 3: []}, "hashtag names Ada Example"),
    ("hyphenated", plant(("page", "summary"), lambda s: s.replace("Ada Example", "Ada-Example")), {}, "the name is Ada Example"),
    ("full name never", plant(("page", "summary"), "We spent Saturday at the Harbour Night Market."), {}, "must name Ada Example in full"),
    ("not consenting", lambda d: None, {1: ["Bea Stranger"], 2: [], 3: []}, "not in the consenting names"),
    # the alt says what is seen
    ("alt too long", plant(("photos", 1, "alt"), "A stall of lanterns " + "x" * 200), {}, "alt is 220 characters, over 200"),
    ("alt credit", plant(("photos", 1, "alt"), "Photo by the market: lanterns at dusk."), {}, "the alt carries credit"),
    ("alt copyright", plant(("photos", 2, "alt"), "© 2026 lanterns at dusk."), {}, "the alt carries credit"),
    # about the event, never the photos
    ("narrative describes", plant(NARR, lambda s: s + "\n\nThe photos show a rainbow over the stage."), {}, "describes the photos"),
    ("caption pictured", plant(("photos", 1, "caption"), "Pictured: the lantern stall in June."), {}, "describes the photos"),
    ("carousel in this photo", plant(("social", "carousel_caption"), "In this photo, the stalls at dusk."), {}, "describes the photos"),
    # no sentence speaks for a person
    ("talked about", plant(("page", "summary"), lambda s: s + " She talked about the old harbour."), {}, "speaks for someone"),
    ("for a person", plant(NARR, lambda s: s + "\n\nFor Ada, these gatherings are family."), {}, "speaks for someone"),
    ("felt", plant(("photos", 1, "caption"), "Ada Example felt at home at the June market."), {}, "speaks for someone"),
    # links only to supplied URLs; the carousel never links; nobody quoted
    ("invented link", plant(NARR, lambda s: s + " See [this](https://made-up.example/page)."), {}, "not in the supplied sources"),
    ("http link", plant(NARR, lambda s: s + " See [this](http://example.org/listing)."), {}, "not an https address"),
    ("carousel link", plant(("social", "carousel_caption"), "More at https://example.org/listing"), {}, "carousel caption carries a link"),
    ("quotation", plant(NARR, lambda s: s + "\n\nShe said “we love it”."), {}, "quotation mark"),
    # the narrative format
    ("too short", plant(NARR, "## Too short?\n\nA market."), {}, "words, must be 380 to 650"),
    ("headings", plant(NARR, lambda s: s.replace("market?", "market")), {}, "headings phrased as questions"),
    # the house voice
    ("claims", plant(("photos", 1, "caption"), "A healing evening at the market."), {}, "'healing' is a claims word"),
    ("candour", plant(("page", "summary"), lambda s: s + " Honestly, a good night."), {}, "'Honestly' is a candour signal"),
    ("first person", plant(("social", "carousel_caption"), "My favourite night market."), {}, "'My' is first person"),
    ("ampersand", plant(("photos", 1, "title"), "Salt & sage at the stall"), {}, "'&'"),
    # the set as a whole
    ("same title", plant(("photos", 2, "title"), "At the stall, moment 1"), {}, "the same title"),
    ("slug", plant(("page", "slug"), "Harbour Night Market"), {}, "must be lowercase words joined by hyphens"),
    ("numbering", lambda d: d["photos"].pop(), {}, "photos must be numbered"),
    ("empty field", plant(("photos", 1, "title"), ""), {}, "title is empty"),
]


@pytest.mark.parametrize("name,defect,tagged,want", DEFECTS, ids=[x[0] for x in DEFECTS])
def test_each_planted_defect_is_caught(name, defect, tagged, want):
    d = clean()
    defect(d)
    got = errs_of(d, {**TAGGED, **tagged} if tagged else TAGGED)
    assert want in got, f"{name}: {want!r} not in {got!r}"


def test_the_alt_never_repeats_the_caption():
    d = clean()
    d["photos"][1]["alt"] = d["photos"][1]["caption"]
    assert "the alt repeats the caption" in errs_of(d)


def test_what_is_allowed_stays_allowed():
    assert not text_rules("photo 1 alt", "A banner reads Bath & Body.", RULES)  # an alt reads a sign as it is
    assert not text_rules("c", "A sweet treat off I-275, Saturday.", RULES)  # a noun treat and a highway
    assert not text_rules("c", "The gallery below is from the evening.", RULES)  # pointing at the gallery is fine
    assert not text_rules("photo 1 caption", "Ada at the June market.", RULES, ["Ada Example"])  # tagged here
    assert warnings("It treats skin!") == ["'treats' reads as a claim if it is a verb", "'!' an exclamation mark"]


def test_speaks_for_can_be_a_warning_where_a_house_chooses():
    lenient = Rules(people=RULES.people, speaks_for_blocks=False)
    assert not text_rules("page summary", "She talked about the harbour.", lenient)


def test_links_match_however_written():
    ok = {"narrative": "The [listing](https://example.org/listing/#dates).", "summary": ""}
    assert link_rules(ok, {"carousel_caption": ""}, FACTS) == []


def asker(*replies):
    calls = []

    def ask(retry):
        calls.append(retry)
        return replies[min(len(calls), len(replies)) - 1]

    return ask, calls


def test_one_retry_told_what_failed_then_stored():
    bad = clean()
    bad["photos"][0]["caption"] = "Pictured: Ada at the stall."
    ask, calls = asker(json.dumps(bad), json.dumps(clean()))
    d, errs, sends = draft(ask, TAGGED, RULES, FACTS)
    assert errs == [] and d == clean()
    assert [s["outcome"] for s in sends] == ["failed checks", "ok"]
    assert calls[0] is None and "describes the photos" in calls[1][1]  # the retry says exactly what failed


def test_two_failures_store_nothing():
    bad = clean()
    bad["page"]["slug"] = "Not A Slug"
    ask, calls = asker(json.dumps(bad))
    d, errs, sends = draft(ask, TAGGED, RULES, FACTS)
    assert d is None and errs and len(calls) == 2 and len(sends) == 2  # one retry, then stop


def test_a_malformed_reply_stores_nothing():
    ask, _ = asker("not json")
    with pytest.raises(ValueError):
        draft(ask, TAGGED, RULES, FACTS)


def test_the_prompt_names_only_the_consenting():
    s = prompt.system("A Night Market Collective", RULES)
    assert "Ada Example (also Ada, the organizer)" in s and "{" not in s
    assert "nobody has consented" in prompt.system("X", Rules())


def test_no_brand_or_person_in_the_code():
    import pathlib

    import photocuration.words as w

    src = " ".join(p.read_text().lower() for p in pathlib.Path(w.__file__).parent.glob("*.py"))
    body = re.sub(r"rockstar-photos/\S*", "", src)  # the provenance lines name the original, as they must
    for word in ("heather", "hiemstra", "rockstar", "cannadelic", "/users/"):
        assert word not in body, word

