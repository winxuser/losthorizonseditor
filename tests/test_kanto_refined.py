"""Synthetic source fixtures for the Kanto Refined adapter."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from lost_horizons import profiles
from lost_horizons.games.kanto_refined import adapter
from lost_horizons.games.kanto_refined.map_assignments import (
    GameplayAssignments, MapPaletteAssignments,
)
from lost_horizons.workspace import editor_entries
from lost_horizons.games.kanto_refined.artwork import artwork_catalog, artwork_palette
from lost_horizons.source_io import write_resize
from lost_horizons.graphics import read_sprite, sprite_png
from lost_horizons.sprite_editor import SpriteEditor


ROW = "    RGB 31,31,31, 10,10,10, 5,5,5, 0,0,0"


class RefinedTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.put("data/sgb/sgb_palette_library.asm", "; library\n")
        for kind, name in adapter.TABLES.items():
            label = {"normal": "TESTMON", "shiny": "TESTMON", "trainer": "PLAYER",
                     "location": "PAL_MAP_TEST", "base": "PAL_ROUTE", "ui": "UI_TEST"}[kind]
            self.put("data/sgb/" + name, ROW + " ; " + label + "\n")
        self.put("data/sgb/sgb_map_palettes.asm", "MapSGBPaletteOverrides::\n"
                 "\tsgb_map_palette TEST_MAP, PAL_MAP_TEST ; keep\n")
        self.put("data/maps/headers/TestMap.asm", "map_header TestMap, TEST_MAP, OVERWORLD\n")
        self.put("constants/palette_constants.asm", "const_def\nconst PAL_ROUTE\n")
        self.put("data/pokemon/palettes.asm", "MonsterPalettes:\n db PAL_ROUTE ; TESTMON\n")
        self.put("data/wild/grass_water.asm", "; fixture\n")

    def put(self, path, text):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def test_detection_and_gating(self):
        self.assertEqual(profiles.detect_profile(self.root), "kanto_refined")
        self.assertFalse(adapter.FEATURES.tile_attributes)
        self.assertFalse(adapter.FEATURES.create_maps)
        self.assertTrue(adapter.FEATURES.edit_rgb)
        self.assertIn("encounters", {e.key for e in editor_entries(self.root, "kanto_refined")})
        with patch.object(profiles, "installed_adapters", return_value={}):
            with self.assertRaisesRegex(ValueError, "not installed"):
                profiles.detect_profile(self.root)

    def test_palette_roundtrip_and_native_preview(self):
        doc = adapter.document(self.root, "normal")
        self.assertEqual(doc.names, ["TESTMON"])
        self.assertEqual(doc.replacement(), doc.raw)
        doc.colors[1] = (1, 2, 3)
        doc.save()
        self.assertEqual(adapter.document(self.root, "normal").colors[1], (1, 2, 3))
        self.assertIn("; TESTMON", doc.path.read_text())
        path = self.root / "gfx/pokemon/gold_silver/back/testmonb.png"
        self.assertEqual(adapter.graphics_set(self.root, path), "Gold / Silver")
        self.assertEqual(set(adapter.sprite_palette_previews(self.root, path)),
                         {"Native SGB normal", "Native SGB shiny"})

    def test_map_override_and_safe_save(self):
        colors, note = adapter.map_colors(self.root, "overworld", "SGB Auto", "TestMap")
        self.assertEqual(colors[0], adapter.document(self.root, "location").rgb(0))
        self.assertIn("PAL_MAP_TEST", note)
        model = MapPaletteAssignments(self.root)
        model.values["TEST_MAP"] = "PAL_ROUTE"
        model.save()
        self.assertIn("PAL_ROUTE ; keep", model.path.read_text())
        self.assertTrue(list(model.path.parent.glob("*.bak")))

    def test_priority_and_pseudo_species(self):
        path = self.put("data/battle/move_priorities.asm", "move_priority TEST, +1 ; keep\n")
        model = GameplayAssignments(self.root, "move_priorities")
        self.assertEqual(model.replacement(), model.raw)
        model.values["TEST"] = "-2"
        model.save()
        self.assertEqual(path.read_text(), "move_priority TEST, -2 ; keep\n")
        self.put("constants/pokemon_data_constants.asm", "DEF GENDER_RATIO_UNKNOWN EQU $ff\n")
        self.put("data/pokemon/gender_ratios.asm", "gender_ratio TESTMON, GENDER_RATIO_UNKNOWN\n"
                 "gender_ratio MON_GHOST, GENDER_RATIO_UNKNOWN\n")
        model = GameplayAssignments(self.root, "gender_ratios")
        self.assertEqual(list(model.rows), ["TESTMON"])

    def test_variant_rows(self):
        path = self.put("data/sgb/sgb_base_palettes.asm",
                        "IF DEF(_RED)\n" + ROW + " ; PAL_ROUTE\nENDC\n"
                        "IF DEF(_BLUE)\n" + ROW + " ; PAL_ROUTE\nENDC\n")
        doc = adapter.RefinedPaletteSource(path, "base")
        self.assertEqual(doc.variants, ["Red", "Blue"])
        self.assertEqual(len(adapter.base_entries(self.root)), 1)


    def add_style_pair(self):
        self.put("data/sgb/sgb_mon_palette_variants.asm",
                 "SGBVariantTestmon:\n" + ROW.replace("10,10,10", "7,8,9") + "\n"
                 + ROW.replace("10,10,10", "4,5,6") + "\n")
        mask_names = ("SW_FRONT", "SW_BACK", "RB_FRONT", "RB_BACK",
                      "GREEN_FRONT", "GS_FRONT", "GS_BACK")
        definitions = "\n".join(f"DEF SGB_STYLE_{name} EQU 1 << {i}"
                                for i, name in enumerate(mask_names))
        self.put("engine/gfx/sgb_mon_palette_styles.asm", definitions + "\n"
                 "DEF SGB_STYLE_GS_BOTH EQU SGB_STYLE_GS_FRONT | SGB_STYLE_GS_BACK\n"
                 "SGBMonStyleVariants:\n"
                 "sgb_style_variant DEX_TESTMON, SGB_STYLE_GS_FRONT | SGB_STYLE_SW_BACK, SGBVariantTestmon\n"
                 "db 0\n")

    def test_style_specific_previews_and_gallery(self):
        self.add_style_pair()
        paths = [self.put("gfx/pokemon/" + filename, "") for filename in
                 ("front/testmon.png", "back/testmonb.png", "gold_silver/front/testmon.png",
                  "gold_silver/back/testmonb.png", "vanilla/front/testmon.png", "front_rg/testmon.png")]
        docs, errors = adapter.palette_documents(self.root)
        self.assertFalse(errors)
        style = docs[-1][0]
        self.assertEqual(style.names, ["SGBVariantTestmon (normal)", "SGBVariantTestmon (shiny)"])
        self.assertEqual(style.replacement(), style.raw)
        index = adapter.palette_preview_index(self.root)
        self.assertEqual(set(adapter.preview_candidates(style, 0, index)), {paths[1], paths[2]})
        self.assertEqual(set(adapter.preview_candidates(style, 1, index)), {paths[1], paths[2]})
        normal = adapter.document(self.root, "normal")
        self.assertEqual(set(adapter.preview_candidates(normal, 0, index)), {paths[0], paths[3], paths[4], paths[5]})
        self.assertEqual(adapter.sprite_palette_previews(self.root, paths[2])[
            "Native SGB style | SGBVariantTestmon (normal)"], style.rgb(0))
        self.assertEqual(adapter.paired_preview_palette(self.root, paths[3],
            "Native SGB style | SGBVariantTestmon (shiny)"), adapter.document(self.root, "shiny").rgb(0))
        self.assertEqual(adapter.paired_preview_palette(self.root, paths[2], "Native SGB shiny"), style.rgb(1))
        style.colors[1] = (1, 2, 3)
        style.save()
        reread = adapter.palette_documents(self.root)[0][-1][0]
        self.assertEqual(reread.colors[1], (1, 2, 3))
        self.assertEqual(reread.colors[5], (4, 5, 6))

    def test_partial_style_update_is_not_treated_as_base(self):
        self.add_style_pair()
        (self.root / "engine/gfx/sgb_mon_palette_styles.asm").unlink()
        _, errors = adapter.palette_documents(self.root)
        self.assertTrue(errors)
        with self.assertRaises(OSError):
            adapter.sprite_palette_previews(self.root, self.root / "gfx/pokemon/front/testmon.png")

    def test_style_incomplete_pair_rejected(self):
        self.add_style_pair()
        self.put("data/sgb/sgb_mon_palette_variants.asm", "SGBVariantTestmon:\n" + ROW + "\n")
        _, errors = adapter.palette_documents(self.root)
        self.assertTrue(errors)


    def test_artwork_picker_all_sets_and_independent_poses(self):
        self.add_style_pair()
        files = ("front/testmon.png", "back/testmonb.png",
                 "vanilla/front/testmon.png", "vanilla/back/testmonb.png",
                 "front_rg/testmon.png", "gold_silver/front/testmon.png",
                 "gold_silver/back/testmonb.png")
        paths = [self.put("gfx/pokemon/" + name, "") for name in files]
        for path in paths:
            path.write_bytes(sprite_png(8, 8, bytes(64)))
        absent = self.root / "gfx/pokemon/gold_silver/front/absent.png"
        catalog = artwork_catalog(self.root, paths + [absent])
        front, back = catalog["TESTMON"]["Front"], catalog["TESTMON"]["Back"]
        self.assertEqual(len(front), 4)
        self.assertEqual(len(back), 3)
        self.assertNotIn("Green", back)
        self.assertEqual(front["Gold / Silver"], paths[5])
        self.assertEqual(back["Vanilla Red / Blue"], paths[3])
        self.assertEqual(front["Green"], paths[4])
        self.assertIn("(normal)", artwork_palette(self.root, front["Gold / Silver"])[0])
        self.assertEqual(artwork_palette(self.root, back["Gold / Silver"], True)[0], "Native SGB shiny")

    def test_staged_edit_all_four_colours_and_both_modes(self):
        self.add_style_pair()
        path = self.root / "gfx/pokemon/gold_silver/front/testmon.png"
        model = adapter.sprite_colour_edits(self.root, path)
        normal, shiny = ("Native SGB style | SGBVariantTestmon (normal)",
                         "Native SGB style | SGBVariantTestmon (shiny)")
        for index in range(4):
            model.set_colour(normal, index, (index, 31-index, 10))
            model.set_colour(shiny, index, (20, index, 31))
        self.assertTrue(model.dirty())
        self.assertEqual(len(model.changes()), 1)
        normal_doc = adapter.document(self.root, "normal")
        self.assertEqual(normal_doc.raw, normal_doc.replacement())
        write_resize(model.changes())
        saved = adapter.sprite_colour_edits(self.root, path)
        self.assertFalse(saved.dirty())
        self.assertEqual(saved.previews()[normal], [tuple(round(v*255/31) for v in (i,31-i,10)) for i in range(4)])
        self.assertEqual(saved.previews()[shiny], [tuple(round(v*255/31) for v in (20,i,31)) for i in range(4)])
        self.assertEqual(normal_doc.path.read_bytes(), normal_doc.raw)

    def test_shared_base_palette_alias_and_reset(self):
        path = self.root / "gfx/sprites/test.png"
        model = adapter.sprite_colour_edits(self.root, path)
        route = "SGB map-dependent (route sample)"
        model.set_colour(route, 0, (3, 4, 5))
        self.assertEqual(model.previews()[route], model.previews()["PAL_ROUTE"])
        model.reset("PAL_ROUTE")
        self.assertFalse(model.dirty())
        self.assertFalse(model.changes())


    def test_editor_saves_exact_sprite_and_palette_together(self):
        self.add_style_pair()
        path = self.put("gfx/pokemon/gold_silver/front/testmon.png", "")
        other = self.put("gfx/pokemon/front/testmon.png", "")
        initial = sprite_png(8, 8, bytes(64))
        path.write_bytes(initial)
        other.write_bytes(initial)
        model = adapter.sprite_colour_edits(self.root, path)
        label = "Native SGB style | SGBVariantTestmon (normal)"
        model.set_colour(label, 0, (2, 5, 8))
        source = next(iter(model.changes()))
        original = source.read_bytes()

        editor = SpriteEditor.__new__(SpriteEditor)
        editor.root, editor.path = self.root, path
        editor.width = editor.height = 8
        editor.raw, editor.saved = initial, bytes(64)
        editor.pixels = bytearray([1] * 64)
        editor.profile, editor.native_rgb, editor.assignment = "kanto_refined", model, None
        editor.w, editor.palette = Mock(), Mock()
        editor.palette.get.return_value = label
        editor.palettes = model.previews()
        editor.load_assignment, editor.draw = Mock(), Mock()
        self.assertTrue(editor.assignment_dirty())
        with patch("lost_horizons.sprite_editor.messagebox.askyesno", return_value=False):
            self.assertFalse(editor.save())
        self.assertEqual(path.read_bytes(), initial)
        self.assertEqual(source.read_bytes(), original)

        with patch("lost_horizons.sprite_editor.messagebox.askyesno", return_value=True):
            self.assertTrue(editor.save())
        self.assertEqual(read_sprite(path.read_bytes())[2], bytes([1] * 64))
        self.assertEqual(other.read_bytes(), initial)
        self.assertNotEqual(source.read_bytes(), original)
        self.assertEqual(artwork_palette(self.root, path)[1][0], tuple(round(v * 255 / 31) for v in (2, 5, 8)))
        self.assertTrue(list(path.parent.glob("*.bak")))
        self.assertTrue(list(source.parent.glob("*.bak")))


if __name__ == "__main__":
    unittest.main()
