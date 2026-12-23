"""Lexicon loading and dictionary matching (drugs, Indian brands, problems, labs, tests)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Iterable, Optional

import yaml

from clinitrace.config import PKG


@dataclass(frozen=True)
class Match:
    kind: str  # drug | problem | lab | test
    canonical: str
    surface: str
    start: int
    end: int
    is_brand: bool = False
    fuzzy: bool = False  # matched with one typo (edit or transposition)


def osa_distance(a: str, b: str, cap: int = 2) -> int:
    """Optimal string alignment distance (Levenshtein + adjacent transposition), early exit above cap."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if prev2 is not None and i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > cap:
            return cap + 1
        prev2, prev = prev, cur
    return prev[-1]


RX_CONTEXT_BEFORE = re.compile(r"(?:\b(?:tab|t|cap|inj|inh|syp)\.?|\b(?:stop|start|continue|add|discontinue|increase|reduce))\s*$", re.I)
WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-]{5,}")


def _is_abbrev(term: str) -> bool:
    """Short all-caps tokens (DM, MI, TB, Hb, K+) are matched case-sensitively."""
    t = term.replace("+", "").replace("-", "")
    return len(t) <= 4 and any(c.isupper() for c in t) and not t.istitle() or len(t) <= 2


class Matcher:
    """Longest-match-first dictionary matcher with word boundaries."""

    def __init__(self, kind: str, entries: dict[str, list[tuple[str, bool]]], fuzzy: bool = False):
        self.kind = kind
        self.fuzzy = fuzzy
        self.fuzzy_terms = [(t.lower(), c, b) for c, ts in entries.items() for t, b in ts if len(t) >= 6 and " " not in t] if fuzzy else []
        self.lookup_ci: dict[str, tuple[str, bool]] = {}
        self.lookup_cs: dict[str, tuple[str, bool]] = {}
        ci_terms, cs_terms = [], []
        for canonical, terms in entries.items():
            for term, is_brand in terms:
                if _is_abbrev(term):
                    self.lookup_cs[term] = (canonical, is_brand)
                    cs_terms.append(term)
                else:
                    self.lookup_ci[term.lower()] = (canonical, is_brand)
                    ci_terms.append(term)
        self.re_ci = self._compile(ci_terms, re.IGNORECASE)
        self.re_cs = self._compile(cs_terms, 0)
        # a fully lower-case line ("k/c/o t2dm, htn") loses the case signal: match abbreviations case-insensitively there
        self.re_cs_lower = self._compile(cs_terms, re.IGNORECASE)
        self.lookup_cs_lower = {k.lower(): v for k, v in self.lookup_cs.items()}

    @staticmethod
    def _compile(terms: Iterable[str], flags: int) -> Optional[re.Pattern[str]]:
        terms = sorted(set(terms), key=len, reverse=True)
        if not terms:
            return None
        alt = "|".join(re.escape(t).replace(r"\ ", r"[\s\-]+") for t in terms)
        return re.compile(rf"(?<![A-Za-z0-9])(?:{alt})(?![A-Za-z0-9])", flags)

    def find(self, text: str) -> list[Match]:
        found: list[Match] = []
        all_lower = text == text.lower() and any(c.isalpha() for c in text)
        passes = [(self.re_ci, self.lookup_ci, True),
                  (self.re_cs_lower, self.lookup_cs_lower, True) if all_lower else (self.re_cs, self.lookup_cs, False)]
        for rx, table, ci in passes:
            if rx is None:
                continue
            for m in rx.finditer(text):
                key = re.sub(r"[\s\-]+", " ", m.group(0))
                hit = table.get(key.lower() if ci else key) or table.get(m.group(0).lower() if ci else m.group(0))
                if hit is None:  # whitespace/hyphen variant: fall back to normalized comparison
                    norm = re.sub(r"[\s\-]+", "", m.group(0)).lower()
                    hit = next((v for k, v in table.items() if re.sub(r"[\s\-]+", "", k).lower() == norm), None)
                if hit:
                    found.append(Match(self.kind, hit[0], m.group(0), m.start(), m.end(), hit[1]))
        # resolve overlaps: keep the longest, then the earliest
        found.sort(key=lambda x: (-(x.end - x.start), x.start))
        kept: list[Match] = []
        for f in found:
            if all(f.end <= k.start or f.start >= k.end for k in kept):
                kept.append(f)
        if self.fuzzy:
            kept += self._fuzzy(text, kept)
        return sorted(kept, key=lambda x: x.start)

    def _fuzzy(self, text: str, exact: list[Match]) -> list[Match]:
        """One-typo matches for drug names, only in prescription context (Tab./Stop/... before, or a dose after)."""
        out = []
        for w in WORD_RE.finditer(text):
            if any(w.start() < k.end and w.end() > k.start for k in exact):
                continue
            ctx_ok = RX_CONTEXT_BEFORE.search(text[max(0, w.start() - 14):w.start()]) or re.match(r"\s*\d", text[w.end():])
            if not ctx_ok:
                continue
            tok = w.group(0).lower()
            best = None
            for term, canon, is_brand in self.fuzzy_terms:
                if term[0] != tok[0] or abs(len(term) - len(tok)) > 1:
                    continue
                if osa_distance(tok, term, 1) <= 1:
                    best = (canon, is_brand)
                    break
            if best:
                out.append(Match(self.kind, best[0], w.group(0), w.start(), w.end(), best[1], fuzzy=True))
        return out


