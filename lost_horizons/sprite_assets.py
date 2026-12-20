"""Source sprite discovery shared by the disassembly adapters."""


def sprite_paths(root, extra_folders=()):
    """Find editable source PNGs, not generated 2bpp or compressed files."""
    paths = []
    folders = ("gfx/sprites", "gfx/pokemon", "gfx/pics", "gfx/trainers", "gfx/gstrainers")
    folders += extra_folders
    for folder in folders:
        base = root / folder
        if base.is_dir():
            paths.extend(p for p in base.rglob("*.png")
                         if p.is_file() and not p.is_symlink()
                         and p.resolve().is_relative_to(root.resolve()))
    return sorted(set(paths))


SPRITE_CATEGORIES = (
    "All sprites", "Pokémon front", "Pokémon back", "Overworld", "Trainers", "Other graphics"
)


def sprite_category(root, path):
    parts = tuple(part.lower() for part in path.relative_to(root).parts)
    if parts[:2] == ("gfx", "pokemon"):
        if any(p in ("front", "gsfront", "front_rg") for p in parts[2:-1]) or path.stem.lower() == "front":
            return "Pokémon front"
        if any(p in ("back", "gsback") for p in parts[2:-1]) or path.stem.lower() == "back":
            return "Pokémon back"
    if parts[:2] == ("gfx", "sprites"):
        return "Overworld"
    if parts[:2] in (("gfx", "trainers"), ("gfx", "gstrainers"), ("gfx", "trainer")) or parts[:3] == ("gfx", "pics", "trainers"):
        return "Trainers"
    return "Other graphics"


def filter_sprites(root, paths, category, query):
    query = query.strip().casefold()
    return [path for path in paths
            if (category == "All sprites" or sprite_category(root, path) == category)
            and query in str(path.relative_to(root)).casefold()]
