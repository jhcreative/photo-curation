"""One retry, told exactly what failed, then stop: a draft that fails the gates twice is never stored.

Lifted from the draft loop in `rockstar-photos/rockstarphotos/words.py` (`draft`), with the model call, the photo
store and the Anthropic client taken out: the caller passes `ask`, so this runs with any model or none (the tests).
Every attempt is recorded, whatever happens, because each one sends the photos out (the original's privacy rule).
"""

import json

from .gates import check


def draft(ask, tagged, rules=None, facts=None, now=None):
    """ask(retry) -> the model's text, where retry is None or (previous text, what failed).

    Returns (draft or None, problems, sends): a draft only when it passed every gate; `sends` records each attempt.
    Raises ValueError on a reply that is not JSON; nothing is stored then either."""
    sends, retry, errs = [], None, []
    for attempt in (1, 2):
        rec = {"attempt": attempt, "outcome": "error", **({"at": now()} if now else {})}
        sends.append(rec)
        text = ask(retry)
        try:
            d = json.loads(text)
        except json.JSONDecodeError:
            rec["outcome"] = "not JSON"
            raise ValueError("the draft came back malformed; nothing stored") from None
        errs = check(d, tagged, rules, facts)
        rec["outcome"] = "failed checks" if errs else "ok"
        if not errs:
            return d, [], sends
        retry = (text, "These rules failed; return the whole draft again with them fixed:\n- " + "\n- ".join(errs))
    return None, errs, sends
