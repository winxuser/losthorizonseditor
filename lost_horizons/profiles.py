"""Disassembly profile detection and feature checks."""

import re

from .source_io import asm_lines


# Import lazily because adapters may import helpers from this module.
from .games import ADAPTERS, PROFILE_LABELS

PROFILES = PROFILE_LABELS


def get_game(profile):
    return ADAPTERS[profile]


def detect_profile(root):
    # More specific formats must be checked before the vanilla fallback.
    for profile in reversed(tuple(PROFILES)):
        if profile == "vanilla":
            continue
        if get_game(profile).matches(root):
            return profile
    if "vanilla" in ADAPTERS:
        return "vanilla"
    raise ValueError("No installed game module recognises this project.")


def implicit_connection_flags(root):
    path = root / "macros/scripts/maps.asm"
    return path.is_file() and bool(re.search(r"(?m)^\s*db\s+MAP_CONNECTIONS_", path.read_text()))


def grouped_map_engine(root):
    return any(re.match(r"new_map_group\s+MAPGROUP_REGION_2\b", line) for line in asm_lines(root / "constants/map_constants.asm"))


def map_creation_allowed(root):
    return grouped_map_engine(root) and get_game(detect_profile(root)).FEATURES.create_maps


def require_map_creation(root):
    if not map_creation_allowed(root):
        raise ValueError("Map creation is available only for the Lost Horizons engine.")