class Lexicon:
    def __init__(self, data: dict[str, Any]):
        self.data = data
        self.drugs: dict[str, dict[str, Any]] = data["drugs"]
        self.problems: dict[str, dict[str, Any]] = data["problems"]
        self.labs: dict[str, dict[str, Any]] = data["labs"]
        self.tests: dict[str, dict[str, Any]] = data["tests"]
        self.allergy_classes: dict[str, list[str]] = data.get("allergy_classes", {})
        self.brand_to_generic = {b.lower(): g for g, v in self.drugs.items() for b in v.get("brands", [])}

        drug_terms: dict[str, list[tuple[str, bool]]] = {}
        for g, v in self.drugs.items():
            drug_terms[g] = [(g, False)] + [(s, False) for s in v.get("synonyms", [])] + [(b, True) for b in v.get("brands", [])]
        # allergy-only substances (classes) are matched as drugs too
        for cls in ("penicillin", "sulfa", "sulfonamide", "nsaid", "NSAIDs"):
            drug_terms.setdefault(cls.lower().rstrip("s") if cls == "NSAIDs" else cls, []).append((cls, False))
        self.drug = Matcher("drug", drug_terms, fuzzy=True)
        self.problem = Matcher("problem", {p: [(p, False)] + [(s, False) for s in v.get("synonyms", [])] for p, v in self.problems.items()})
        self.lab = Matcher("lab", {l: [(l, False)] + [(s, False) for s in v.get("synonyms", [])] for l, v in self.labs.items()})
        self.test = Matcher("test", {t: [(t, False)] + [(s, False) for s in v.get("synonyms", [])] for t, v in self.tests.items()})

        self.freq_terms = {term: code for code, terms in data["frequencies"].items() for term in terms}
        self.freq_re = re.compile(
            r"(?<![A-Za-z0-9])(" + "|".join(re.escape(t) for t in sorted(self.freq_terms, key=len, reverse=True)) + r")(?![A-Za-z0-9])",
            re.IGNORECASE,
        )
        self.route_terms = {term.lower(): code for code, terms in data["routes"].items() for term in terms}

    def drug_class(self, generic: str) -> str:
        return self.drugs.get(generic, {}).get("class", "")

    def problem_icd(self, name: str) -> str:
        return self.problems.get(name, {}).get("icd10", "")

    def freq_code(self, term: str) -> str:
        for k, v in self.freq_terms.items():
            if k.lower() == term.lower():
                return v
        return ""

    def lab_flag(self, name: str, value: float) -> str:
        ref = self.labs.get(name, {})
        lo, hi = ref.get("low"), ref.get("high")
        if hi is not None and value > hi:
            return "high"
        if lo is not None and value < lo:
            return "low"
        return "normal"

    def test_results(self, test: str) -> list[str]:
        return self.tests.get(test, {}).get("results", [test])

    def allergy_covers(self, allergen: str, generic: str) -> bool:
        """True if an allergy to `allergen` should warn about prescribing `generic`."""
        if allergen == generic:
            return True
        classes = self.allergy_classes.get(allergen, [allergen])
        return self.drug_class(generic) in classes


def find_entities(text: str, lx: "Lexicon") -> list[Match]:
    """All drug/problem/lab/test mentions, overlaps resolved across kinds (longest wins: 'vitamin D deficiency' > 'vitamin D')."""
    allm = lx.drug.find(text) + lx.problem.find(text) + lx.lab.find(text) + lx.test.find(text)
    allm.sort(key=lambda m: (-(m.end - m.start), m.start))
    kept: list[Match] = []
    for m in allm:
        if all(m.end <= k.start or m.start >= k.end for k in kept):
            kept.append(m)
    return sorted(kept, key=lambda m: m.start)


@lru_cache(maxsize=1)
def lexicon() -> Lexicon:
    with open(PKG / "data" / "lexicon.yaml", encoding="utf-8") as f:
        return Lexicon(yaml.safe_load(f))
