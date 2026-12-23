"""ConText-style assertion detection (after Harkema et al., 2009), simplified.

Given a sentence and a target span, decide whether the mention is present, negated,
historical, about a family member, or hypothetical, and whether it is marked resolved.
"""

from __future__ import annotations

import re

NEG_PRE = [r"no h/o", r"no past h/o", r"no history of", r"no known", r"no", r"denies", r"denied", r"negative for",
           r"without", r"not", r"nil", r"free of", r"absence of", r"never had"]
NEG_POST = [r"ruled out", r"absent", r"negative", r"not seen", r"excluded"]
HYPO_PRE = [r"\?", r"r/o", r"rule out", r"to rule out", r"suspected", r"possible", r"probable", r"query", r"if"]
HIST_PRE = [r"past history", r"past h/o", r"history of", r"previous", r"prior"]
HIST_POST = [r"treated in \d{4}", r"treated", r"completed att", r"completed treatment"]
RESOLVED_POST = [r"resolved", r"settled", r"subsided", r"cured", r"healed"]
FAMILY = [r"family history", r"family h/o", r"f/h", r"fh", r"father", r"mother", r"brother", r"sister", r"son",
          r"daughter", r"parents", r"sibling"]
# Terms that end a trigger's scope within a sentence.
TERMINATE = re.compile(r"\b(but|however|except|although|presents? with|now|currently)\b|[;:]|\.\s", re.IGNORECASE)


def _rx(terms: list[str]) -> re.Pattern[str]:
    return re.compile(r"(?<![A-Za-z])(" + "|".join(terms) + r")(?![A-Za-z])", re.IGNORECASE)


RX_NEG_PRE, RX_NEG_POST = _rx(NEG_PRE), _rx(NEG_POST)
RX_HYPO = _rx(HYPO_PRE[1:])
RX_HIST_PRE, RX_HIST_POST = _rx(HIST_PRE), _rx(HIST_POST)
RX_RESOLVED, RX_FAMILY = _rx(RESOLVED_POST), _rx(FAMILY)


def _scope_before(sentence: str, start: int) -> str:
    """Text before the target, back to the last terminator."""
    pre = sentence[:start]
    cut = 0
    for m in TERMINATE.finditer(pre):
        cut = m.end()
    return pre[cut:]


def _scope_after(sentence: str, end: int) -> str:
    post = sentence[end:]
    m = TERMINATE.search(post)
    return post[: m.start()] if m else post


def assertion_for(sentence: str, start: int, end: int, section: str = "") -> tuple[str, bool]:
    """Returns (assertion, resolved)."""
    sec = section.lower()
    before = _scope_before(sentence, start)
    after = _scope_after(sentence, end)
    full_before = sentence[:start]
    resolved = bool(RX_RESOLVED.search(after))

    if "family" in sec or RX_FAMILY.search(full_before):
        return "family", resolved
    if RX_NEG_PRE.search(before) or RX_NEG_POST.search(after):
        return "negated", resolved
    if "?" in sentence[max(0, start - 2):start] or RX_HYPO.search(before):
        return "hypothetical", resolved
    if "past" in sec or RX_HIST_PRE.search(full_before) or RX_HIST_POST.search(after):
        return "historical", resolved
    return "present", resolved
