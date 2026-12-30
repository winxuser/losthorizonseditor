import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from lost_horizons.graphics import sprite_png
from lost_horizons.tile_usage import inspect_tiles, sheet_tiles
from lost_horizons.unused_assets import MapUsage, ProjectReferences


class TileUsageTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.blocks = self.root / "gfx/blocksets"
        self.sheets = self.root / "gfx/tilesets"
        self.blocks.mkdir(parents=True)
        self.sheets.mkdir(parents=True)
        self.a = self.blocks / "a.bst"
        self.b = self.blocks / "b.bst"
        self.a.write_bytes(bytes([1] * 8 + [2] * 8 + [4] * 16))
        self.b.write_bytes(bytes([1] * 16))
        self.a.with_suffix(".attr").write_bytes(bytes([0] * 8 + [8] * 8 + [0] * 16))
        self.b.with_suffix(".attr").write_bytes(bytes(16))
        self.bank0 = self.sheets / "a.png"
        self.bank1 = self.sheets / "a_bank1.png"
        self.other = self.sheets / "b_bank1.png"
        # Six tiles, including two identical graphics and a trailing blank.
        pixels = bytes([1]*8 + [2]*8 + [2]*8 + [1]*8 + [3]*8 + [0]*8) * 8
        for path in (self.bank0, self.bank1, self.other):
            path.write_bytes(sprite_png(48, 8, pixels))
        self.features = SimpleNamespace(tile_attributes=True, resize_blocksets=True,
                                        blockset_extensions=(".bst", ".attr"))
        self.refs = ProjectReferences(
            {"A": (self.a, self.bank0), "B": (self.b, self.bank0)}, {}, set(),
            {0}, {0}, {"A": {1}}, (("gfx/tilesets/*.2bpp", ("--trim-whitespace",)),),
            MapUsage({self.a: {0}, self.b: {0}}, {self.a: 1, self.b: 1}, set(), (), {}, 2),
            {"A": (self.a, self.bank1), "B": (self.b, self.other)},
        )

    def inspect(self, **kwargs):
        with patch("lost_horizons.tile_usage.scan_project_references", return_value=self.refs):
            return {report.path: report for report in inspect_tiles(self.root, "a", self.features, **kwargs)}

    def test_shared_bank_and_projection(self):
        snapshots = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        reports = self.inspect()
        zero, one = reports[self.bank0], reports[self.bank1]
        self.assertEqual(zero.owners, ("a", "b"))
        self.assertEqual(zero.slots[1].cells, 24)
        self.assertEqual(zero.slots[1].status, "Protected")
        self.assertEqual(zero.slots[4].cells, 16)
        self.assertEqual(zero.slots[4].remaining, 0)
        self.assertEqual(zero.slots[4].status, "After cleanup")
        self.assertEqual(one.slots[2].cells, 8)
        self.assertEqual(one.slots[2].status, "Referenced")
        self.assertEqual(one.slots[2].duplicates, (1,))
        self.assertEqual(zero.slots[5].status, "Padding")
        self.assertEqual(zero.slots[3].status, "Protected")
        self.assertEqual(snapshots, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_no_cleanup_and_manual_protection(self):
        zero = self.inspect(remove_blocks=False, keep_tiles={2})[self.bank0]
        self.assertEqual(zero.slots[4].remaining, 16)
        self.assertEqual(zero.slots[4].status, "Referenced")
        self.assertEqual(zero.slots[2].status, "Protected")

    def test_unknown_bank_owner_is_not_free(self):
        del self.refs.bank1_links["B"]
        self.b.with_suffix(".attr").write_bytes(bytes([8] * 16))
        one = self.inspect()[self.bank1]
        self.assertEqual(one.slots[1].possible, 16)
        self.assertTrue(one.warnings)
        self.assertEqual(one.slots[4].status, "Review")

    def test_cross_bank_sheet_alias(self):
        self.refs.bank1_links["B"] = (self.b, self.bank0)
        self.b.with_suffix(".attr").write_bytes(bytes([8] * 16))
        zero = self.inspect()[self.bank0]
        self.assertEqual(zero.banks, (0, 1))
        self.assertEqual(zero.slots[1].cells, 24)

    def test_marker_and_trim(self):
        marker = bytes(3 if x in (y, 7-y) else 0 for y in range(8) for x in range(8))
        raw = sprite_png(8, 16, marker + bytes(64))
        tiles, count = sheet_tiles(raw, ("--trim-whitespace",))
        self.assertEqual(count, 1)
        self.assertEqual(tiles[0], marker)
        self.assertEqual(sheet_tiles(raw, ("--trim-whitespace", "--preserve=1"))[1], 2)


if __name__ == "__main__":
    unittest.main()
