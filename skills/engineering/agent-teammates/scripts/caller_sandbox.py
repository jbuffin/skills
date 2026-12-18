"""Refuses a turn from a caller whose own Windows token shows a sandbox that won't let a teammate outlive it."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "drivers" / "codex"))

from sandbox_level import token_facts
from supervisor import NoBreakaway

# test seam: a fact set here can only make the caller look more sandboxed
OVERRIDE = "TEAMMATE_TOKEN_FACTS"


def override_facts():
    facts = {}
    for part in os.environ.get(OVERRIDE, "").split(","):
        key, _, value = part.partition("=")
        if key.strip() in ("app_container", "restricted") and value.strip() in ("0", "1"):
            facts[key.strip()] = value.strip() == "1"
    return facts


def sandboxed():
    try:
        app_container, restricted = token_facts()
    except (OSError, AttributeError):
        app_container = restricted = None
    facts = override_facts()
    return bool(app_container or facts.get("app_container") or restricted or facts.get("restricted"))


def refuse_if_sandboxed(team):
    # an Admiral ship starts the turn through its host driver, which never exits 2
    if sys.platform == "win32" and not team.ship and sandboxed():
        raise NoBreakaway
