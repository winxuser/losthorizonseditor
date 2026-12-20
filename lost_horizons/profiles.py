"""Disassembly profile detection and feature checks."""

import re

from .source_io import asm_lines


# Populated by game discovery. Only installed, loadable profiles are listed.
PROFILES = {}


def get_game(profile):
    from .games import ADAPTERS
    return ADAPTERS[profile]


def detect_profile(root):
    from .games import ADAPTERS, BUILTIN_PROFILES
    from .games import _lost_horizons, _pokered_gbc, _pokemon_yellow

    builtin_labels = dict(BUILTIN_PROFILES.values())
    builtin_detectors = (
        ("attributes", _lost_horizons),
        ("gbc", _pokered_gbc),
        ("yellow", _pokemon_yellow),
    )
    shared_formats = {"vanilla", *(profile for profile, _ in builtin_detectors)}
    for profile, adapter in reversed(tuple(ADAPTERS.items())):
        if profile not in shared_formats and adapter.matches(root):
            return profile

    for profile, fallback in builtin_detectors:
        # Recognition remains available when a selectable module is removed.
        if ADAPTERS.get(profile, fallback).matches(root):
            if profile not in ADAPTERS:
                raise ValueError(f"The {builtin_labels[profile]} game module is not installed.")
            return profile
    vanilla = ADAPTERS.get("vanilla")
    if vanilla and vanilla.matches(root):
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
