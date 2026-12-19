"""Central configuration: what to collect and where to keep it.

Everything here is plain data so contributors can add a doc space or a
repository without touching the collectors.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# GitHub repository of this project (used by `r1docs download`).
PROJECT_REPO = os.environ.get("R1DOCS_REPO", "epereez/Unitree_R1_Documentation")

USER_AGENT = "r1docs/0.1 (+https://github.com/%s)" % PROJECT_REPO

# --------------------------------------------------------------------------
# Unitree support site (support.unitree.com). The site is a JavaScript app
# that reads these JSON/Markdown endpoints.
# --------------------------------------------------------------------------
SUPPORT_API = "https://robot-api.unitree.com/doc"
SUPPORT_SITE = "https://support.unitree.com/home"
LOCALES = ("en", "zh")

# Spaces that are entirely about the R1 family: every page is indexed.
SUPPORT_SPACES_FULL = (
    "R1_developer",
    "R1-A_developer",
    "R1-A-D_SDK_Development_Guide",
    # Hands the R1 EDU supports; their own pages rarely say "R1".
    "dex3-1_hand",
    "dex1-1_gripper",
)

# Shared spaces: a page is indexed only if it mentions the R1.
SUPPORT_SPACES_FILTERED = (
    "Teleoperation",
    "rl_gym",
    "Dex5-1 SDK Development Guide",
    "navigation",
)

# --------------------------------------------------------------------------
# GitHub (github.com/unitreerobotics)
# --------------------------------------------------------------------------
GITHUB_ORG = "unitreerobotics"

# Repositories known to contain R1 material. `--all-repos` scans the whole
# organisation instead (needs a GITHUB_TOKEN to stay within rate limits).
GITHUB_REPOS = (
    "unitree_sdk2",
    "unitree_sdk2_python",
    "unitree_sdk2_rs",
    "unitree_ros2",
    "unitree_mujoco",
    "unitree_rl_mjlab",
    "unitree_rl_lab",
    "unitree_rl_gym",
    "unitree_sim_isaaclab",
    "unitree_robotskills",
    "unitree_lerobot",
    "xr_teleoperate",
    "televuer",
    "teleimager",
    "dex1_1_service",
    "brainco_hand_service",
    "linker_hand_service",
)

# The R1-7A is a robotic *arm* that shares the name; it is excluded.
EXCLUDED_REPOS = ("r1-7a_sdk", "R1-7A")

TEXT_EXTENSIONS = (
    ".md", ".rst", ".txt",
    ".py", ".cpp", ".cc", ".c", ".h", ".hpp", ".rs",
    ".yaml", ".yml", ".json", ".xml", ".urdf", ".launch",
    ".sh", ".cmake",
)
TEXT_FILENAMES = ("CMakeLists.txt", "Dockerfile", "README", "LICENSE")
MAX_FILE_BYTES = 200_000

# Politeness: seconds between requests to the same host.
REQUEST_DELAY = float(os.environ.get("R1DOCS_DELAY", "0.5"))


def default_data_dir() -> Path:
    """Per-user data folder that works on Windows, macOS and Linux."""
    env = os.environ.get("R1DOCS_HOME")
    if env:
        return Path(env).expanduser()
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "r1docs"


class Paths:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else default_data_dir()
        self.raw = self.root / "raw"
        self.support = self.raw / "support.jsonl"
        self.github = self.raw / "github.jsonl"
        self.issues = self.raw / "issues.jsonl"
        self.translations = self.root / "translations.jsonl"
        self.chunks = self.root / "chunks.jsonl.gz"
        self.index = self.root / "index.json.gz"

    def ensure(self) -> "Paths":
        self.raw.mkdir(parents=True, exist_ok=True)
        return self
