"""The event gallery's words: a model drafts, code checks every draft, a person approves each piece.

Lifted from `rockstar-photos/rockstarphotos/words.py` and generalized; see each module's header.
"""

from .gates import Person, Rules, check, link_rules, narrative_rules, text_rules, warnings
from .retry import draft

__all__ = ["Person", "Rules", "check", "draft", "link_rules", "narrative_rules", "text_rules", "warnings"]
