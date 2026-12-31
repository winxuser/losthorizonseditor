"""Disassembly profile detection and feature checks."""

import re
from importlib import import_module

from .source_io import asm_lines


# Stable IDs and display names for the built-in game formats.
BUILTIN_PROFILES = {
    "spaceworld_97": ("spaceworld_97", "Pokémon Gold / Silver — Space World 1997"),
    "kanto_refined": ("kanto_refined", "Pokémon Red: Kanto Refined"),
    "vanilla": ("vanilla", "Pokémon Red / Blue"),
    "pokemon_yellow": ("yellow", "Pokémon Yellow"),
    "pokered_gbc": ("gbc", "PokéRed-GBC"),
    "lost_horizons": ("attributes", "Lost Horizons (tile attributes + bank 1)"),
}


# Populated by game discovery. Only installed, loadable profiles are listed.
PROFILES = {}


def installed_adapters():
    package = f"{__package__}.games"
    try:
        games = import_module(package)
    except ModuleNotFoundError as exc:
        if exc.name != package:
            raise
        return {}
    return getattr(games, "ADAPTERS", {})


def get_game(profile):
    return installed_adapters()[profile]


def matches_spaceworld97(root):
    path = root / "Makefile"
    return path.is_file() and "pokegold-spaceworld.gb" in path.read_text(errors="replace")


def matches_kanto_refined(root):
    folder = root / "data/sgb"
    return all((folder / name).is_file() for name in (
        "sgb_palette_library.asm", "sgb_mon_palettes.asm",
        "sgb_shiny_mon_palettes.asm", "sgb_map_palettes.asm",
    ))


def matches_vanilla(root):
    """Recognize the shared retail source layout used as the fallback."""
    return (root / "constants/map_constants.asm").is_file() and (root / "gfx/blocksets").is_dir()


def matches_attributes(root):
    return any((root / "gfx/blocksets").glob("*.attr"))


def matches_gbc(root):
    return (root / "color").is_dir()


def matches_yellow(root):
    makefile = root / "Makefile"
    return (root / "gfx/pikachu.asm").is_file() or (
        makefile.is_file()
        and bool(re.search(r"(?m)\bpokeyellow\.gbc\b", makefile.read_text(errors="replace")))
    )


def detect_profile(root):
    adapters = installed_adapters()
    builtin_labels = dict(BUILTIN_PROFILES.values())
    builtin_detectors = (
        ("spaceworld_97", matches_spaceworld97),
        ("attributes", matches_attributes),
        ("yellow", matches_yellow),
        ("gbc", matches_gbc),
        ("kanto_refined", matches_kanto_refined),
        ("vanilla", matches_vanilla),
    )
    for profile, adapter in reversed(tuple(adapters.items())):
        if profile not in builtin_labels and adapter.matches(root):
            return profile

    for profile, fallback in builtin_detectors:
        adapter = adapters.get(profile)
        matches = adapter.matches if adapter is not None else fallback
        if matches(root):
            if adapter is None:
                raise ValueError(f"The {builtin_labels[profile]} game module is not installed.")
            return profile
    raise ValueError("No installed game module recognises this project.")


def implicit_connection_flags(root):
    path = root / "macros/scripts/maps.asm"
    return path.is_file() and bool(re.search(r"(?m)^\s*db\s+MAP_CONNECTIONS_", path.read_text()))


def grouped_map_engine(root):
    return any(re.match(r"new_map_group\s+MAPGROUP_REGION_2\b", line) for line in asm_lines(root / "constants/map_constants.asm"))


def initial_map_group(root):
    """Flat Gen I tables have no group; the grouped engine has a legacy main region."""
    return "MAPGROUP_NIHON" if grouped_map_engine(root) else None


def map_creation_allowed(root):
    return get_game(detect_profile(root)).FEATURES.create_maps and grouped_map_engine(root)


def map_operation_allowed(root, operation):
    """Map registration changes require both a supported engine and its writer."""
    game = get_game(detect_profile(root))
    return (game.FEATURES.create_maps and grouped_map_engine(root)
            and callable(getattr(game, operation, None)))


def require_map_creation(root):
    if not map_creation_allowed(root):
        raise ValueError("Map creation is available only for the Lost Horizons engine.")
