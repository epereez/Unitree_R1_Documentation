"""Decide whether a piece of text is about the Unitree R1 humanoid.

Two things share the name and must not count:
  * the R1-7A robotic arm (a different product), and
  * the R1 shoulder button on gamepads/remote controllers ("R1+X", "L1/R1").
"""
from __future__ import annotations

import re

# r1, R1, R1-A, R1_A5, r1_loco, R1-EDU, R1-D ... but not R1-7A / r1_7a / R10
_R1 = re.compile(r"(?<![A-Za-z0-9+/])r1(?![-_ ]?7a)(?![0-9])", re.IGNORECASE)
_BUTTON = re.compile(r"[LR][12]\s*[+/]\s*$|^\s*[+/]\s*[LRABXY]", re.IGNORECASE)
_PATH = re.compile(r"(^|[/_\-.])r1([/_\-.]|[a-d](?=[/_\-.])|$)", re.IGNORECASE)
_ARM_PATH = re.compile(r"r1[-_]?7a", re.IGNORECASE)


def r1_mentions(text: str) -> int:
    """Number of mentions of the R1 humanoid in free text."""
    n = 0
    for m in _R1.finditer(text):
        before = text[max(0, m.start() - 4):m.start()]
        after = text[m.end():m.end() + 4]
        if _BUTTON.search(before) or _BUTTON.search(after):
            continue
        n += 1
    return n


def is_r1_text(text: str, min_mentions: int = 1) -> bool:
    return r1_mentions(text) >= min_mentions


def is_r1_path(path: str) -> bool:
    """True for repository paths like example/r1/..., unitree_r1/..., r1d-chess/."""
    if _ARM_PATH.search(path):
        return False
    return bool(_PATH.search(path))
