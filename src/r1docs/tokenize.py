"""Tokenizer tuned for robotics docs: code identifiers, IPs, key combos, Chinese."""
from __future__ import annotations

import re
from typing import List

STOPWORDS = frozenset("""
a an and are as at be but by can do does for from has have how i if in into is it its
of on or so such that the their then there these this to was were what when where which
while who why will with you your we our not no yes also via using use used
""".split())

# Tokens that must survive intact before generic splitting.
_PROTECTED = re.compile(
    r"\d{1,3}(?:\.\d{1,3}){3}"          # IPv4 192.168.123.164
    r"|0x[0-9a-fA-F]+"                    # hex error codes 0x200
    r"|\b[LR][12]\s*\+\s*[A-Za-z0-9]+"    # remote key combos L2+UP, R2+A
    r"|\brt/[A-Za-z0-9_/]+"               # DDS topics rt/lowcmd
)
_WORD = re.compile(r"[A-Za-z0-9_]+(?:[.\-][A-Za-z0-9_]+)*|[\u3400-\u9fff\uf900-\ufaff]+")
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
_MODEL = re.compile(r"^[A-Za-z]{1,4}\d{1,3}[A-Za-z]?$")
_CJK_RUN = re.compile(r"^[\u3400-\u9fff\uf900-\ufaff]+$")


def stem(tok: str) -> str:
    """Very light English normalisation (plural / -ing / -ed)."""
    if len(tok) <= 4 or not tok.isalpha():
        return tok
    for suf, rep in (("ies", "y"), ("sses", "ss"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if tok.endswith(suf) and len(tok) - len(suf) >= 3:
            if suf == "s" and tok.endswith(("ss", "us", "is")):
                return tok
            if suf == "es" and not tok.endswith(("ches", "shes", "xes", "zes", "sses")):
                continue
            return tok[: len(tok) - len(suf)] + rep
    return tok


def _cjk_tokens(run: str) -> List[str]:
    if len(run) == 1:
        return [run]
    return [run[i:i + 2] for i in range(len(run) - 1)]


def tokenize(text: str) -> List[str]:
    out: List[str] = []

    def protect(m: re.Match) -> str:
        out.append(re.sub(r"\s+", "", m.group(0)).lower())
        return " "

    text = _PROTECTED.sub(protect, text)
    for m in _WORD.finditer(text):
        w = m.group(0)
        if _CJK_RUN.match(w):
            out.extend(_cjk_tokens(w))
            continue
        low = w.lower()
        compound = any(c in w for c in "_.-") or (w != low and w != w.upper() and not w.istitle())
        parts: List[str] = []
        for piece in re.split(r"[_.\-]+", w):
            if _MODEL.match(piece):  # R1, G1, Dex3, A5, ros2, sdk2: keep whole
                parts.append(piece.lower())
            else:
                parts.extend(p.lower() for p in _CAMEL.findall(piece))
        if compound:
            out.append(low)  # keep the whole identifier, e.g. r1_loco_client
        for p in parts:
            if p in STOPWORDS or (len(p) == 1 and not p.isdigit()):
                continue
            out.append(stem(p))
        if not compound and not parts and low not in STOPWORDS:
            out.append(low)
    return out
