"""Find article images on Wikimedia Commons: one search, then the licence, identity and size gates, widest first.

Lifted from `rockstar-blends/scripts/botanical-sourcing/shortlist.py` (`api`, `scan`, the identity gate and the
reject list) and `cat_walk.py` (waiting out a 429 on the server's own Retry-After). The plant lists, the client's
slots and the contact sheet stay behind; what is left is the search a stranger can run on any plant.

Commons search ranks loosely. In the original run a query for hemp fibre returned a cable car, `Helichrysum
italicum` returned a plant of another genus, and "copaiba" returned a plate from an atlas of skin disease. So with
`--binomial`, a candidate must carry its own genus in its title, categories or description, and the field that
carried it is recorded as evidence for the person who looks next.

The credit line follows the house image-credit rule: credit never goes in the alt. A candidate carries no alt at
all; a person writes the alt after looking at the picture.
"""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from .licence import free

API = "https://commons.wikimedia.org/w/api.php"
# Wikimedia asks automated clients to name themselves; this names the project, not a person
USER_AGENT = "photo-curation/0.1 (https://github.com/jhcreative/photo-curation; demo of licence-checked image search)"
MIMES = ("image/jpeg", "image/png", "image/tiff")
# botanical plates and field photos are wanted; clinical atlases are not (a drug-eruption plate once scored high)
REJECT = re.compile(r"dermatit|eruption|lesion|disease of the skin|patholog|autops|cadav", re.IGNORECASE)


def strip(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h or "")).strip()


def fetch(params, wait=time.sleep):
    """one Commons API GET; a 429 is waited out once on the server's own Retry-After, then it stops"""
    url = API + "?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 2:
                raise
            wait(float(e.headers.get("Retry-After") or 10))
    raise RuntimeError("unreachable")


def query(text, categories=()):
    """the search string: the words, narrowed to Commons categories when asked"""
    return " ".join([text, *(f'incategory:"{c.removeprefix("Category:")}"' for c in categories)])


def credit(author, title, date, licence):
    """the credit line for a caption, the media record and the file's IPTC/XMP; never the alt"""
    when = f", {date}" if date and len(date) <= 40 else ""
    return f"{author}, {title}{when}. {licence}, via Wikimedia Commons."


def identity(hay, binomial):
    """which field carries the plant's own name: the binomial before the genus, the title before the filing"""
    if not binomial:
        return "not asked"
    names = [binomial.lower(), binomial.split()[0].lower()]
    for where, text in hay:
        for n in names:
            if n in text.lower():
                return f"{n} in {where}"
    return None


def candidates(text, categories=(), limit=10, binomial="", min_width=1000, get=fetch):
    """-> (kept, dropped): kept is a list of candidate dicts, widest first; dropped counts each gate's rejections"""
    d = get(
        {
            "action": "query",
            "generator": "search",
            "gsrnamespace": 6,
            "gsrsearch": query(text, categories),
            "gsrlimit": 50,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata|size|mime",
        }
    )
    kept, dropped = [], {"format": 0, "licence": 0, "identity": 0, "reject": 0, "size": 0}
    for p in (d.get("query") or {}).get("pages", []):
        ii = (p.get("imageinfo") or [{}])[0]
        m = ii.get("extmetadata") or {}
        meta = {k: strip((m.get(k) or {}).get("value")) for k in ("LicenseShortName", "License", "Artist", "ObjectName", "DateTimeOriginal", "Categories", "ImageDescription")}
        if ii.get("mime") not in MIMES:
            dropped["format"] += 1
            continue
        if not free(meta["LicenseShortName"], meta["License"]):
            dropped["licence"] += 1
            continue
        title = p["title"].removeprefix("File:")
        hay = (("title", title), ("categories", meta["Categories"]), ("description", meta["ImageDescription"]))
        ev = identity(hay, binomial)
        if not ev:
            dropped["identity"] += 1
            continue
        if REJECT.search(" ".join(t for _, t in hay)):
            dropped["reject"] += 1
            continue
        if (ii.get("width") or 0) < min_width:
            dropped["size"] += 1
            continue
        author = meta["Artist"][:120] if meta["Artist"] and meta["Artist"].lower() != "unknown" else "Unknown author"
        name = meta["ObjectName"] or title.rsplit(".", 1)[0]
        kept.append(
            {
                "title": title,
                "licence": meta["LicenseShortName"],
                "author": author,
                "credit": credit(author, name, meta["DateTimeOriginal"], meta["LicenseShortName"]),
                "source": ii.get("descriptionurl") or "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(p["title"].replace(" ", "_")),
                "original": ii.get("url"),
                "width": ii.get("width"),
                "height": ii.get("height"),
                "evidence": ev,
            }
        )
    kept.sort(key=lambda c: -(c["width"] * (c["height"] or 0)))  # widest first: a hero gets cropped, pixels break the tie
    return kept[:limit], dropped
