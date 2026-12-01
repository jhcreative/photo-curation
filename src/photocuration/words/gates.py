"""The words gates: the rules a prompt can't guarantee, checked in code before a model's draft is stored.

Lifted from `rockstar-photos/rockstarphotos/words.py` (text_rules, page_rules, narrative_rules, link_rules, check),
generalized: no brand and no person is named in code. Who may be named comes from `Rules.people`, a config list of the
people who said yes; a person is named only on the photos someone tagged them in.

A model drafts, for an event gallery: per photo an alt, a title and a caption; one page (summary, an about-the-event
narrative and its SEO notes); one carousel caption and its hashtags. These gates hold each piece to its job:

- the alt says what is seen, at most 200 characters, never credit or "photo of", never the caption repeated;
- the narrative, summary, captions and carousel are about the event and never describe the photos;
- no sentence speaks for a person (what they talked about, felt or meant);
- a person is named only where they were tagged, and named in full once on the page when tagged at all;
- links go only to URLs the facts supplied; the carousel carries none; no quotation marks without a transcript;
- the house voice: no claims words, no candour signals, no first person, "and" not "&".

Two changes from the original, both stated so nobody mistakes them for the record:
- The original reported a sentence that speaks for someone as a warning for the reviewer; two such sentences reached
  its production draft. Here it fails the draft (`Rules.speaks_for_blocks`, on by default).
- The original kept "never describe the photos" in the prompt only. Here it is also a check on the phrases that
  describe photos ("the photos show", "pictured", "in this photo").
"""

import re
from dataclasses import dataclass
from itertools import pairwise

FIELDS = ("alt", "title", "caption")
LIMITS = {"alt": 200, "title": 80, "caption": 300}
PAGE_LIMITS = {
    "title": 90,
    "meta_description": 155,
    "summary": 400,
    "narrative": 5000,
    "slug": 80,
    "seo_primary": 80,
    "seo_secondary": 400,
    "seo_questions": 900,
}
NARRATIVE_WORDS = (380, 650)
CAROUSEL_LIMIT = 1500

CLAIMS = re.compile(
    r"\b(treated|treating|cures?|cured|curing|prevents?|prevented|preventing|heals?|healed|healing|clinically proven)\b",
    re.IGNORECASE,
)
CANDOUR = re.compile(r"\bhonestly\b|\bto be honest\b|\bfrankly\b", re.IGNORECASE)
FIRST_PERSON = re.compile(r"\bI\b(?![-\u2010])|\bI'm\b|\bI've\b|(?i:\bmy\b|\bme\b)")  # not I-275
# a sentence that says what someone talked about, felt or meant; nobody has a source for it
SPEAKS_FOR = re.compile(r"\b(?:talk(?:s|ed|ing)? about|felt|feels|meant|means to (?:him|her|them))\b", re.IGNORECASE)
# text read next to the picture that describes the picture; the alt does that
DESCRIBES_PHOTOS = re.compile(
    r"\b(?:photos?|pictures?|images?|shots?|frames?)\s+(?:shows?|showing|captures?d?|capturing|depicts?|depicting|features?d?)\b"
    r"|\b(?:in|from)\s+(?:this|these|the)\s+(?:photos?|pictures?|images?|shots?)\b"
    r"|\bpictured\b|\bcan be seen\b|\byou(?:'ll| can| will)? see\b|\bwe see\b",
    re.IGNORECASE,
)
SOFT = (
    (re.compile(r"\btreats?\b", re.IGNORECASE), "reads as a claim if it is a verb"),
    (re.compile(r"!"), "an exclamation mark"),
)
LINK = re.compile(r"\]\(([^)\s]+)\)|(?<!\]\()(?<!\w)(https?://[^\s)]+)")


@dataclass(frozen=True)
class Person:
    """someone who said yes to being named; `name` is how the page names them in full, exactly so"""

    name: str
    aliases: tuple = ()  # other ways the text may name them: a first name, "the organizer"


@dataclass(frozen=True)
class Rules:
    people: tuple = ()  # the consenting names; nobody else is named, and they only where tagged
    speaks_for_blocks: bool = True

    @classmethod
    def from_config(cls, cfg):
        """{"people": [{"name": "Ada Example", "aliases": ["Ada", "the organizer"]}], "speaks_for_blocks": true}"""
        people = tuple(Person(p["name"], tuple(p.get("aliases", ()))) for p in cfg.get("people", ()))
        return cls(people=people, speaks_for_blocks=cfg.get("speaks_for_blocks", True))

    def person(self, name):
        return next((p for p in self.people if p.name == name), None)


