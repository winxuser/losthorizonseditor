"""Shared project and editor navigation, independent of GUI widgets."""

from dataclasses import dataclass
from pathlib import Path

from .profiles import PROFILES, detect_profile, get_game, installed_adapters


@dataclass(frozen=True)
class EditorEntry:
    key: str
    label: str
    group: str


def editor_entries(root, profile):
    root = Path(root)
    game = get_game(profile)
    features = game.FEATURES
    supported = getattr(game, "SUPPORTED_EDITORS", None)
    entries = [
        EditorEntry("map", "Map Editor", "World"),
        EditorEntry("tileset", "Tileset Editor", "World"),
        EditorEntry("town", "Town Map Editor (Nihon)" if features.raw_town_map
                    else "Town Map Editor", "World"),
        EditorEntry("sprites", "Sprite Editor", "Graphics"),
        EditorEntry("palette", "Palette Editor" if features.edit_rgb
                    else "Palette Editor (read-only colours)", "Graphics"),
    ]
    entries.extend(EditorEntry(key, label, getattr(game, "EXTRA_EDITOR_GROUPS", {}).get(key, "Graphics"))
                   for key, label in getattr(game, "EXTRA_EDITORS", ()))
    if features.wild_encounters and (
        (root / "data/wild/grass_water.asm").is_file() or profile == "spaceworld_97"
    ):
        entries.append(EditorEntry("encounters", "Wild Encounters", "Gameplay"))
    if supported is not None:
        entries = [entry for entry in entries if entry.key in supported]
    return (*entries, EditorEntry("capacity", "Engine Capacity", "Project"))


def validate_source_folder(folder, profile):
    folder = Path(folder)
    if profile not in installed_adapters():
        raise ValueError("The selected game module is not installed.")
    if not folder.is_dir():
        raise ValueError("Select an existing disassembly folder.")
    validate = getattr(get_game(profile), "validate_folder", None)
    if validate:
        if detect_profile(folder) != profile:
            raise ValueError(f"Choose the source folder for {PROFILES[profile]}.")
        validate(folder)
        return
    required = ("constants/map_constants.asm", "gfx/blocksets", "gfx/tilesets",
                "data/maps/headers", "maps")
    missing = [name for name in required if not (folder / name).exists()]
    if missing or not any((folder / "gfx/blocksets").glob("*.bst")):
        raise ValueError("Select the root of a source disassembly, not a ROM file or subfolder.\n"
                         + ("Missing: " + ", ".join(missing) if missing else "No blocksets found."))
    detected = detect_profile(folder)
    if detected != profile:
        raise ValueError(f"Selected game: {PROFILES[profile]}\n"
                         f"Detected project: {PROFILES[detected]}\n"
                         "Choose the correct folder or change the game.")
