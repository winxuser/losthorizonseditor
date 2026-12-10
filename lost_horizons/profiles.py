"""Disassembly profile detection and feature checks."""

import re

from .source_io import asm_lines


# Built-in entries remain visible even when their adapters are absent.
PROFILES = {
    "vanilla": "Pokémon Red / Blue",
    "yellow": "Pokémon Yellow",
    "gbc": "PokéRed-GBC",
    "attributes": "Lost Horizons (tile attributes + bank 1)",
}


def get_game(profile):
    from .games import ADAPTERS
    return ADAPTERS[profile]


def detect_profile(root):
    from .games import ADAPTERS
    # Check specialized formats first; vanilla is the fallback.
    for profile in reversed(tuple(ADAPTERS)):
        if profile != "vanilla" and ADAPTERS[profile].matches(root):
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