def _naming(person, hashtag=False):
    """what names a person: each part of the full name (a proper noun, so case kept) and each alias (any case).
    A hashtag runs words together (#BrandFounder), so there a part or alias is found anywhere."""
    parts = [w for w in person.name.split() if len(w) >= 3]
    if hashtag:
        tags = [re.sub(r"^(?:the|a|an)\s+", "", a, flags=re.IGNORECASE).replace(" ", "") for a in person.aliases]
        return re.compile("|".join(re.escape(x) for x in [*parts, *tags]), re.IGNORECASE)
    rx = [rf"\b{re.escape(w)}\b" for w in parts] + [rf"(?i:\b{re.escape(a)}\b)" for a in person.aliases]
    return re.compile("|".join(rx))


def _hyphenated(person):
    """the full name with a hyphen between two of its parts, which is a different name"""
    parts = person.name.split()
    pairs = [rf"{re.escape(a)}\s*[-\u2010-\u2014]\s*{re.escape(b)}" for a, b in pairwise(parts)]
    return re.compile("|".join(pairs), re.IGNORECASE) if pairs else None


def text_rules(where, v, rules, named_ok=()):
    """the word rules for one piece of text, a draft's or a person's edit; `named_ok` = who may be named here"""
    errs = []
    hashtag = where.endswith("hashtag")
    for p in rules.people:
        m = _naming(p, hashtag).search(v)
        if m and p.name not in named_ok:
            errs.append(f"{where} names {p.name} ('{m.group(0)}'), but nobody tagged them here")
        h = _hyphenated(p)
        if h and h.search(v):
            errs.append(f"{where}: '{h.search(v).group(0)}': the name is {p.name}, exactly so")
    if "&" in v and not where.endswith("alt"):  # an alt may read a sign as it is
        errs.append(f"{where}: '&': the house writes 'and'")
    for rx, why in ((CLAIMS, "a claims word"), (CANDOUR, "a candour signal"), (FIRST_PERSON, "first person")):
        m = rx.search(v)
        if m:
            errs.append(f"{where}: '{m.group(0)}' is {why}")
    if not where.endswith(("alt", "hashtag", "slug")) and not where.startswith("page seo"):
        m = SPEAKS_FOR.search(v) or _speaks_for_person(rules).search(v)
        if m and rules.speaks_for_blocks:
            errs.append(f"{where}: '{m.group(0)}' speaks for someone; cut it unless a source says so")
    if where.endswith(("caption", "summary", "narrative", "carousel_caption")):
        m = DESCRIBES_PHOTOS.search(v)
        if m:
            errs.append(f"{where}: '{m.group(0)}' describes the photos; the alt does that, this text is about the event")
    return errs


def _speaks_for_person(rules):
    """'For Ada, these gatherings are…': a reason only Ada can give"""
    who = [re.escape(x) for p in rules.people for x in (p.name, *p.aliases, *p.name.split()[:1])]
    return re.compile(rf"\bfor (?:{'|'.join(who)}),", re.IGNORECASE) if who else re.compile(r"(?!x)x")


def warnings(v):
    """shown to the reviewer, not failed: a person decides"""
    return [f"'{m.group(0)}' {why}" for rx, why in SOFT for m in [rx.search(v)] if m]


def narrative_rules(page, social):
    """the event-narrative format: length, question headings, no quotation marks (no transcript, nobody quoted)"""
    errs = []
    prose = re.sub(r"\]\([^)]*\)", "]", page.get("narrative", ""))  # a link's target is not words a reader reads
    n = len(re.findall(r"[A-Za-z0-9'\u2019-]+", prose))
    if not NARRATIVE_WORDS[0] <= n <= NARRATIVE_WORDS[1]:
        errs.append(f"page narrative: {n} words, must be {NARRATIVE_WORDS[0]} to {NARRATIVE_WORDS[1]}")
    heads = re.findall(r"^## (.+)$", page.get("narrative", ""), re.MULTILINE)
    if not 3 <= len(heads) <= 5 or not all(h.strip().endswith("?") for h in heads):
        errs.append(f"page narrative: needs 3 to 5 '## ' headings phrased as questions; has {heads}")
    for where, v in (
        ("summary", page.get("summary", "")),
        ("narrative", page.get("narrative", "")),
        ("carousel", social.get("carousel_caption", "")),
    ):
        if re.search(r"[\"\u201c\u201d]", v):
            errs.append(f"{where}: a quotation mark; with no transcript nobody is quoted")
    if len(social.get("carousel_caption", "")) > CAROUSEL_LIMIT:
        errs.append(f"carousel caption over {CAROUSEL_LIMIT} characters")
    return errs


