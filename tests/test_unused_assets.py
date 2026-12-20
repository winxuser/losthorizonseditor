import tempfile
import unittest
from pathlib import Path

from lost_horizons.games.features import Features
from lost_horizons.graphics import read_sprite, sprite_png
from lost_horizons.source_io import write_resize
from lost_horizons.unused_assets import plan_cleanup
from lost_horizons.unused_assets_dialog import parse_keep_ids


class CleanupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.features = Features(blockset_extensions=(".bst", ".attr"), resize_blocksets=True)
        self.block_path = self.put("gfx/blocksets/house.bst",
                                   b"".join(bytes([index]) * 16 for index in range(8)))
        self.attr_path = self.put("gfx/blocksets/house.attr", bytes(16 * 8))
        self.put("maps/Home.blk", bytes([2, 3]))
        self.put("maps/Unknown.blk", bytes([4]))
        self.put("maps/Alias.blk", bytes(range(8)))
        self.put("maps.asm", 'Home_Blocks:\nAlias_Blocks: INCBIN "maps/Home.blk"\n'
                 'INCBIN "maps/Unknown.blk"\n')
        self.put("data/maps/headers/Home.asm", "map_header Home, HOME, HOUSE\n")
        self.put("data/maps/headers/Alias.asm", "map_header Alias, ALIAS, HOUSE\n")
        self.put("data/maps/objects/Home.asm", "Home_Object:\n db $05 ; border\n")
        self.put("data/maps/objects/Alias.asm", "Alias_Object:\n db $02\n")
        self.put("scripts/Home.asm", " ld a, $06\n ld [wNewTileBlockID], a\n predef ReplaceTileBlock\n")
        self.put("data/tilesets/collision_tile_ids.asm", "House_Coll:\n coll_tiles $07\n")
        self.put("constants/tileset_constants.asm", "const HOUSE\nconst GATE\n")
        self.put("data/tilesets/tileset_headers.asm",
                 "tileset Home, -1,-1,-1,-1,TILEANIM_NONE\n"
                 "tileset Gate, -1,-1,-1,-1,TILEANIM_NONE\n")
        self.put("gfx/tilesets.asm",
                 'Home_GFX::\nGate_GFX:: INCBIN "gfx/tilesets/house.2bpp"\n'
                 'Home_Block:: INCBIN "gfx/blocksets/house.bst"\n'
                 'Gate_Block:: INCBIN "gfx/blocksets/gate.bst"\n')
        self.put("gfx/blocksets/gate.bst", bytes([1]) * 16)
        self.put("gfx/blocksets/gate.attr", bytes(16))
        png = sprite_png(8, 64, bytes([3]) * 512)
        self.sheet = self.put("gfx/tilesets/house.png", png)
        self.bank1 = self.put("gfx/tilesets/house_bank1.png", png)

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_text(data)
        return path

    def test_keeps_shared_maps_borders_and_script_blocks(self):
        result = plan_cleanup(self.root, "house", self.features)
        self.assertEqual(result.map_count, 2)
        self.assertEqual(result.unused_blocks, (1, 7))
        self.assertEqual(result.cleared_blocks, (1,))
        self.assertEqual(result.trimmed_blocks, (7,))
        old, new = result.changes[self.block_path]
        self.assertEqual(self.block_path.read_bytes(), old)
        self.assertEqual(new[16:32], bytes(16))
        self.assertEqual(new[32:], old[32:-16])
        self.assertEqual(len(result.changes[self.attr_path][1]), len(new))
        write_resize(result.changes)
        self.assertEqual(self.block_path.read_bytes(), new)
        self.assertEqual(next(self.block_path.parent.glob("house.bst.*.bak")).read_bytes(), old)

    def test_keeps_cut_tree_replacement_blocks(self):
        self.put("data/tilesets/cut_tree_blocks.asm", "CutTreeBlockSwaps:\n db $02, $07\n db -1\n")
        result = plan_cleanup(self.root, "house", Features(resize_blocksets=True))
        self.assertEqual(result.cleared_blocks, (1,))
        self.assertFalse(result.trimmed_blocks)

    def test_keeps_loose_layouts_when_the_manifest_is_unavailable(self):
        (self.root / "maps.asm").unlink()
        result = plan_cleanup(self.root, "house", Features(resize_blocksets=True))
        self.assertFalse(result.changes)
        self.assertFalse(result.unused_blocks)

    def test_tiles_keep_shared_graphics_reserved_ids_and_bank_references(self):
        attrs = bytearray(self.attr_path.read_bytes())
        attrs[2 * 16] = 8
        self.attr_path.write_bytes(attrs)
        result = plan_cleanup(self.root, "house", self.features, remove_tiles=True, keep_tiles={3})
        self.assertNotIn(self.sheet, result.changes)
        self.assertEqual(result.marked_tiles[self.bank1], (1, 4, 5, 6))
        width, height, data = read_sprite(result.changes[self.bank1][1])
        self.assertEqual((width, height), (8, 64))
        self.assertEqual(data[128:192], bytes([3]) * 64)
        marker = bytes([
            3, 0, 0, 0, 0, 0, 0, 3,
            0, 3, 0, 0, 0, 0, 3, 0,
            0, 0, 3, 0, 0, 3, 0, 0,
            0, 0, 0, 3, 3, 0, 0, 0,
            0, 0, 0, 3, 3, 0, 0, 0,
            0, 0, 3, 0, 0, 3, 0, 0,
            0, 3, 0, 0, 0, 0, 3, 0,
            3, 0, 0, 0, 0, 0, 0, 3,
        ])
        self.assertEqual(data[64:128], marker)
        self.assertEqual(data[256:320], marker)

    def test_other_tilesets_tile_tables_only_protect_their_own_graphics(self):
        self.put("gfx/tilesets.asm",
                 'Home_GFX:: INCBIN "gfx/tilesets/house.2bpp"\n'
                 'Gate_GFX:: INCBIN "gfx/tilesets/gate.2bpp"\n'
                 'Home_Block:: INCBIN "gfx/blocksets/house.bst"\n'
                 'Gate_Block:: INCBIN "gfx/blocksets/gate.bst"\n')
        self.put("data/tilesets/collision_tile_ids.asm",
                 "Home_Coll::\n coll_tiles $04\nGate_Coll::\n coll_tiles $01\n")
        self.put("data/tilesets/door_tile_ids.asm",
                 "DoorTileIDPointers:\n dbw HOUSE, .Shared\n dbw GATE, .Gate\n db -1\n"
                 ".Shared:\n door_tiles $05\n.Gate:\n door_tiles $01\n")
        self.put("data/tilesets/warp_tile_ids.asm",
                 "WarpTileIDPointers:\n table_width 2\n dw .Shared\n dw .Gate\n"
                 " assert_table_length NUM_TILESETS\n"
                 ".Shared:\n db $07\n.Gate:\n warp_tiles $06\n")
        self.put("data/tilesets/pair_collision_tile_ids.asm",
                 "TilePairCollisionsLand::\n db GATE, $01, $06\n db -1\n")
        result = plan_cleanup(self.root, "house", Features(resize_blocksets=True), remove_tiles=True)
        self.assertEqual(result.marked_tiles[self.sheet], (1,))
        gbc_result = plan_cleanup(self.root, "house", Features(shared_tile_palettes=True), remove_tiles=True)
        self.assertEqual(gbc_result.marked_tiles[self.sheet], (1,))

        # A missing warp pointer falls back to protecting that entire table.
        self.put("data/tilesets/warp_tile_ids.asm",
                 "WarpTileIDPointers:\n table_width 2\n dw .Missing\n dw .Gate\n"
                 " assert_table_length NUM_TILESETS\n.Gate:\n warp_tiles $01\n")
        result = plan_cleanup(self.root, "house", Features(resize_blocksets=True), remove_tiles=True)
        self.assertNotIn(1, result.marked_tiles.get(self.sheet, ()))

    def test_leaves_trimmed_build_padding_blank(self):
        self.put("Makefile", "gfx/tilesets/%.2bpp: tools/gfx += --trim-whitespace\n"
                 "gfx/tilesets/house.2bpp: tools/gfx += --preserve=0x08\n")
        self.sheet.write_bytes(sprite_png(8, 80, bytes([3]) * 512 + bytes(128)))
        result = plan_cleanup(self.root, "house", Features(), remove_tiles=True)
        self.assertEqual(result.marked_tiles[self.sheet], (8,))
        self.assertEqual(result.padding_tiles[self.sheet], (9,))
        write_resize(result.changes)
        self.assertEqual(read_sprite(self.sheet.read_bytes())[2][-64:], bytes(64))

        self.put("Makefile", "gfx/tilesets/%.2bpp: tools/gfx += --trim-whitespace\n")
        self.sheet.write_bytes(sprite_png(8, 80, bytes([3]) * 512 + bytes(128)))
        result = plan_cleanup(self.root, "house", Features(), remove_tiles=True)
        self.assertEqual(result.padding_tiles[self.sheet], (8, 9))
        self.assertNotIn(self.sheet, result.changes)

    def test_marks_already_blank_tile_slots_once(self):
        self.bank1.write_bytes(sprite_png(16, 32, bytes(512)))
        result = plan_cleanup(self.root, "house", self.features, remove_tiles=True)
        self.assertIn(1, result.marked_tiles[self.bank1])
        _, _, data = read_sprite(result.changes[self.bank1][1])
        self.assertEqual(data[:16], bytes(8) + bytes([3, 0, 0, 0, 0, 0, 0, 3]))
        write_resize(result.changes)
        again = plan_cleanup(self.root, "house", self.features, remove_tiles=True)
        self.assertFalse(again.changes)

    def test_incomplete_map_data_blocks_cleanup(self):
        (self.root / "data/maps/objects/Home.asm").unlink()
        result = plan_cleanup(self.root, "house", self.features, remove_tiles=True)
        self.assertFalse(result.changes)
        self.assertIn("Home: border block could not be read", result.warnings)

    def test_no_renumbering_on_nonresizable_sets(self):
        result = plan_cleanup(self.root, "house", Features(), keep_blocks={1})
        self.assertFalse(result.trimmed_blocks)
        self.assertEqual(result.cleared_blocks, (7,))
        self.assertEqual(len(result.changes[self.block_path][1]), 128)
        self.assertEqual(parse_keep_ids("01, $0A FF"), {1, 10, 255})


if __name__ == "__main__":
    unittest.main()
