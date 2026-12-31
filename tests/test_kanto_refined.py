"""Synthetic source fixtures for the Kanto Refined adapter."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lost_horizons import profiles
from lost_horizons.games.kanto_refined import adapter
from lost_horizons.games.kanto_refined.map_assignments import (
    GameplayAssignments, MapPaletteAssignments,
)
from lost_horizons.workspace import editor_entries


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


if __name__ == "__main__":
    unittest.main()
