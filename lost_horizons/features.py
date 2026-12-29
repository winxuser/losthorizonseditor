"""Features supported by each disassembly format."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Features:
    blockset_extensions: tuple[str, ...] = (".bst",)
    edit_overworld_sprites: bool = False
    edit_rgb: bool = False
    shared_tile_palettes: bool = False
    resize_blocksets: bool = False
    create_maps: bool = False
    raw_town_map: bool = False
    town_map_extra_palette_tile: int | None = None
    extra_sprite_folders: tuple[str, ...] = ()
    edit_sprite_sets: bool = False
    expand_blocksets: bool = False
    wild_encounters: bool = False

    @property
    def can_expand_blocksets(self):
        return self.resize_blocksets or self.expand_blocksets

    @property
    def tile_attributes(self):
        return ".attr" in self.blockset_extensions
