"""`photocuration commons "<query>"`: public-domain and CC0 article images from Wikimedia Commons, each with its
licence, author, credit line and source page.

Lifted from `rockstar-blends/scripts/botanical-sourcing/` (shortlist.py, cat_walk.py, README.md); see search.py.
"""

import argparse
import json
import sys

from .licence import free
from .search import candidates, credit

__all__ = ["candidates", "cli", "credit", "free"]


def cli(argv=None, get=None, out=sys.stdout):
    """the `commons` subcommand; argv excludes the word `commons`. Returns the exit code."""
    ap = argparse.ArgumentParser(prog="photocuration commons", description=__doc__.split("\n\n")[0])
    ap.add_argument("query", help='what to search for, e.g. "Cannabis sativa Koehler"')
    ap.add_argument("--category", action="append", default=[], help="limit to a Commons category (repeatable)")
    ap.add_argument("--limit", type=int, default=10, help="how many candidates to keep (default 10)")
    ap.add_argument("--binomial", default="", help='require the plant\'s own name, e.g. "Cannabis sativa"')
    ap.add_argument("--min-width", type=int, default=1000, help="narrowest acceptable width in pixels (default 1000)")
    ap.add_argument("--json", metavar="PATH", help="also write the candidates to this file")
    a = ap.parse_args(argv)
    kw = {"get": get} if get else {}
    try:
        kept, dropped = candidates(a.query, a.category, a.limit, a.binomial, a.min_width, **kw)
    except OSError as e:
        print(f"Commons could not be reached: {e}", file=sys.stderr)
        return 2
    for i, c in enumerate(kept, 1):
        print(f"{i}. {c['title']}", file=out)
        for k in ("licence", "author", "credit", "source"):
            print(f"   {k:<8} {c[k]}", file=out)
        print(f"   {'size':<8} {c['width']} x {c['height']}   ({c['evidence']})", file=out)
    print(f"{len(kept)} public domain or CC0 kept; dropped " + ", ".join(f"{k} {v}" for k, v in dropped.items()), file=out)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"query": a.query, "categories": a.category, "candidates": kept, "dropped": dropped}, f, indent=1, ensure_ascii=False)
    return 0 if kept else 1
