"""Query expansion for R1 jargon: the docs often name one thing several ways.

Each group lists interchangeable words (single tokens, lowercase, as produced
by the tokenizer). Add groups freely; matches from synonyms count for less
than the words the user actually typed.
"""
from __future__ import annotations

from typing import Dict, List, Set

from .tokenize import tokenize

GROUPS: List[List[str]] = [
    ["jetson", "orin", "nx", "backpack", "dock", "docking", "expansion", "pc2"],
    ["backup", "image", "clone", "dd", "restore", "recovery", "reflash", "flash"],
    ["remote", "controller", "gamepad", "joystick", "handle"],
    ["calibration", "calibrate", "zero", "offset"],
    ["hand", "dexterous", "dex3", "dex1", "gripper", "finger"],
    ["walk", "locomotion", "loco", "gait", "move"],
    ["dds", "cyclonedds", "topic", "publish", "subscribe"],
    ["ip", "address", "network", "ethernet", "subnet"],
    ["password", "login", "username", "credential", "ssh"],
    ["fall", "fell", "damping", "emergency", "stop"],
    ["battery", "charge", "charger", "power"],
    ["error", "fault", "failure"],
    ["camera", "realsense", "stereo", "binocular", "video", "image"],
    ["voice", "speech", "audio", "speaker", "microphone", "mic"],
    ["rl", "reinforcement", "policy", "mjlab", "isaac"],
    ["teleop", "teleoperation", "xr", "vr", "apple", "quest"],
    ["update", "upgrade", "ota", "firmware", "version"],
    ["install", "installation", "mount", "mounting", "setup"],
    ["calibrate", "calibration"],
    ["configure", "configuration", "config"],
]

SYNONYM_WEIGHT = 0.35


def _build() -> Dict[str, Set[str]]:
    table: Dict[str, Set[str]] = {}
    for group in GROUPS:
        toks = {t for w in group for t in tokenize(w)}
        for t in toks:
            table.setdefault(t, set()).update(toks - {t})
    return table


TABLE = _build()


def expand(tokens: List[str]) -> Dict[str, float]:
    """Query tokens -> weights (typed words 1.0, synonyms SYNONYM_WEIGHT)."""
    weights: Dict[str, float] = {}
    for t in tokens:
        weights[t] = weights.get(t, 0.0) + 1.0
    for t in list(weights):
        for s in TABLE.get(t, ()):
            if s not in weights:
                weights[s] = SYNONYM_WEIGHT
    return weights
