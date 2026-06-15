"""Alias Scanner (3.7) — pure code, deterministic, no LLM, no RAG.

Builds the initial alias table from the document's OWN explicit defined-term
declarations. Real documents declare aliases as a full name immediately followed
by a parenthetical short form / acronym:

    Reserve Bank of India ('RBI')        -> RBI is the initials of the full name
    Special Mention Accounts ('SMA')     -> SMA is the initials
    NovaBank Limited (hereinafter "the Bank")  -> explicit hereinafter declaration

PRECISION OVER RECALL. A WRONG merge is far more damaging than a missed one (it
silently fuses two real entities and hides their contradictions). So the scanner
commits an alias ONLY when it is clearly correct:

  (a) the short form is the ACRONYM (initials) of the full name, OR
  (b) the declaration uses an explicit 'hereinafter' marker.

Ambiguous cases (e.g. "the Bank" with no hereinafter, generic short phrases) are
deliberately NOT merged here — they are left for the Resolution Agent (LLM). The
code never compares two different names for similarity (that would be retrieval).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Capture: <preceding words> ( [hereinafter [referred to as]] [the] "ShortForm" )
DEFINED_TERM_RE = re.compile(
    r"""
    (?P<full>(?:[A-Za-z][\w&.\-]*\s+){1,7})      # words leading up to the paren
    \(\s*
    (?P<hereinafter>hereinafter\s+(?:referred\s+to\s+as\s+)?)?
    (?:the\s+)?
    ['"‘’“”]
    (?P<short>[^'"‘’“”)]{1,40}?)
    ['"‘’“”]
    \s*\)
    """,
    re.VERBOSE,
)

_STOPWORDS = {"the", "of", "and", "for", "to", "in", "a", "an", "with", "on", "by"}


def _acronym_of(full: str) -> str:
    """Initials of the significant (non-stopword) words in `full`."""
    words = [w for w in re.findall(r"[A-Za-z][\w&.\-]*", full)]
    return "".join(w[0] for w in words if w.lower() not in _STOPWORDS).upper()


def _trim_full_name(full: str, short: str) -> str | None:
    """Return the minimal trailing noun phrase of `full` whose initials == short.

    The regex grabs up to 7 leading words; the real full name is the SHORTEST
    suffix of those words whose initials match the acronym. This avoids capturing
    'India' from 'Reserve Bank of India' or dragging in earlier sentence words.
    """
    words = re.findall(r"[A-Za-z][\w&.\-]*", full)
    target = re.sub(r"[^A-Za-z]", "", short).upper()
    if not target:
        return None
    # try every suffix, shortest first won't work (need initials length match) —
    # iterate from the longest plausible suffix down to length == len(target)
    for start in range(len(words)):
        candidate = words[start:]
        if _acronym_of(" ".join(candidate)) == target:
            # drop any leading stopwords (e.g. 'by the Reserve Bank of India')
            while candidate and candidate[0].lower() in _STOPWORDS:
                candidate = candidate[1:]
            return " ".join(candidate)
    return None


@dataclass
class AliasTable:
    surface_to_id: dict[str, str] = field(default_factory=dict)
    id_to_names: dict[str, list[str]] = field(default_factory=dict)
    _next: int = 1

    def _new_id(self) -> str:
        eid = f"E{self._next}"
        self._next += 1
        return eid

    def add_group(self, names: list[str]) -> str:
        """Assign a freshly-declared pair to ONE entity id.

        No cross-merge: we only reuse an existing id if the SAME surface form was
        already declared. We never fuse two groups just because they share a token.
        """
        norm = [n.strip() for n in names if n and n.strip()]
        if not norm:
            return ""
        # reuse id only on an exact surface-form match already present
        existing = next((self.surface_to_id[n.lower()] for n in norm
                         if n.lower() in self.surface_to_id), None)
        eid = existing or self._new_id()
        for n in norm:
            key = n.lower()
            self.surface_to_id.setdefault(key, eid)
            self.id_to_names.setdefault(eid, [])
            if n not in self.id_to_names[eid]:
                self.id_to_names[eid].append(n)
        return eid

    def lookup(self, name: str) -> str | None:
        return self.surface_to_id.get(name.strip().lower())

    def to_dict(self) -> dict:
        return {"surface_to_id": self.surface_to_id, "id_to_names": self.id_to_names}


class AliasScanner:
    def scan(self, text: str) -> AliasTable:
        table = AliasTable()
        for m in DEFINED_TERM_RE.finditer(text):
            full_raw = m.group("full").strip()
            short = m.group("short").strip()
            is_hereinafter = bool(m.group("hereinafter"))

            if not short:
                continue

            if is_hereinafter:
                # Explicit declaration: trust it. Full name = last 1-5 words.
                words = re.findall(r"[A-Za-z][\w&.\-]*", full_raw)
                full = " ".join(words[-5:]) if words else ""
                if full:
                    table.add_group([full, short])
                continue

            # Otherwise require acronym-initials validation (high precision).
            full = _trim_full_name(full_raw, short)
            if full and len(full.split()) >= 2:
                table.add_group([full, short])
        return table