def norm_url(u):
    """the same page however it's written: no fragment, no trailing slash, no closing punctuation"""
    return u.rstrip(".,;:").split("#")[0].rstrip("/")


def link_rules(page, social, facts):
    """every link is https and points at a URL the facts supplied (sources, our_posts); the carousel carries none"""
    known = {norm_url(x["url"]) for x in facts.get("sources", []) + facts.get("our_posts", [])}
    errs = []
    for m in LINK.finditer(page.get("narrative", "") + " " + page.get("summary", "")):
        u = m.group(1) or m.group(2)
        if not u.startswith("https://"):
            errs.append(f"page links to {u}, which is not an https address")
        elif norm_url(u) not in known:
            errs.append(f"page links to {u}, which is not in the supplied sources")
    if LINK.search(social.get("carousel_caption", "")):
        errs.append("the carousel caption carries a link (social captions don't link)")
    return errs


def check(d, tagged, rules=None, facts=None):
    """a whole draft -> its problems (empty: fine).

    d: {"photos": [{"n", "alt", "title", "caption"}], "page": {...PAGE_LIMITS}, "social": {"carousel_caption", "hashtags"}}
    tagged: {n: [names a person tagged in photo n]}, one entry per photo in the set
    facts: {"sources": [{"url"}], "our_posts": [{"url"}]}, the only URLs the page may link to
    """
    rules = rules or Rules()
    errs = []
    by_n = {p["n"]: p for p in d["photos"]}
    if sorted(by_n) != sorted(tagged) or len(d["photos"]) != len(tagged):
        errs.append(f"photos must be numbered {sorted(tagged)}, one entry each; got {sorted(by_n)}")
    unknown = sorted({x for names in tagged.values() for x in names if not rules.person(x)})
    if unknown:
        errs.append(f"tagged but not in the consenting names: {unknown}")
    anywhere = sorted({x for names in tagged.values() for x in names})
    for n, names in sorted(tagged.items()):
        p = by_n.get(n)
        if not p:
            continue
        for f in FIELDS:
            v = p[f].strip()
            if not v:
                errs.append(f"photo {n}: {f} is empty")
            if len(v) > LIMITS[f]:
                errs.append(f"photo {n}: {f} is {len(v)} characters, over {LIMITS[f]}")
            errs += text_rules(f"photo {n} {f}", v, rules, names)
        if p["alt"].strip().lower() == p["caption"].strip().lower():
            errs.append(f"photo {n}: the alt repeats the caption; it says what is seen")
        if "\u00a9" in p["alt"] or re.search(r"\bphoto(graph)? (by|of)\b|\bimage of\b|\bpicture of\b", p["alt"], re.IGNORECASE):
            errs.append(f"photo {n}: the alt carries credit or 'photo of'; it says only what is seen")
    page, social = d["page"], d["social"]
    for f, lim in PAGE_LIMITS.items():
        v = (page.get(f) or "").strip()
        if not v or len(v) > lim:
            errs.append(f"page {f}: {len(v)} characters, must be 1 to {lim}")
        else:
            errs += text_rules(f"page {f}", v, rules, anywhere)
    errs += text_rules("social carousel_caption", social["carousel_caption"], rules, anywhere)
    for h in social["hashtags"]:
        errs += text_rules("social hashtag", h, rules, anywhere)
        if re.search(r"\s", h.strip()):
            errs.append(f"hashtag '{h}' has a space")
    whole = " ".join([*(page.get(k) or "" for k in PAGE_LIMITS), social["carousel_caption"]])
    errs += [f"the page or carousel must name {x} in full once, exactly so" for x in anywhere if x not in whole]
    errs += narrative_rules(page, social) + link_rules(page, social, facts or {})
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", page.get("slug") or ""):
        errs.append(f"page slug '{page.get('slug')}' must be lowercase words joined by hyphens")
    for f in ("alt", "title"):
        seen = {}
        for p in d["photos"]:
            seen.setdefault(p[f].strip().lower(), []).append(p["n"])
        errs += [f"photos {ns}: the same {f}" for ns in seen.values() if len(ns) > 1]
    return errs
