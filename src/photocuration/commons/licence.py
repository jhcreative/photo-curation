"""The licence rule, in one place: public domain or CC0 only.

Lifted from `rockstar-blends/scripts/botanical-sourcing/shortlist.py` and `cat_walk.py` (`FREE` in each), where it
was written twice; here it is written once and everything asks it.

Why so narrow: CC BY-SA puts a share-alike obligation on a commercial page, and CC BY needs visible attribution the
design may have nowhere to put. Neither is a decision to make silently, so neither is accepted automatically.
Widening the rule is a person's call, never the script's. An unknown or empty licence is rejected: not knowing is
not permission.
"""

import re

FREE = re.compile(r"^(?:public domain|pd\b.*|cc0(?: 1\.0)?|cc[- ]zero|no restrictions)$", re.IGNORECASE)
# a Commons licence code that asks for attribution or share-alike, whatever the short name says
ATTRIBUTION = re.compile(r"^cc-by|^gfdl|^attribution", re.IGNORECASE)


def free(short_name, code=""):
    """True only for public domain or CC0. `short_name` is Commons' LicenseShortName; `code` its License field."""
    name = (short_name or "").strip()
    if not name or not FREE.match(name):
        return False
    return not ATTRIBUTION.match((code or "").strip())
